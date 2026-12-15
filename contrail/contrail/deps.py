"""Work out who depends on what by reading dependency files in GitLab repos.

Matches entries by their `package_names` (pip/npm/conda names) and by git submodule
URLs pointing at another catalogued GitLab project. Results feed `depends_on` and
scan-sourced `Usage` rows, which is how breaking-release alerts find the right people.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Entry, Usage
from .gitlab import GitLab, GitLabError

log = logging.getLogger(__name__)


def norm_pkg(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.strip().lower())


def _req_names(text: str) -> set[str]:
    out = set()
    for line in text.splitlines():
        line = re.split(r"(?:^|\s)#", line, maxsplit=1)[0].strip()  # "#egg=" isn't a comment; " # note" is
        if not line or line.startswith(("-", "git+", "http")):
            m = re.search(r"#egg=([A-Za-z0-9_.\-]+)", line) if "egg=" in line else None
            if m:
                out.add(norm_pkg(m.group(1)))
            continue
        m = re.match(r"^([A-Za-z0-9_.\-]+)", line)
        if m:
            out.add(norm_pkg(m.group(1)))
    return out


def parse_dependency_files(files: dict[str, str]) -> dict[str, set[str]]:
    """Return {'packages': {...}, 'submodules': {gitlab paths}}."""
    pkgs: set[str] = set()
    subs: set[str] = set()
    for name, text in files.items():
        if not text:
            continue
        if name.endswith("requirements.txt"):
            pkgs |= _req_names(text)
        elif name == "pyproject.toml":
            block = re.search(r"dependencies\s*=\s*\[(.*?)\]", text, re.S)
            if block:
                pkgs |= {norm_pkg(m) for m in re.findall(r"[\"']\s*([A-Za-z0-9_.\-]+)", block.group(1))}
            for m in re.finditer(r"^\s*([A-Za-z0-9_.\-]+)\s*=", text.split("[tool.poetry.dependencies]", 1)[-1] if "[tool.poetry.dependencies]" in text else "", re.M):
                if m.group(1).lower() != "python":
                    pkgs.add(norm_pkg(m.group(1)))
        elif name == "setup.cfg":
            block = re.search(r"install_requires\s*=\s*\n((?:[ \t]+.+\n?)+)", text)
            if block:
                pkgs |= _req_names(block.group(1))
        elif name == "package.json":
            try:
                data = json.loads(text)
                for k in ("dependencies", "devDependencies", "peerDependencies"):
                    pkgs |= {norm_pkg(n) for n in (data.get(k) or {})}
            except ValueError:
                pass
        elif name in ("environment.yml", "environment.yaml"):
            pkgs |= {norm_pkg(m) for m in re.findall(r"^\s*-\s*([A-Za-z0-9_.\-]+)", text, re.M)}
        elif name == ".gitmodules":
            for url in re.findall(r"url\s*=\s*(\S+)", text):
                path = re.sub(r"^(https?://[^/]+/|git@[^:]+:|\.\./)", "", url).removesuffix(".git").strip("/")
                if path:
                    subs.add(path)
        elif name == "vcpkg.json":
            try:
                for d in json.loads(text).get("dependencies") or []:
                    pkgs.add(norm_pkg(d if isinstance(d, str) else d.get("name", "")))
            except ValueError:
                pass
    pkgs.discard("")
    return {"packages": pkgs, "submodules": subs}


DEP_FILES = ("requirements.txt", "requirements-dev.txt", "pyproject.toml", "setup.cfg", "package.json",
             "environment.yml", ".gitmodules", "vcpkg.json")


def scan_project(gl: GitLab, project: str | int) -> dict[str, set[str]]:
    p = gl.project(project)
    ref = p.get("default_branch") or "main"
    files = {}
    for name in DEP_FILES:
        try:
            txt = gl.file_raw(p["id"], name, ref)
        except GitLabError:
            txt = None
        if txt:
            files[name] = txt
    return parse_dependency_files(files)


def apply_scan(s: Session, entry: Entry, found: dict[str, set[str]]) -> list[str]:
    """Link `entry` to the catalog entries it depends on. Returns the dependency ids."""
    by_pkg: dict[str, str] = {}
    by_project: dict[str, str] = {}
    for other in s.scalars(select(Entry).where(Entry.status != "archived", Entry.id != entry.id)).all():
        for pk in other.package_names or []:
            by_pkg[norm_pkg(pk)] = other.id
        if other.gitlab_project:
            by_project[other.gitlab_project.lower()] = other.id
    deps = {by_pkg[p] for p in found["packages"] if p in by_pkg}
    for sub in found["submodules"]:
        sub_l = sub.lower()
        for proj, eid in by_project.items():
            # Submodule URLs may be absolute (group/sub/proj) or relative (../proj).
            if sub_l == proj or proj.endswith("/" + sub_l) or sub_l.endswith("/" + proj):
                deps.add(eid)
    entry.depends_on = sorted(set(entry.depends_on or []) | deps)
    for dep_id in deps:
        exists = s.scalars(select(Usage).where(Usage.entry_id == dep_id, Usage.username == (entry.owner_username or entry.id),
                                               Usage.project == (entry.gitlab_project or ""))).first()
        if not exists:
            s.add(Usage(entry_id=dep_id, username=entry.owner_username or entry.id, team=entry.owner_team,
                        project=entry.gitlab_project or "", source="scan"))
    return sorted(deps)


def scan_all(s: Session, gl: GitLab) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for e in s.scalars(select(Entry).where(Entry.gitlab_project.is_not(None), Entry.status != "archived")).all():
        try:
            results[e.id] = apply_scan(s, e, scan_project(gl, e.gitlab_project_id or e.gitlab_project))
        except GitLabError as exc:
            results[e.id] = f"error: {exc}"
    return results

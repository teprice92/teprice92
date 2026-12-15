"""AI helpers: draft cards from repos or pasted text, suggest tags, answer 'has anyone built X?'."""

from __future__ import annotations

import json
import logging
from typing import Any

from . import prompts
from .gitlab import GitLab, GitLabError
from .llm import LLMClient
from .taxonomy import Taxonomy

log = logging.getLogger(__name__)

README_NAMES = ("README.md", "README.rst", "README.txt", "README", "readme.md", "Readme.md")
CARD_FILES = ("contrail.yaml", "contrail.yml", "catalog.yaml", "catalog.json")
DEP_FILES = ("requirements.txt", "pyproject.toml", "setup.cfg", "package.json", "environment.yml", ".gitmodules",
             "CMakeLists.txt", "conanfile.txt", "vcpkg.json")
def card_file_links(text: str) -> dict[str, str]:
    """Links an owner put in contrail.yaml (launch/docs/repo, or a links: map). Copied as-is, never via the AI."""
    if not text.strip():
        return {}
    try:
        import yaml
        data = yaml.safe_load(text)
    except Exception:  # noqa: BLE001 - a broken card file just means no links
        try:
            data = json.loads(text)
        except ValueError:
            return {}
    if not isinstance(data, dict):
        return {}
    links = {k: data[k] for k in ("launch", "docs", "repo") if isinstance(data.get(k), str)}
    if isinstance(data.get("links"), dict):
        links.update({str(k): v for k, v in data["links"].items() if isinstance(v, str)})
    return {k: v.strip() for k, v in links.items() if v.strip().lower().startswith(("http://", "https://"))}


AI_FIELDS = ("name", "summary", "description", "problem_solved", "inputs", "outputs", "tags")


def _clip(text: str | None, n: int) -> str:
    text = text or ""
    return text if len(text) <= n else text[:n] + f"\n...[truncated {len(text) - n} chars]"


def gather_project_material(gl: GitLab, project: str | int) -> tuple[str, dict[str, Any]]:
    """Collect what a person would skim to understand a repo: README, layout, recent commits, metadata."""
    p = gl.project(project)
    ref = p.get("default_branch") or "main"
    path = p.get("path_with_namespace") or str(project)
    readme = ""
    for name in README_NAMES:
        readme = gl.file_raw(p["id"], name, ref) or ""
        if readme:
            break
    try:
        tree = gl.tree(p["id"], ref)
    except GitLabError:
        tree = []
    try:
        commits = gl.commits(p["id"], ref, limit=25)
    except GitLabError:
        commits = []
    existing_card = ""
    for name in CARD_FILES:
        existing_card = gl.file_raw(p["id"], name, ref) or ""
        if existing_card:
            break
    dep_snippets = []
    names_in_root = {t.get("name") for t in tree}
    for name in DEP_FILES:
        if name in names_in_root:
            txt = gl.file_raw(p["id"], name, ref)
            if txt:
                dep_snippets.append(f"--- {name}\n{_clip(txt, 1500)}")

    layout = "\n".join(f"{'[dir] ' if t.get('type') == 'tree' else ''}{t.get('path')}" for t in tree[:150])
    commit_lines = "\n".join(f"- {c.get('created_at', '')[:10]} {c.get('author_name', '')}: {c.get('title', '')}" for c in commits)
    material = f"""# GitLab project: {path}
Description: {p.get('description') or '(none)'}
Topics: {', '.join(p.get('topics') or p.get('tag_list') or []) or '(none)'}
Default branch: {ref}   Last activity: {p.get('last_activity_at', '')}   Stars: {p.get('star_count', 0)}   Forks: {p.get('forks_count', 0)}

## README
{_clip(readme, 20000) or '(no README)'}

## Top-level layout
{layout or '(empty)'}

## Dependency files
{chr(10).join(dep_snippets) or '(none found)'}

## Recent commits
{commit_lines or '(none)'}
"""
    card_links = card_file_links(existing_card)
    if existing_card:
        material += f"\n## Existing catalog card in repo (owner-written; prefer its facts)\n{_clip(existing_card, 4000)}\n"
    meta = {
        "gitlab_project": path,
        "gitlab_project_id": p.get("id"),
        "web_url": p.get("web_url"),
        "default_branch": ref,
        "last_activity_at": p.get("last_activity_at"),
        "visibility": p.get("visibility"),
        "card_links": card_links,
        "creator_id": p.get("creator_id"),
        "namespace": (p.get("namespace") or {}).get("full_path"),
    }
    return material, meta


def draft_card(llm: LLMClient, taxonomy: Taxonomy, material: str, context: str = "") -> dict[str, Any]:
    """Return a cleaned draft card dict (not saved). Tags are forced into the taxonomy."""
    system = prompts.DRAFT_CARD_SYSTEM.format(taxonomy=taxonomy.prompt_block())
    raw = llm.complete_json(system, prompts.DRAFT_CARD_USER.format(context=context or "none", material=material),
                            task="draft_card")
    tags, rejected = taxonomy.normalize(raw.get("tags"))
    suggested = [str(s) for s in (raw.get("suggested_new_tags") or [])] + rejected
    if not tags.get("maturity"):
        tags["maturity"] = "experimental"
    return {
        "name": str(raw.get("name") or "").strip()[:200],
        "summary": str(raw.get("summary") or "").strip()[:300],
        "description": str(raw.get("description") or "").strip(),
        "problem_solved": str(raw.get("problem_solved") or "").strip(),
        "inputs": [str(x) for x in (raw.get("inputs") or [])][:20],
        "outputs": [str(x) for x in (raw.get("outputs") or [])][:20],
        "tags": tags,
        "suggested_tags": sorted(set(suggested))[:20],
        "package_names": [str(x) for x in (raw.get("package_names") or [])][:10],
        "ai": {
            "drafted": True,
            "model": getattr(llm, "model", "unknown"),
            "fields": list(AI_FIELDS),
            "confidence": raw.get("confidence") or "low",
            "questions_for_owner": [str(q) for q in (raw.get("questions_for_owner") or [])][:3],
            "confirmed_by": None,
        },
    }


def suggest_tags(llm: LLMClient, taxonomy: Taxonomy, text: str) -> dict[str, Any]:
    system = prompts.SUGGEST_TAGS_SYSTEM.format(taxonomy=taxonomy.prompt_block())
    raw = llm.complete_json(system, f"<source>\n{_clip(text, 20000)}\n</source>", task="suggest_tags")
    tags, rejected = taxonomy.normalize(raw.get("tags"))
    return {"tags": tags, "suggested_tags": sorted(set((raw.get("suggested_new_tags") or []) + rejected))}


def ask(llm: LLMClient, question: str, candidates: list[dict[str, Any]]) -> dict[str, Any]:
    """'Has anyone built X?': rerank search hits and explain the best fits."""
    slim = [
        {k: c.get(k) for k in ("id", "name", "summary", "problem_solved", "owner_name", "owner_team", "tags", "status")}
        | {"used_by": c.get("usage_count", 0), "latest_release": (c.get("latest_release") or {}).get("tag")}
        for c in candidates
    ]
    user = f"Question: {question}\n\n<source>\n{json.dumps(slim, indent=1)}\n</source>"
    raw = llm.complete_json(prompts.ASK_SYSTEM, user, task="ask")
    valid = {c["id"] for c in candidates}
    return {"answer": str(raw.get("answer") or ""), "entry_ids": [i for i in raw.get("entry_ids") or [] if i in valid]}

"""Small GitLab REST v4 client (only the calls Contrail needs)."""

from __future__ import annotations

import logging
from typing import Any, Iterator
from urllib.parse import quote

import httpx

from .settings import Settings, get_settings

log = logging.getLogger(__name__)


class GitLabError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"GitLab {status}: {message}")
        self.status = status


def pid(project: str | int) -> str:
    """GitLab accepts a numeric id or the URL-encoded 'group/sub/project' path."""
    return str(project) if isinstance(project, int) or str(project).isdigit() else quote(str(project), safe="")


class GitLab:
    def __init__(self, base_url: str, token: str | None, *, verify: Any = True, timeout: float = 30.0, transport=None):
        self.base = base_url.rstrip("/") + "/api/v4"
        self.web = base_url.rstrip("/")
        headers = {"PRIVATE-TOKEN": token} if token else {}
        self.http = httpx.Client(headers=headers, verify=verify, timeout=timeout, transport=transport)

    @classmethod
    def from_settings(cls, s: Settings | None = None) -> "GitLab":
        s = s or get_settings()
        return cls(s.gitlab_url, s.gitlab_token, verify=s.ca_bundle or True)

    # ---- plumbing -------------------------------------------------------------
    def _req(self, method: str, path: str, **kw) -> httpx.Response:
        r = self.http.request(method, self.base + path, **kw)
        if r.status_code >= 400:
            raise GitLabError(r.status_code, r.text[:300])
        return r

    def get(self, path: str, **params) -> Any:
        return self._req("GET", path, params=params).json()

    def paginate(self, path: str, *, max_pages: int = 20, **params) -> Iterator[dict]:
        params.setdefault("per_page", 100)
        page = 1
        while page and page <= max_pages:
            r = self._req("GET", path, params={**params, "page": page})
            yield from r.json()
            nxt = r.headers.get("x-next-page")
            page = int(nxt) if nxt else 0

    # ---- projects -----------------------------------------------------------------
    def project(self, project: str | int) -> dict:
        return self.get(f"/projects/{pid(project)}")

    def group_projects(self, group: str, include_subgroups: bool = True) -> list[dict]:
        return list(self.paginate(f"/groups/{pid(group)}/projects", include_subgroups=str(include_subgroups).lower(),
                                  archived="false", simple="true"))

    def file_raw(self, project: str | int, path: str, ref: str) -> str | None:
        try:
            r = self._req("GET", f"/projects/{pid(project)}/repository/files/{quote(path, safe='')}/raw", params={"ref": ref})
        except GitLabError as e:
            if e.status == 404:
                return None
            raise
        return r.text

    def tree(self, project: str | int, ref: str, path: str = "", recursive: bool = False, limit: int = 300) -> list[dict]:
        out = []
        for item in self.paginate(f"/projects/{pid(project)}/repository/tree", ref=ref, path=path,
                                  recursive=str(recursive).lower(), max_pages=3):
            out.append(item)
            if len(out) >= limit:
                break
        return out

    def commits(self, project: str | int, ref: str, limit: int = 30) -> list[dict]:
        return self.get(f"/projects/{pid(project)}/repository/commits", ref_name=ref, per_page=limit)

    # ---- tags / releases ------------------------------------------------------------
    def tags(self, project: str | int, limit_pages: int = 5) -> list[dict]:
        return list(self.paginate(f"/projects/{pid(project)}/repository/tags", order_by="updated", sort="desc",
                                  max_pages=limit_pages))

    def compare(self, project: str | int, from_ref: str, to_ref: str) -> dict:
        return self.get(f"/projects/{pid(project)}/repository/compare", **{"from": from_ref, "to": to_ref, "straight": "false"})

    def merged_mrs_since(self, project: str | int, since_iso: str | None) -> list[dict]:
        params: dict[str, Any] = {"state": "merged", "order_by": "updated_at", "sort": "desc"}
        if since_iso:
            params["updated_after"] = since_iso
        return list(self.paginate(f"/projects/{pid(project)}/merge_requests", max_pages=5, **params))

    def release(self, project: str | int, tag: str) -> dict | None:
        try:
            return self.get(f"/projects/{pid(project)}/releases/{quote(tag, safe='')}")
        except GitLabError as e:
            if e.status in (403, 404):
                return None
            raise

    def upsert_release_notes(self, project: str | int, tag: str, description: str, *, overwrite_human: bool = False) -> dict:
        """Create the GitLab release, or fill its description. Never clobbers notes a person wrote."""
        existing = self.release(project, tag)
        if existing is None:
            return self._req("POST", f"/projects/{pid(project)}/releases",
                             json={"tag_name": tag, "name": tag, "description": description}).json()
        current = (existing.get("description") or "").strip()
        if current and "generated-by: contrail" not in current and not overwrite_human:
            # A maintainer wrote notes already: append ours below theirs instead of replacing.
            description = current + "\n\n---\n\n" + description
        return self._req("PUT", f"/projects/{pid(project)}/releases/{quote(tag, safe='')}",
                         json={"description": description}).json()

    def create_issue(self, project: str | int, title: str, description: str, labels: list[str] | None = None) -> dict:
        return self._req("POST", f"/projects/{pid(project)}/issues",
                         json={"title": title, "description": description, "labels": ",".join(labels or [])}).json()

    def compare_url(self, project_path: str, a: str, b: str) -> str:
        return f"{self.web}/{project_path}/-/compare/{quote(a, safe='')}...{quote(b, safe='')}"

    def tag_url(self, project_path: str, tag: str) -> str:
        return f"{self.web}/{project_path}/-/releases/{quote(tag, safe='')}"

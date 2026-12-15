"""Entry helpers shared by the API, the worker and the CLI."""

from __future__ import annotations

import datetime as dt
import logging
import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import Entry, Release, Usage
from .llm import get_llm
from .search import SearchIndex, embedding_text

log = logging.getLogger(__name__)
ID_RE = re.compile(r"^[a-z0-9][a-z0-9\-]{1,63}$")


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:60].strip("-")
    return s if len(s) >= 2 else f"entry-{s or 'x'}"


def unique_id(s: Session, base: str) -> str:
    base = slugify(base)
    cand, n = base, 2
    while s.get(Entry, cand) is not None:
        cand = f"{base[:58]}-{n}"
        n += 1
    return cand


def _iso(v: Any) -> Any:
    return v.isoformat() + "Z" if isinstance(v, dt.datetime) else v


def usage_counts(s: Session, ids: list[str] | None = None) -> dict[str, dict[str, int]]:
    q = select(Usage.entry_id, func.count(Usage.id), func.count(func.distinct(Usage.team))).group_by(Usage.entry_id)
    if ids is not None:
        q = q.where(Usage.entry_id.in_(ids))
    return {eid: {"users": n, "teams": t} for eid, n, t in s.execute(q)}


def entry_dict(e: Entry, usage: dict[str, int] | None = None, *, include_embedding: bool = False) -> dict[str, Any]:
    d = {
        "id": e.id, "name": e.name, "summary": e.summary, "description": e.description,
        "problem_solved": e.problem_solved, "inputs": e.inputs or [], "outputs": e.outputs or [],
        "owner_username": e.owner_username, "owner_name": e.owner_name, "owner_team": e.owner_team,
        "links": e.links or {}, "tags": e.tags or {}, "suggested_tags": e.suggested_tags or [],
        "depends_on": e.depends_on or [], "package_names": e.package_names or [],
        "gitlab_project": e.gitlab_project, "gitlab_project_id": e.gitlab_project_id,
        "access_note": e.access_note, "visibility": e.visibility or "common", "tenants": e.tenants or [],
        "status": e.status, "ai": e.ai or {},
        "latest_release": e.latest_release, "created_by": e.created_by,
        "created_at": _iso(e.created_at), "updated_at": _iso(e.updated_at),
        "published_at": _iso(e.published_at), "last_activity_at": _iso(e.last_activity_at),
        "usage_count": (usage or {}).get("users", 0), "usage_teams": (usage or {}).get("teams", 0),
    }
    if include_embedding:
        d["embedding"] = e.embedding
        d["embedding_key"] = e.embedding_key or ""
    return d


def all_entries(s: Session, statuses: tuple[str, ...] = ("published",), *, include_embedding: bool = True) -> list[dict]:
    rows = s.scalars(select(Entry).where(Entry.status.in_(statuses))).all()
    counts = usage_counts(s)
    return [entry_dict(e, counts.get(e.id), include_embedding=include_embedding) for e in rows]


def build_index(s: Session, statuses: tuple[str, ...] = ("published",), principal=None) -> SearchIndex:
    """Search index of what `principal` may see. Restricted entries never enter another user's index,
    so they can't leak through search, 'Ask', duplicate checks or ranking."""
    entries = all_entries(s, statuses)
    if principal is not None:
        from .security import can_view_entry
        entries = [e for e in entries if can_view_entry(principal, e)]
    return SearchIndex(entries)


def query_embedding(text: str) -> list[float] | None:
    llm = get_llm()
    if not llm or not text.strip():
        return None
    try:
        vecs = llm.embed([text])
        return vecs[0] if vecs else None
    except Exception as exc:  # embeddings are a bonus; never fail a search over them
        log.warning("embedding failed, falling back to keyword search: %s", exc)
        return None


def query_embeddings(s: Session, text: str, index: SearchIndex) -> dict[str, list[float]]:
    """Embed the query once per AI/model that embedded the entries in `index` (only AIs already cleared
    for content this person can see). Keyed like Entry.embedding_key; "" = legacy vectors from the default AI."""
    from .airouting import DEFAULT_ID, Route, client_for, embedding_key, ensure_default
    from .db import AIConnection
    if not text.strip():
        return {}
    keys = {e.get("embedding_key") or "" for e in index.entries if e.get("embedding")}
    out: dict[str, list[float]] = {}
    for key in sorted(keys):
        conn_id = key.split("/", 1)[0] if key else DEFAULT_ID
        c = s.get(AIConnection, conn_id) or (ensure_default(s) if conn_id == DEFAULT_ID else None)
        client = client_for(c) if c else None
        if client is None or (key and embedding_key(Route(conn_id, client)) != key):
            continue  # AI gone or model changed: those entries fall back to keyword matching until re-embedded
        try:
            vecs = client.embed([text])
            if vecs:
                out[key] = vecs[0]
        except Exception as exc:  # embeddings are a bonus; never fail a search over them
            log.warning("query embedding via %s failed: %s", conn_id, exc)
    return out


def refresh_embedding(e: Entry, s: Session | None = None) -> None:
    """Embed with an AI cleared for this entry; no cleared AI means no embedding (keyword search only)."""
    from sqlalchemy.orm import object_session

    from .airouting import embedding_key, route_entry
    s = s or object_session(e)
    r = route_entry(s, e) if s is not None else None
    if r is None or not r.ok:
        e.embedding, e.embedding_key = None, ""
        return
    try:
        vecs = r.client.embed([embedding_text(entry_dict(e))])
        if vecs:
            e.embedding, e.embedding_key = vecs[0], embedding_key(r)
        else:
            e.embedding, e.embedding_key = None, ""
    except Exception as exc:
        log.warning("embedding for %s failed: %s", e.id, exc)


def dependents_of(s: Session, entry_id: str, principal=None) -> dict[str, list[dict[str, Any]]]:
    """Who to tell when this entry ships a release: entries that depend on it, and people who use it.
    With `principal`, restricted dependents that person can't see are left out."""
    from .security import can_view_entry
    entries = []
    for e in s.scalars(select(Entry).where(Entry.status != "archived")).all():
        if principal is not None and not can_view_entry(principal, e):
            continue
        if entry_id in (e.depends_on or []):
            entries.append({"id": e.id, "name": e.name, "owner_username": e.owner_username,
                            "owner_name": e.owner_name, "gitlab_project": e.gitlab_project,
                            "gitlab_project_id": e.gitlab_project_id})
    users = [{"username": u.username, "team": u.team, "project": u.project, "source": u.source}
             for u in s.scalars(select(Usage).where(Usage.entry_id == entry_id)).all()]
    return {"entries": entries, "users": users}


def release_dict(r: Release) -> dict[str, Any]:
    return {
        "id": r.id, "entry_id": r.entry_id, "gitlab_project": r.gitlab_project, "tag": r.tag,
        "previous_tag": r.previous_tag, "web_url": r.web_url, "compare_url": r.compare_url,
        "summary": r.summary or {}, "notes_md": r.notes_md, "risk": r.risk, "breaking": r.breaking,
        "units_flag": r.units_flag, "stats": r.stats or {}, "status": r.status, "error": r.error,
        "approved_by": r.approved_by, "created_at": _iso(r.created_at), "published_at": _iso(r.published_at),
        "entry_name": r.entry.name if r.entry else None,
    }

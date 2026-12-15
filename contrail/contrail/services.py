"""Business logic used by API routes, jobs and the CLI (keeps routes thin)."""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import ai
from .catalog import ID_RE, unique_id
from .db import Entry, audit, utcnow
from .gitlab import GitLab
from .jobs import enqueue
from .llm import get_llm
from .notify import emit_event, email_for, send_email
from .settings import get_settings
from .taxonomy import get_taxonomy

EDITABLE = ("name", "summary", "description", "problem_solved", "inputs", "outputs", "owner_username", "owner_name",
            "owner_team", "links", "tags", "depends_on", "package_names", "gitlab_project", "access_note",
            "visibility", "tenants")


LINK_ORDER = ("launch", "repo", "docs")  # well-known links; any other label is allowed too
_LINK_KEY = re.compile(r"[^a-z0-9]+")


def clean_links(links: dict[str, Any] | None) -> dict[str, str]:
    """Labels become short slugs; URLs must be http(s) (no javascript:, file: etc). Empty ones are dropped."""
    out: dict[str, str] = {}
    for k, v in (links or {}).items():
        key = _LINK_KEY.sub("-", str(k).strip().lower()).strip("-")[:40]
        url = str(v or "").strip()
        if not key or not url:
            continue
        if not re.match(r"^https?://[^\s]+$", url, re.I):
            raise ServiceError(400, f"Link '{k}' must be a full http(s) address")
        out[key] = url[:2000]
    if len(out) > 20:
        raise ServiceError(400, "At most 20 links per entry")
    return out


def gitlab_project_from_url(url: str) -> str:
    """https://gitlab.example.com/aero/tools/wt-convert(.git)(/-/tree/main) -> aero/tools/wt-convert, on our GitLab only."""
    from .settings import get_settings
    base = get_settings().gitlab_url.rstrip("/")
    url = (url or "").strip()
    if not base or not url.lower().startswith(base.lower() + "/"):
        return ""
    path = url[len(base) + 1:].split("/-/")[0].split("?")[0].split("#")[0].strip("/")
    path = path[:-4] if path.endswith(".git") else path
    return path if "/" in path else ""


class ServiceError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def apply_fields(s: Session, e: Entry, data: dict[str, Any], actor: str) -> list[str]:
    """Copy editable fields, normalising tags. Returns which fields changed."""
    changed = []
    for key in EDITABLE:
        if key not in data or data[key] is None:
            continue
        value = data[key]
        if key == "tags":
            value, rejected = get_taxonomy().normalize(value)
            if rejected:
                e.suggested_tags = sorted(set(e.suggested_tags or []) | set(rejected))
        if key == "owner_username":
            from .security import normalise_user
            value = normalise_user(value)
        if key == "links":
            value = clean_links(value)
        if key == "tenants":
            value = sorted(set(value))
        if key == "depends_on":
            value = [v for v in dict.fromkeys(value) if v != e.id and s.get(Entry, v) is not None]
        if getattr(e, key) != value:
            setattr(e, key, value)
            changed.append(key)
    # No separate "GitLab project" field to fill in: a repo link on our GitLab is enough to track releases.
    if not e.gitlab_project:
        derived = gitlab_project_from_url((e.links or {}).get("repo", ""))
        if derived:
            e.gitlab_project = derived
            changed.append("gitlab_project")
    # A person editing an AI-written field takes ownership of it.
    ai_meta = dict(e.ai or {})
    if ai_meta.get("fields"):
        ai_meta["fields"] = [f for f in ai_meta["fields"] if f not in changed]
        e.ai = ai_meta
    return changed


def create_entry(s: Session, data: dict[str, Any], actor: str, *, publish: bool = False) -> Entry:
    if not (data.get("name") or "").strip():
        raise ServiceError(400, "name is required")
    wanted = data.get("id")
    if wanted:
        if not ID_RE.match(wanted):
            raise ServiceError(400, "id must be 2-64 lowercase letters, digits and dashes")
        if s.get(Entry, wanted):
            raise ServiceError(409, f"An entry with id '{wanted}' already exists")
        eid = wanted
    else:
        eid = unique_id(s, data["name"])
    e = Entry(id=eid, created_by=actor, status="draft", ai=data.get("ai") or {},
              suggested_tags=list(data.get("suggested_tags") or []),
              gitlab_project_id=data.get("gitlab_project_id"))
    if not data.get("owner_username"):
        data = {**data, "owner_username": actor if not actor.startswith("api:") else ""}
    apply_fields(s, e, data, actor)
    e.tags = e.tags or get_taxonomy().normalize({})[0]
    s.add(e)
    s.flush()
    audit(s, actor, "entry.created", e.id, ai=bool((e.ai or {}).get("drafted")))
    if publish:
        publish_entry(s, e, actor)
    else:
        emit_event(s, "entry.drafted", {"entry_id": e.id, "name": e.name})
    enqueue(s, "embed_entry", {"entry_id": e.id}, dedupe_key=f"embed:{e.id}")
    return e


def publish_entry(s: Session, e: Entry, actor: str) -> Entry:
    if not e.summary:
        raise ServiceError(400, "Add a one-line summary before publishing")
    t = e.tags or {}
    if not t.get("type") or not t.get("maturity"):
        raise ServiceError(400, "Pick a type and maturity before publishing")
    first = e.status != "published"
    e.status = "published"
    e.published_at = e.published_at or utcnow()
    if (e.ai or {}).get("drafted"):
        e.ai = {**(e.ai or {}), "confirmed_by": actor, "confirmed_at": utcnow().isoformat() + "Z"}
    audit(s, actor, "entry.published", e.id)
    if first:
        emit_event(s, "entry.published", {"entry_id": e.id, "name": e.name, "summary": e.summary, "tags": e.tags,
                                          "owner": e.owner_username})
    return e


def update_entry(s: Session, e: Entry, data: dict[str, Any], actor: str) -> list[str]:
    changed = apply_fields(s, e, data, actor)
    if changed:
        audit(s, actor, "entry.updated", e.id, fields=changed)
        if e.status == "published":
            emit_event(s, "entry.updated", {"entry_id": e.id, "fields": changed})
        if set(changed) & {"name", "summary", "description", "problem_solved", "tags", "visibility", "tenants"}:
            enqueue(s, "embed_entry", {"entry_id": e.id}, dedupe_key=f"embed:{e.id}")
    return changed


def create_draft_from_project(s: Session, project: str, *, actor: str, owner: str | None = None) -> Entry:
    """Read a GitLab repo, let the model draft the card, save as a draft, ask the owner to confirm."""
    from .airouting import route, tenants_for_project
    if get_llm() is None:
        raise ServiceError(503, "AI is switched off")
    gl = GitLab.from_settings()
    material, meta = ai.gather_project_material(gl, project)
    existing = s.scalars(select(Entry).where(Entry.gitlab_project == meta["gitlab_project"])).first()
    if existing:
        return existing
    tenants = tenants_for_project(s, meta["gitlab_project"])
    visibility = "restricted" if tenants else "common"
    r = route(s, visibility, tenants)
    if r.ok:
        draft = ai.draft_card(r.client, get_taxonomy(), material, context=f"GitLab project {meta['gitlab_project']}")
    else:  # no AI cleared for this program's code: an empty draft for the owner to fill in
        name = meta["gitlab_project"].rsplit("/", 1)[-1].replace("-", " ").replace("_", " ").title()
        draft = {"name": name, "summary": "", "ai": {"drafted": False, "note": r.reason}}
    data = {**draft, "visibility": visibility, "tenants": tenants,
            "gitlab_project": meta["gitlab_project"], "gitlab_project_id": meta["gitlab_project_id"],
            "links": {"repo": meta.get("web_url"), **meta.get("card_links", {})}, "owner_username": owner or (actor if not actor.startswith("api:") else "")}
    e = create_entry(s, data, actor)
    if meta.get("last_activity_at"):
        try:
            e.last_activity_at = dt.datetime.fromisoformat(meta["last_activity_at"].replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            pass
    ask_owner_to_confirm(s, e)
    return e


def ask_owner_to_confirm(s: Session, e: Entry) -> bool:
    to = email_for(s, e.owner_username)
    if not to:
        return False
    url = f"{get_settings().public_url}/#/entry/{e.id}"
    q = (e.ai or {}).get("questions_for_owner") or []
    text = (f"Contrail drafted a catalog card for {e.name} so others can find and reuse it.\n\n"
            f"{e.summary}\n\nIs it right? Confirm, fix or discard it (about 30 seconds): {url}"
            + ("\n\nThe AI wasn't sure about:\n" + "\n".join(f"- {x}" for x in q) if q else ""))
    return send_email([to], f"[Contrail] Is this right? {e.name}", text, event="entry.confirm", actor="contrail")


def stale_entries(s: Session, days: int) -> list[Entry]:
    cutoff = utcnow() - dt.timedelta(days=days)
    out = []
    for e in s.scalars(select(Entry).where(Entry.status == "published")).all():
        last = max([d for d in (e.last_activity_at, e.updated_at, e.published_at) if d] or [e.created_at])
        if last < cutoff and (e.tags or {}).get("maturity") != "deprecated":
            out.append(e)
    return out

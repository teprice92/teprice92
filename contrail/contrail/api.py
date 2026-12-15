"""REST API: /api/v1/... (OpenAPI at /api/openapi.json, interactive docs at /api/docs)."""

from __future__ import annotations

import datetime as dt
import hmac
import secrets
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import ai, schemas
from .catalog import (build_index, dependents_of, entry_dict, query_embedding, release_dict, usage_counts)
from .db import (ApiKey, AuditLog, Entry, Follow, Job, Release, Tenant, TenantMember, Usage, WebhookSubscription, audit,
                 get_session, utcnow)
from .gitlab import GitLab, GitLabError
from .jobs import enqueue
from .llm import LLMError, get_llm
from .notify import EVENTS, emit_event
from .search import SearchIndex
from .security import Principal, can_edit, can_view_entry, current, new_api_key, require
from .services import ServiceError, create_entry, publish_entry, update_entry
from .settings import get_settings
from .taxonomy import get_taxonomy

router = APIRouter(prefix="/api/v1")


def _svc(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except ServiceError as e:
        raise HTTPException(e.status, e.message)


def _llm():
    llm = get_llm()
    if llm is None:
        raise HTTPException(503, "AI features are switched off on this server (LLM_PROVIDER=off)")
    return llm


def _entry_out(s: Session, e: Entry, p: Principal, usage: dict | None = None) -> dict[str, Any]:
    if usage is None:
        usage = usage_counts(s, [e.id]).get(e.id)
    d = entry_dict(e, usage)
    d["can_edit"] = can_edit(p, e.owner_username, e.created_by)
    return d


def _check_visibility(s: Session, p: Principal, visibility: str | None, tenants: list[str] | None,
                      existing: list[str] | None = None) -> None:
    """Validate a visibility change. You can only restrict to tenants you belong to (admins and
    service keys excepted); tenants already on the entry may stay."""
    if visibility not in (None, "common", "restricted"):
        raise HTTPException(400, "visibility must be 'common' or 'restricted'")
    if visibility == "restricted" and p.source == "browser" and get_settings().restricted_requires_sso:
        raise HTTPException(403, "Restricting who can see an entry needs SSO sign-in (or an API key)")
    if tenants is None:
        return
    known = {t.id for t in s.scalars(select(Tenant).where(Tenant.id.in_(tenants or ["-"]))).all()}
    unknown = set(tenants) - known
    if unknown:
        raise HTTPException(400, f"Unknown tenants: {', '.join(sorted(unknown))}")
    if p.is_admin:
        return
    not_mine = set(tenants) - p.tenants - set(existing or [])
    if not_mine:
        raise HTTPException(403, f"You can only share with teams/programs you belong to (not: {', '.join(sorted(not_mine))})")


def _get_entry(s: Session, entry_id: str, p: Principal) -> Entry:
    e = s.get(Entry, entry_id)
    if e is None or not can_view_entry(p, e):
        raise HTTPException(404, "No such entry")
    if e.status == "draft" and not can_edit(p, e.owner_username, e.created_by):
        raise HTTPException(404, "No such entry")
    return e


# ================================================================== meta

@router.get("/health", tags=["meta"])
def health(s: Session = Depends(get_session)):
    s.execute(select(1))
    st = get_settings()
    return {"ok": True, "ai": st.ai_enabled, "provider": st.llm_provider, "semantic_search": bool(st.embed_model),
            "gitlab": bool(st.gitlab_token)}


@router.get("/me", tags=["meta"])
def me(p: Principal = Depends(current)):
    st = get_settings()
    return {"username": p.username, "source": p.source, "scopes": sorted(p.scopes), "is_admin": p.is_admin,
            "tenants": sorted(p.tenants), "tenant_admin": sorted(p.tenant_admin),
            "restricted_requires_sso": st.restricted_requires_sso,
            "app_title": st.app_title, "org_name": st.org_name, "ai": st.ai_enabled,
            "release_notes_mode": st.release_notes_mode}


@router.get("/taxonomy", tags=["meta"])
def taxonomy():
    return get_taxonomy().as_dict()


@router.get("/events", tags=["webhooks"], summary="Event names you can subscribe to")
def events():
    return {"events": list(EVENTS), "signature": "X-Contrail-Signature: sha256=HMAC_SHA256(secret, raw_body)",
            "headers": ["X-Contrail-Event", "X-Contrail-Delivery", "X-Contrail-Signature"]}


@router.get("/stats", tags=["meta"], summary="Numbers for dashboards")
def stats(s: Session = Depends(get_session), p: Principal = Depends(current)):
    since = utcnow() - dt.timedelta(days=30)
    visible = [e for e in s.scalars(select(Entry).where(Entry.status == "published")).all() if can_view_entry(p, e)]
    ids = {e.id for e in visible}
    total = len(visible)
    new30 = sum(1 for e in visible if e.published_at and e.published_at >= since)
    rel30 = sum(1 for r in s.scalars(select(Release).where(Release.status == "published", Release.published_at >= since)).all()
                if r.entry_id in ids)
    counts = {k: v for k, v in usage_counts(s).items() if k in ids}
    top = sorted(counts.items(), key=lambda kv: -kv[1]["users"])[:10]
    names = {e.id: e.name for e in visible}
    by_disc: dict[str, int] = {}
    for e in visible:
        for d in (e.tags or {}).get("discipline") or []:
            by_disc[d] = by_disc.get(d, 0) + 1
    return {"entries": total, "new_last_30_days": new30, "releases_last_30_days": rel30,
            "most_reused": [{"id": k, "name": names.get(k, k), **v} for k, v in top],
            "by_discipline": dict(sorted(by_disc.items(), key=lambda kv: -kv[1]))}


# ================================================================== entries

@router.get("/entries", response_model=schemas.SearchResponse, tags=["entries"],
            summary="List or search entries (hybrid keyword + semantic)")
def list_entries(
    q: str = Query("", description="Free text: 'convert wind tunnel data', 'NASTRAN post-processing'"),
    discipline: Optional[str] = None, type: Optional[str] = None, maturity: Optional[str] = None,
    topic: Optional[str] = None, owner: Optional[str] = None, team: Optional[str] = None,
    tenant: Optional[str] = Query(None, description="Only entries shared with this team/program"),
    visibility: Optional[str] = Query(None, pattern="^(common|restricted)$"),
    status: str = Query("published", pattern="^(published|draft|archived|all)$"),
    mine: bool = Query(False, description="Only entries I own or created"),
    limit: int = Query(24, ge=1, le=200), offset: int = Query(0, ge=0),
    s: Session = Depends(get_session), p: Principal = Depends(current),
):
    statuses = ("published", "draft", "archived") if status == "all" else (status,)
    index = build_index(s, statuses, principal=p)
    if tenant or visibility:
        index = SearchIndex([d for d in index.entries
                             if (not tenant or tenant in (d.get("tenants") or []))
                             and (not visibility or d.get("visibility", "common") == visibility)])
    qe = query_embedding(q) if q.strip() else None
    total, hits = index.search(q, query_embedding=qe, limit=10_000 if mine or "draft" in statuses else limit,
                               offset=0 if mine or "draft" in statuses else offset,
                               filters={"discipline": discipline, "type": type, "maturity": maturity, "topic": topic,
                                        "owner": owner, "team": team}, min_score=0.02 if q.strip() else 0.0)
    out = []
    for score, d in hits:
        editable = can_edit(p, d["owner_username"], d["created_by"])
        if d["status"] == "draft" and not editable:
            continue
        if mine and not (p.username and p.username in {d["owner_username"].lower(), d["created_by"].lower()}):
            continue
        d = {k: v for k, v in d.items() if k != "embedding"} | {"can_edit": editable}
        out.append({"score": score, "entry": d})
    if mine or "draft" in statuses:
        total, out = len(out), out[offset : offset + limit]
    return {"total": total, "limit": limit, "offset": offset, "semantic": qe is not None, "results": out}


@router.post("/entries", response_model=schemas.Entry, status_code=201, tags=["entries"])
def create(body: schemas.EntryCreate, s: Session = Depends(get_session), p: Principal = Depends(require("write"))):
    data = body.model_dump(exclude_none=True)
    publish = data.pop("publish", False)
    _check_visibility(s, p, data.get("visibility"), data.get("tenants"))
    if "tags" in data:
        data["tags"] = body.tags.model_dump()
    e = _svc(create_entry, s, data, p.username, publish=publish)
    return _entry_out(s, e, p)


@router.get("/entries/{entry_id}", response_model=schemas.Entry, tags=["entries"])
def get_entry(entry_id: str, s: Session = Depends(get_session), p: Principal = Depends(current)):
    return _entry_out(s, _get_entry(s, entry_id, p), p)


@router.patch("/entries/{entry_id}", response_model=schemas.Entry, tags=["entries"])
def patch_entry(entry_id: str, body: schemas.EntryPatch, s: Session = Depends(get_session),
                p: Principal = Depends(require("write"))):
    e = _get_entry(s, entry_id, p)
    if not can_edit(p, e.owner_username, e.created_by):
        raise HTTPException(403, "Only the owner or an admin can edit this entry")
    data = body.model_dump(exclude_unset=True)
    if body.tags is not None:
        data["tags"] = body.tags.model_dump()
    _check_visibility(s, p, data.get("visibility"), data.get("tenants"), existing=e.tenants)
    _svc(update_entry, s, e, data, p.username)
    return _entry_out(s, e, p)


@router.post("/entries/{entry_id}/publish", response_model=schemas.Entry, tags=["entries"],
             summary="Publish a draft (confirms an AI-drafted card)")
def publish(entry_id: str, s: Session = Depends(get_session), p: Principal = Depends(require("write"))):
    e = _get_entry(s, entry_id, p)
    if not can_edit(p, e.owner_username, e.created_by):
        raise HTTPException(403, "Only the owner or an admin can publish this entry")
    _svc(publish_entry, s, e, p.username)
    return _entry_out(s, e, p)


@router.post("/entries/{entry_id}/archive", response_model=schemas.Entry, tags=["entries"])
def archive(entry_id: str, s: Session = Depends(get_session), p: Principal = Depends(require("write"))):
    e = _get_entry(s, entry_id, p)
    if not can_edit(p, e.owner_username, e.created_by):
        raise HTTPException(403, "Only the owner or an admin can archive this entry")
    e.status = "archived"
    audit(s, p.username, "entry.archived", e.id)
    emit_event(s, "entry.archived", {"entry_id": e.id})
    return _entry_out(s, e, p)


@router.delete("/entries/{entry_id}", status_code=204, tags=["entries"], summary="Discard a draft")
def discard(entry_id: str, s: Session = Depends(get_session), p: Principal = Depends(require("write"))):
    e = _get_entry(s, entry_id, p)
    if not can_edit(p, e.owner_username, e.created_by):
        raise HTTPException(403, "Only the owner or an admin can discard this entry")
    if e.status != "draft":
        raise HTTPException(409, "Only drafts can be deleted; archive published entries instead")
    for u in list(e.usages):
        s.delete(u)
    s.delete(e)
    audit(s, p.username, "entry.discarded", entry_id)


@router.get("/entries/{entry_id}/releases", response_model=list[schemas.Release], tags=["entries", "releases"])
def entry_releases(entry_id: str, s: Session = Depends(get_session), p: Principal = Depends(current)):
    e = _get_entry(s, entry_id, p)
    rows = s.scalars(select(Release).where(Release.entry_id == e.id).order_by(Release.created_at.desc()).limit(50)).all()
    return [release_dict(r) | {"can_approve": can_edit(p, e.owner_username, e.created_by)} for r in rows]


@router.get("/entries/{entry_id}/dependents", tags=["entries"], summary="Entries and people that depend on this entry")
def entry_dependents(entry_id: str, s: Session = Depends(get_session), p: Principal = Depends(current)):
    _get_entry(s, entry_id, p)
    return dependents_of(s, entry_id, principal=p)


@router.get("/entries/{entry_id}/history", tags=["entries"])
def entry_history(entry_id: str, s: Session = Depends(get_session), p: Principal = Depends(current)):
    _get_entry(s, entry_id, p)
    rows = s.scalars(select(AuditLog).where(AuditLog.target == entry_id).order_by(AuditLog.id.desc()).limit(100)).all()
    return [{"at": r.created_at.isoformat() + "Z", "actor": r.actor, "action": r.action, "detail": r.detail} for r in rows]


@router.post("/entries/{entry_id}/usage", tags=["entries"], summary="'I use this' (counts reuse; you'll hear about breaking releases)")
def add_usage(entry_id: str, body: schemas.UsageIn, s: Session = Depends(get_session), p: Principal = Depends(require("write"))):
    e = _get_entry(s, entry_id, p)
    exists = s.scalars(select(Usage).where(Usage.entry_id == e.id, Usage.username == p.username, Usage.project == body.project)).first()
    if not exists:
        s.add(Usage(entry_id=e.id, username=p.username, team=body.team, project=body.project))
        audit(s, p.username, "usage.added", e.id, project=body.project)
        emit_event(s, "usage.added", {"entry_id": e.id, "username": p.username, "team": body.team, "project": body.project})
    s.flush()
    return usage_counts(s, [e.id]).get(e.id, {"users": 0, "teams": 0})


@router.delete("/entries/{entry_id}/usage", tags=["entries"])
def remove_usage(entry_id: str, project: str = "", s: Session = Depends(get_session), p: Principal = Depends(require("write"))):
    for u in s.scalars(select(Usage).where(Usage.entry_id == entry_id, Usage.username == p.username, Usage.project == project)).all():
        s.delete(u)
    s.flush()
    return usage_counts(s, [entry_id]).get(entry_id, {"users": 0, "teams": 0})


@router.post("/similar", response_model=list[schemas.SearchHit], tags=["entries"],
             summary="Duplicate check: what already exists that's like this?")
def similar(body: schemas.SimilarRequest, s: Session = Depends(get_session), p: Principal = Depends(current)):
    index = build_index(s, principal=p)
    _, hits = index.search(body.text, query_embedding=query_embedding(body.text), limit=body.limit, min_score=0.12,
                           exclude_ids={body.exclude_id} if body.exclude_id else None)
    return [{"score": sc, "entry": {k: v for k, v in d.items() if k != "embedding"}} for sc, d in hits]


# ================================================================== AI

@router.post("/ai/draft", response_model=schemas.DraftResponse, tags=["ai"],
             summary="Draft a catalog card from pasted text or a GitLab project")
def ai_draft(body: schemas.DraftRequest, s: Session = Depends(get_session), p: Principal = Depends(require("ai"))):
    llm = _llm()
    if not body.text and not body.gitlab_project:
        raise HTTPException(400, "Send text or gitlab_project")
    source: dict[str, Any] = {}
    if body.gitlab_project:
        existing = s.scalars(select(Entry).where(Entry.gitlab_project == body.gitlab_project)).first()
        if existing and not can_view_entry(p, existing):
            existing = None
        try:
            material, source = ai.gather_project_material(GitLab.from_settings(), body.gitlab_project)
        except GitLabError as exc:
            raise HTTPException(502, f"Couldn't read that project from GitLab: {exc}")
        if existing:
            source["existing_entry_id"] = existing.id
        if body.text:
            material += f"\n## Notes from the person submitting\n{body.text}"
    else:
        material = body.text or ""
    try:
        draft = ai.draft_card(llm, get_taxonomy(), material, context=body.context or "")
    except LLMError as exc:
        raise HTTPException(502, str(exc))
    if source:
        draft["gitlab_project"] = source.get("gitlab_project")
        draft["gitlab_project_id"] = source.get("gitlab_project_id")
        draft["links"] = {"repo": source.get("web_url"), **(source.get("card_links") or {})}
        if source.get("visibility") == "private":
            # A private repo's card starts restricted: to the caller's teams if they have any, else owner-only.
            draft["visibility"], draft["tenants"] = "restricted", sorted(p.tenants)
    probe = f"{draft['name']}. {draft['summary']} {draft['problem_solved']}"
    _, hits = build_index(s, principal=p).search(probe, query_embedding=query_embedding(probe), limit=5, min_score=0.15)
    similar_hits = [{"score": sc, "entry": {k: v for k, v in d.items() if k != "embedding"}} for sc, d in hits]
    entry_id = None
    if body.save:
        e = _svc(create_entry, s, {**draft, "owner_username": p.username}, p.username)
        entry_id = e.id
    return {"draft": draft, "similar": similar_hits, "entry_id": entry_id, "source": source}


@router.post("/ai/tags", tags=["ai"], summary="Suggest tags from the taxonomy for any text")
def ai_tags(body: schemas.TextRequest, p: Principal = Depends(require("ai"))):
    try:
        return ai.suggest_tags(_llm(), get_taxonomy(), body.text)
    except LLMError as exc:
        raise HTTPException(502, str(exc))


@router.post("/ai/ask", response_model=schemas.AskResponse, tags=["ai"], summary="'Has anyone built X?'")
def ai_ask(body: schemas.AskRequest, s: Session = Depends(get_session), p: Principal = Depends(current)):
    _, hits = build_index(s, principal=p).search(body.question, query_embedding=query_embedding(body.question), limit=body.limit, min_score=0.05)
    candidates = [{k: v for k, v in d.items() if k != "embedding"} for _, d in hits]
    llm = get_llm()
    if llm is None or not candidates or not p.can("read"):
        msg = "Here are the closest matches." if candidates else "Nothing in the catalog matches yet. Consider posting the need so others can chime in."
        return {"answer": msg, "entries": candidates[:5], "ai": False}
    try:
        res = ai.ask(llm, body.question, candidates)
    except LLMError:
        return {"answer": "Here are the closest matches.", "entries": candidates[:5], "ai": False}
    by_id = {c["id"]: c for c in candidates}
    ordered = [by_id[i] for i in res["entry_ids"]] or candidates[:3]
    return {"answer": res["answer"], "entries": ordered, "ai": True}


# ================================================================== releases

def _release_visible(p: Principal, r: Release) -> bool:
    # Releases of projects with no catalog entry could be private repos: admins only until linked.
    return can_view_entry(p, r.entry) if r.entry is not None else p.is_admin


def _release_out(s: Session, r: Release, p: Principal) -> dict[str, Any]:
    e = r.entry
    can = p.is_admin or (e is not None and can_edit(p, e.owner_username, e.created_by)) or (p.source == "api" and p.can("write"))
    return release_dict(r) | {"can_approve": can}


@router.get("/releases", response_model=list[schemas.Release], tags=["releases"])
def list_releases(days: int = Query(30, ge=1, le=3650), status: str = Query("published", pattern="^(published|draft|pending|failed|ignored|all)$"),
                  risk: Optional[str] = Query(None, pattern="^(low|medium|high)$"), breaking: Optional[bool] = None,
                  entry_id: Optional[str] = None, limit: int = Query(50, ge=1, le=500),
                  s: Session = Depends(get_session), p: Principal = Depends(current)):
    q = select(Release).where(Release.created_at >= utcnow() - dt.timedelta(days=days))
    if status != "all":
        q = q.where(Release.status == status)
    if risk:
        q = q.where(Release.risk == risk)
    if breaking is not None:
        q = q.where(Release.breaking.is_(breaking))
    if entry_id:
        q = q.where(Release.entry_id == entry_id)
    rows = [r for r in s.scalars(q.order_by(Release.created_at.desc()).limit(limit * 3)).all() if _release_visible(p, r)][:limit]
    out = [_release_out(s, r, p) for r in rows]
    if status in ("draft", "pending", "failed", "all"):
        out = [r for r in out if r["status"] == "published" or r["can_approve"]]
    return out


@router.post("/releases", status_code=202, tags=["releases"],
             summary="Summarise a tag now (for CI jobs, or when webhooks aren't available)")
def trigger_release(body: schemas.ReleaseTrigger, s: Session = Depends(get_session), p: Principal = Depends(require("write"))):
    job = enqueue(s, "release", {"project": body.project, "tag": body.tag, "actor": p.username},
                  dedupe_key=f"release:{body.project}:{body.tag}")
    return {"queued": True, "job_id": job.id}


@router.get("/releases/{release_id}", response_model=schemas.Release, tags=["releases"])
def get_release(release_id: int, s: Session = Depends(get_session), p: Principal = Depends(current)):
    r = s.get(Release, release_id)
    if r is None or not _release_visible(p, r):
        raise HTTPException(404, "No such release")
    out = _release_out(s, r, p)
    if r.status != "published" and not out["can_approve"]:
        raise HTTPException(404, "No such release")
    return out


@router.post("/releases/{release_id}/approve", tags=["releases"],
             summary="Approve AI-drafted notes: writes GitLab release notes, updates the card, alerts dependents")
def approve_release(release_id: int, body: schemas.ApproveRequest, s: Session = Depends(get_session),
                    p: Principal = Depends(require("write"))):
    from .releases import publish_release
    r = s.get(Release, release_id)
    if r is None or not _release_visible(p, r):
        raise HTTPException(404, "No such release")
    if not _release_out(s, r, p)["can_approve"]:
        raise HTTPException(403, "Only the entry owner or an admin can approve these notes")
    if r.status == "published":
        raise HTTPException(409, "Already published")
    gl = GitLab.from_settings() if get_settings().gitlab_token else None
    result = publish_release(s, gl, r, p.username, notes_md=body.notes_md)
    return {"release": release_dict(r), **result}


@router.post("/releases/{release_id}/regenerate", status_code=202, tags=["releases"])
def regenerate_release(release_id: int, s: Session = Depends(get_session), p: Principal = Depends(require("write"))):
    r = s.get(Release, release_id)
    if r is None:
        raise HTTPException(404, "No such release")
    if not _release_out(s, r, p)["can_approve"]:
        raise HTTPException(403, "Only the entry owner or an admin can regenerate these notes")
    if r.status == "published":
        raise HTTPException(409, "Already published")
    r.status = "pending"
    job = enqueue(s, "release", {"project": r.gitlab_project_id or r.gitlab_project, "project_path": r.gitlab_project,
                                 "tag": r.tag}, dedupe_key=f"release:{r.gitlab_project}:{r.tag}")
    return {"queued": True, "job_id": job.id}


# ================================================================== me

@router.get("/me/follows", response_model=schemas.Follows, tags=["me"])
def get_follows(s: Session = Depends(get_session), p: Principal = Depends(require("write"))):
    f = s.get(Follow, p.username)
    return schemas.Follows(tags=f.tags, entries=f.entries, digest=f.digest, email=f.email or None) if f else schemas.Follows()


@router.put("/me/follows", response_model=schemas.Follows, tags=["me"])
def put_follows(body: schemas.Follows, s: Session = Depends(get_session), p: Principal = Depends(require("write"))):
    tax = get_taxonomy()
    tags = []
    for t in body.tags:
        cat, _, val = t.partition(":")
        c = tax.canonical(cat, val) if val else None
        if c:
            tags.append(f"{cat}:{c}")
    f = s.get(Follow, p.username) or Follow(username=p.username)
    f.tags, f.entries, f.digest = sorted(set(tags)), sorted(set(body.entries)), body.digest
    f.email = body.email or ""
    s.merge(f)
    return schemas.Follows(tags=f.tags, entries=f.entries, digest=f.digest, email=f.email or None)


@router.get("/me/inbox", tags=["me"], summary="Drafts waiting for me to confirm and release notes to approve")
def inbox(s: Session = Depends(get_session), p: Principal = Depends(require("write"))):
    u = p.username
    drafts = s.scalars(select(Entry).where(Entry.status == "draft", (Entry.owner_username == u) | (Entry.created_by == u))).all()
    owned_ids = [e.id for e in s.scalars(select(Entry).where(Entry.owner_username == u)).all()]
    rq = select(Release).where(Release.status.in_(("draft", "failed")))
    if not p.is_admin:
        rq = rq.where(Release.entry_id.in_(owned_ids or ["-"]))
    releases = s.scalars(rq.order_by(Release.created_at.desc()).limit(50)).all()
    return {"drafts": [_entry_out(s, e, p) for e in drafts], "releases": [_release_out(s, r, p) for r in releases]}


@router.get("/me/digest-preview", tags=["me"])
def digest_preview(days: int = 7, s: Session = Depends(get_session), p: Principal = Depends(require("write"))):
    from .digest import build_for, recent_activity
    f = s.get(Follow, p.username)
    if not f:
        return {"items": [], "note": "Follow some tags first"}
    return build_for(s, f, recent_activity(s, days), principal=p) or {"items": []}


# ================================================================== inbound GitLab webhook

@router.post("/webhooks/gitlab", status_code=202, tags=["webhooks"],
             summary="GitLab 'Tag push' / 'Release' events (set X-Gitlab-Token to GITLAB_WEBHOOK_SECRET)")
async def gitlab_webhook(request: Request, s: Session = Depends(get_session)):
    secret = get_settings().gitlab_webhook_secret
    token = request.headers.get("x-gitlab-token", "")
    if not secret or not hmac.compare_digest(token, secret):
        raise HTTPException(401, "Bad or missing X-Gitlab-Token")
    try:
        ev = await request.json()
    except ValueError:
        raise HTTPException(400, "Body must be JSON")
    from .releases import is_release_tag
    kind = ev.get("object_kind") or ev.get("event_name")
    project = (ev.get("project") or {})
    path = project.get("path_with_namespace") or ""
    pid = ev.get("project_id") or project.get("id")
    tag = None
    if kind == "tag_push":
        if (ev.get("after") or "").strip("0") == "":  # tag deleted
            return {"ignored": "tag deleted"}
        tag = (ev.get("ref") or "").removeprefix("refs/tags/")
    elif kind == "release" and ev.get("action") in ("create", None):
        tag = ev.get("tag")
    if not tag:
        return {"ignored": f"event {kind}"}
    if not is_release_tag(tag):
        return {"ignored": f"tag {tag} doesn't look like a release"}
    job = enqueue(s, "release", {"project": path or pid, "project_id": pid, "project_path": path, "tag": tag},
                  dedupe_key=f"release:{path or pid}:{tag}")
    return {"queued": True, "job_id": job.id, "project": path, "tag": tag}


# ================================================================== outbound webhooks

def _hook_admin(p: Principal = Depends(require("write"))) -> Principal:
    if not (p.is_admin or p.source == "api"):
        raise HTTPException(403, "Webhook subscriptions need an admin or an API key")
    return p


def _hook_out(w: WebhookSubscription, secret: bool = False) -> dict[str, Any]:
    return {"id": w.id, "name": w.name, "url": w.url, "events": w.events or [], "tenants": w.tenants or [], "active": w.active,
            "last_status": w.last_status, "failures": w.failures, "secret": w.secret if secret else None}


@router.get("/webhooks", response_model=list[schemas.WebhookOut], tags=["webhooks"])
def list_hooks(s: Session = Depends(get_session), p: Principal = Depends(_hook_admin)):
    q = select(WebhookSubscription)
    if not p.is_admin:
        q = q.where(WebhookSubscription.created_by == p.username)
    return [_hook_out(w) for w in s.scalars(q).all()]


@router.post("/webhooks", response_model=schemas.WebhookOut, status_code=201, tags=["webhooks"],
             summary="Subscribe a URL to Contrail events (signed with HMAC-SHA256)")
def add_hook(body: schemas.WebhookIn, s: Session = Depends(get_session), p: Principal = Depends(_hook_admin)):
    bad = set(body.events) - set(EVENTS)
    if bad:
        raise HTTPException(400, f"Unknown events: {', '.join(sorted(bad))}")
    _check_visibility(s, p, None, body.tenants)
    w = WebhookSubscription(name=body.name, url=body.url, events=body.events, secret=body.secret or secrets.token_hex(24),
                            created_by=p.username, tenants=body.tenants)
    s.add(w)
    s.flush()
    audit(s, p.username, "webhook.created", str(w.id), url=body.url)
    return _hook_out(w, secret=True)


@router.delete("/webhooks/{hook_id}", status_code=204, tags=["webhooks"])
def delete_hook(hook_id: int, s: Session = Depends(get_session), p: Principal = Depends(_hook_admin)):
    w = s.get(WebhookSubscription, hook_id)
    if w is None or (not p.is_admin and w.created_by != p.username):
        raise HTTPException(404, "No such webhook")
    s.delete(w)


@router.post("/webhooks/{hook_id}/test", tags=["webhooks"])
def test_hook(hook_id: int, s: Session = Depends(get_session), p: Principal = Depends(_hook_admin)):
    w = s.get(WebhookSubscription, hook_id)
    if w is None or (not p.is_admin and w.created_by != p.username):
        raise HTTPException(404, "No such webhook")
    job = enqueue(s, "webhook_delivery", {"subscription_id": w.id, "event": "ping", "data": {"hello": "from contrail"},
                                          "delivery_id": secrets.token_hex(8), "at": utcnow().isoformat() + "Z"}, max_attempts=1)
    return {"queued": True, "job_id": job.id}


# ================================================================== admin

admin_dep = require("admin")


@router.get("/admin/api-keys", response_model=list[schemas.ApiKeyOut], tags=["admin"])
def list_keys(s: Session = Depends(get_session), p: Principal = Depends(admin_dep)):
    return [_key_out(k) for k in s.scalars(select(ApiKey).order_by(ApiKey.id)).all()]


def _key_out(k: ApiKey, key: str | None = None) -> dict[str, Any]:
    return {"id": k.id, "name": k.name, "prefix": k.prefix, "scopes": k.scopes, "tenants": k.tenants or [], "created_by": k.created_by,
            "created_at": k.created_at.isoformat() + "Z" if k.created_at else None,
            "last_used_at": k.last_used_at.isoformat() + "Z" if k.last_used_at else None, "revoked": k.revoked, "key": key}


@router.post("/admin/api-keys", response_model=schemas.ApiKeyOut, status_code=201, tags=["admin"])
def create_key(body: schemas.ApiKeyIn, s: Session = Depends(get_session), p: Principal = Depends(admin_dep)):
    _check_visibility(s, p, None, body.tenants)
    row, key = new_api_key(s, body.name, list(body.scopes), created_by=p.username, tenants=body.tenants)
    audit(s, p.username, "api_key.created", body.name, scopes=row.scopes)
    return _key_out(row, key)


@router.delete("/admin/api-keys/{key_id}", status_code=204, tags=["admin"])
def revoke_key(key_id: int, s: Session = Depends(get_session), p: Principal = Depends(admin_dep)):
    k = s.get(ApiKey, key_id)
    if k is None:
        raise HTTPException(404, "No such key")
    k.revoked = True
    audit(s, p.username, "api_key.revoked", k.name)


@router.get("/admin/jobs", tags=["admin"])
def list_jobs(status: Optional[str] = None, limit: int = Query(100, le=500), s: Session = Depends(get_session),
              p: Principal = Depends(admin_dep)):
    q = select(Job).order_by(Job.id.desc()).limit(limit)
    if status:
        q = q.where(Job.status == status)
    return [{"id": j.id, "kind": j.kind, "status": j.status, "attempts": j.attempts, "error": j.error[:500],
             "payload": j.payload, "result": j.result, "created_at": j.created_at.isoformat() + "Z"} for j in s.scalars(q).all()]


@router.post("/admin/jobs/{job_id}/retry", tags=["admin"])
def retry_job(job_id: int, s: Session = Depends(get_session), p: Principal = Depends(admin_dep)):
    j = s.get(Job, job_id)
    if j is None:
        raise HTTPException(404, "No such job")
    j.status, j.attempts, j.run_after, j.error = "pending", 0, utcnow(), ""
    return {"queued": True}


@router.post("/admin/import-group", status_code=202, tags=["admin"],
             summary="Backfill: AI-draft a card for every project in a GitLab group; owners are asked to confirm")
def import_group(body: schemas.GroupImport, s: Session = Depends(get_session), p: Principal = Depends(admin_dep)):
    try:
        projects = GitLab.from_settings().group_projects(body.group, body.include_subgroups)
    except GitLabError as exc:
        raise HTTPException(502, str(exc))
    known = {e.gitlab_project for e in s.scalars(select(Entry).where(Entry.gitlab_project.is_not(None))).all()}
    queued = 0
    for pr in projects:
        path = pr.get("path_with_namespace")
        if not path or path in known:
            continue
        enqueue(s, "draft_from_project", {"project": path, "actor": p.username}, dedupe_key=f"draft:{path}")
        queued += 1
    return {"projects": len(projects), "queued": queued, "already_catalogued": len(projects) - queued}


@router.post("/admin/run/{task}", status_code=202, tags=["admin"], summary="Run a scheduled task now")
def run_task(task: str, s: Session = Depends(get_session), p: Principal = Depends(admin_dep)):
    allowed = {"digest", "scan_dependencies", "poll_tags", "stale_check"}
    if task not in allowed:
        raise HTTPException(400, f"task must be one of {sorted(allowed)}")
    job = enqueue(s, task, {}, dedupe_key=f"manual:{task}")
    return {"queued": True, "job_id": job.id}


# ================================================================== tenants (teams / programs)

def _tenant_out(s: Session, t: Tenant, p: Principal, members: bool = False) -> dict[str, Any]:
    mine = s.get(TenantMember, (t.id, p.username)) if p.username else None
    can_manage = p.is_admin or t.id in p.tenant_admin
    out = {"id": t.id, "name": t.name, "kind": t.kind, "description": t.description, "private_members": t.private_members,
           "is_member": t.id in p.tenants or mine is not None, "my_role": mine.role if mine else None, "can_manage": can_manage,
           "member_count": s.scalar(select(func.count()).select_from(TenantMember).where(TenantMember.tenant_id == t.id)) or 0}
    if can_manage:
        out["sso_groups"] = t.sso_groups or []
        out["teams_webhook_url"] = t.teams_webhook_url or ""
    if members:
        if t.private_members and not (can_manage or out["is_member"]):
            out["members"] = None  # hidden: e.g. a sensitive program
        else:
            out["members"] = [{"username": m.username, "role": m.role, "source": m.source}
                              for m in s.scalars(select(TenantMember).where(TenantMember.tenant_id == t.id)
                                                 .order_by(TenantMember.username)).all()]
    return out


@router.get("/tenants", tags=["tenants"], summary="Teams and programs (the toolset's shared directory)")
def list_tenants(kind: Optional[str] = Query(None, pattern="^(functional|program|group)$"),
                 members: bool = Query(False, description="Include member lists where you're allowed to see them"),
                 mine: bool = False, s: Session = Depends(get_session), p: Principal = Depends(current)):
    q = select(Tenant).order_by(Tenant.kind, Tenant.name)
    if kind:
        q = q.where(Tenant.kind == kind)
    out = [_tenant_out(s, t, p, members) for t in s.scalars(q).all()]
    return [t for t in out if t["is_member"]] if mine else out


@router.get("/tenants/{tenant_id}", tags=["tenants"])
def get_tenant(tenant_id: str, s: Session = Depends(get_session), p: Principal = Depends(current)):
    t = s.get(Tenant, tenant_id)
    if t is None:
        raise HTTPException(404, "No such team/program")
    return _tenant_out(s, t, p, members=True)


@router.post("/tenants", status_code=201, tags=["tenants"])
def create_tenant(body: schemas.TenantIn, s: Session = Depends(get_session), p: Principal = Depends(admin_dep)):
    from .catalog import ID_RE
    if not ID_RE.match(body.id):
        raise HTTPException(400, "id must be 2-64 lowercase letters, digits and dashes")
    if s.get(Tenant, body.id):
        raise HTTPException(409, "That id is taken")
    t = Tenant(id=body.id, name=body.name, kind=body.kind, description=body.description or "",
               private_members=body.private_members, sso_groups=[g.lower() for g in body.sso_groups],
               teams_webhook_url=body.teams_webhook_url or "")
    s.add(t)
    s.flush()
    audit(s, p.username, "tenant.created", t.id, kind=t.kind)
    return _tenant_out(s, t, p, members=True)


@router.patch("/tenants/{tenant_id}", tags=["tenants"])
def update_tenant(tenant_id: str, body: schemas.TenantPatch, s: Session = Depends(get_session), p: Principal = Depends(require("write"))):
    t = s.get(Tenant, tenant_id)
    if t is None:
        raise HTTPException(404, "No such team/program")
    if not (p.is_admin or tenant_id in p.tenant_admin):
        raise HTTPException(403, "Only admins or this team's admins can change it")
    data = body.model_dump(exclude_unset=True)
    if "sso_groups" in data and not p.is_admin:
        raise HTTPException(403, "Only admins can map SSO groups")
    for k, v in data.items():
        setattr(t, k, [g.lower() for g in v] if k == "sso_groups" else v)
    audit(s, p.username, "tenant.updated", t.id, fields=list(data))
    return _tenant_out(s, t, p, members=True)


@router.put("/tenants/{tenant_id}/members/{username}", tags=["tenants"])
def put_member(tenant_id: str, username: str, body: schemas.MemberIn, s: Session = Depends(get_session),
               p: Principal = Depends(require("write"))):
    from .security import normalise_user
    t = s.get(Tenant, tenant_id)
    if t is None:
        raise HTTPException(404, "No such team/program")
    if not (p.is_admin or tenant_id in p.tenant_admin):
        raise HTTPException(403, "Only admins or this team's admins can manage members")
    u = normalise_user(username)
    m = s.get(TenantMember, (tenant_id, u)) or TenantMember(tenant_id=tenant_id, username=u)
    m.role, m.source = body.role, "manual"
    s.merge(m)
    audit(s, p.username, "tenant.member_set", tenant_id, username=u, role=body.role)
    return {"tenant": tenant_id, "username": u, "role": body.role}


@router.delete("/tenants/{tenant_id}/members/{username}", status_code=204, tags=["tenants"])
def delete_member(tenant_id: str, username: str, s: Session = Depends(get_session), p: Principal = Depends(require("write"))):
    from .security import normalise_user
    if not (p.is_admin or tenant_id in p.tenant_admin):
        raise HTTPException(403, "Only admins or this team's admins can manage members")
    m = s.get(TenantMember, (tenant_id, normalise_user(username)))
    if m:
        s.delete(m)
        audit(s, p.username, "tenant.member_removed", tenant_id, username=m.username)

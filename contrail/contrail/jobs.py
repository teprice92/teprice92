"""Durable job queue in the database + an in-process worker and scheduler.

No Redis or Celery to run: jobs live in the `jobs` table, so they survive restarts and
you can see them in the admin API. Run the worker inside the API process (default) or
as its own container with `contrail worker` (set CONTRAIL_RUN_WORKER=false on the API).
"""

from __future__ import annotations

import datetime as dt
import logging
import threading
import time
import traceback
from typing import Any, Callable

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from .db import Entry, Job, get_state, session_scope, set_state, utcnow
from .settings import get_settings

log = logging.getLogger(__name__)
HANDLERS: dict[str, Callable[[Session, dict[str, Any]], dict[str, Any] | None]] = {}


def handler(kind: str):
    def deco(fn):
        HANDLERS[kind] = fn
        return fn
    return deco


def enqueue(s: Session, kind: str, payload: dict[str, Any], *, dedupe_key: str | None = None,
            run_after: dt.datetime | None = None, max_attempts: int = 3) -> Job:
    if dedupe_key:
        existing = s.scalars(select(Job).where(Job.dedupe_key == dedupe_key, Job.status.in_(("pending", "running")))).first()
        if existing:
            return existing
    job = Job(kind=kind, payload=payload, dedupe_key=dedupe_key, run_after=run_after or utcnow(), max_attempts=max_attempts)
    s.add(job)
    s.flush()
    return job


def claim_next(s: Session) -> Job | None:
    """Atomically take the oldest due job (safe with several workers)."""
    now = utcnow()
    stale = now - dt.timedelta(minutes=15)  # recover jobs from a worker that died mid-run
    candidate = s.scalars(
        select(Job).where(or_(Job.status == "pending", (Job.status == "running") & (Job.updated_at < stale)),
                          Job.run_after <= now).order_by(Job.id).limit(1)
    ).first()
    if candidate is None:
        return None
    res = s.execute(update(Job).where(Job.id == candidate.id, Job.updated_at == candidate.updated_at)
                    .values(status="running", attempts=Job.attempts + 1, updated_at=now))
    if res.rowcount != 1:
        return None
    s.refresh(candidate)
    return candidate


def run_one() -> bool:
    with session_scope() as s:
        job = claim_next(s)
        if job is None:
            return False
        job_id, kind, payload = job.id, job.kind, dict(job.payload or {})
    fn = HANDLERS.get(kind)
    try:
        if fn is None:
            raise RuntimeError(f"no handler for job kind {kind!r}")
        with session_scope() as s:
            result = fn(s, payload) or {}
        with session_scope() as s:
            j = s.get(Job, job_id)
            j.status, j.result, j.error = "done", result, ""
    except Exception as exc:
        log.warning("job %s (%s) failed: %s", job_id, kind, exc)
        with session_scope() as s:
            j = s.get(Job, job_id)
            j.error = f"{type(exc).__name__}: {exc}\n{traceback.format_exc()[-2000:]}"
            if j.attempts >= j.max_attempts:
                j.status = "failed"
                _on_final_failure(s, kind, payload, str(exc))
            else:
                j.status = "pending"
                j.run_after = utcnow() + dt.timedelta(seconds=30 * 4 ** (j.attempts - 1))  # 30s, 2m, 8m
    return True


def _on_final_failure(s: Session, kind: str, payload: dict, error: str) -> None:
    if kind == "release":
        # Keep a visible record so the owner sees the failure (and can hit Regenerate).
        from .db import Release
        project = str(payload.get("project_path") or payload.get("project"))
        rel = s.scalars(select(Release).where(Release.gitlab_project == project, Release.tag == payload.get("tag"))).first()
        if rel is None:
            pid = payload.get("project_id") or payload.get("project")
            rel = Release(gitlab_project=project, tag=payload.get("tag") or "?",
                          gitlab_project_id=int(pid) if str(pid).isdigit() else None)
            from .releases import find_entry_for_project
            entry = find_entry_for_project(s, project, rel.gitlab_project_id)
            rel.entry_id = entry.id if entry else None
            s.add(rel)
        if rel.status != "published":
            rel.status, rel.error = "failed", error[:2000]


# ---------------------------------------------------------------- handlers

@handler("release")
def _job_release(s: Session, p: dict[str, Any]) -> dict[str, Any]:
    from .gitlab import GitLab
    from .llm import get_llm
    from .releases import handle_new_tag

    # The AI is chosen per project (see airouting); with none cleared, notes are written without AI.
    rel = handle_new_tag(s, GitLab.from_settings(), get_llm(), p.get("project_id") or p["project"], p["tag"])
    return {"release_id": rel.id, "status": rel.status, "risk": rel.risk}


@handler("reembed")
def _job_reembed(s: Session, p: dict[str, Any]) -> dict[str, Any]:
    """After AI clearances change: re-embed every entry with an AI now cleared for it (or drop its vector)."""
    from .catalog import refresh_embedding
    from .db import Entry
    n = 0
    for e in s.scalars(select(Entry).where(Entry.status != "archived")).all():
        refresh_embedding(e, s)
        n += 1
    return {"entries": n}


@handler("draft_from_project")
def _job_draft(s: Session, p: dict[str, Any]) -> dict[str, Any]:
    from .services import create_draft_from_project
    entry = create_draft_from_project(s, p["project"], actor=p.get("actor") or "contrail", owner=p.get("owner"))
    return {"entry_id": entry.id}


@handler("webhook_delivery")
def _job_webhook(s: Session, p: dict[str, Any]) -> dict[str, Any]:
    from .notify import deliver_webhook
    return deliver_webhook(s, p)


@handler("embed_entry")
def _job_embed(s: Session, p: dict[str, Any]) -> dict[str, Any]:
    from .catalog import refresh_embedding
    e = s.get(Entry, p["entry_id"])
    if e:
        refresh_embedding(e)
    return {"ok": bool(e and e.embedding)}


@handler("digest")
def _job_digest(s: Session, p: dict[str, Any]) -> dict[str, Any]:
    from .digest import send_digests
    return {"sent": send_digests(s, days=p.get("days", 7))}


@handler("scan_dependencies")
def _job_scan(s: Session, p: dict[str, Any]) -> dict[str, Any]:
    from .deps import scan_all
    from .gitlab import GitLab
    return {"results": scan_all(s, GitLab.from_settings())}


@handler("poll_tags")
def _job_poll(s: Session, p: dict[str, Any]) -> dict[str, Any]:
    from .gitlab import GitLab
    from .releases import poll_new_tags
    found = poll_new_tags(s, GitLab.from_settings(), since_days=p.get("days", 2))
    for project, tag in found:
        enqueue(s, "release", {"project": project, "tag": tag}, dedupe_key=f"release:{project}:{tag}")
    return {"queued": len(found)}


@handler("stale_check")
def _job_stale(s: Session, p: dict[str, Any]) -> dict[str, Any]:
    from .services import stale_entries
    from .notify import email_for, send_email
    stale = stale_entries(s, get_settings().stale_after_days)
    by_owner: dict[str, list[Entry]] = {}
    for e in stale:
        by_owner.setdefault(e.owner_username, []).append(e)
    url = get_settings().public_url
    for owner, items in by_owner.items():
        text = "These Contrail entries haven't changed in a while. Are they still current?\n\n" + "\n".join(
            f"- {e.name}: {url}/#/entry/{e.id}" for e in items) + "\n\nUpdate, mark deprecated, or archive them in Contrail."
        send_email([email_for(s, owner)], "[Contrail] Are these still current?", text, event="entry.stale", actor="contrail")
    return {"stale": len(stale)}


# ---------------------------------------------------------------- scheduler

def scheduler_tick(now: dt.datetime | None = None) -> list[str]:
    """Queue periodic jobs once per period. Cheap to call often."""
    s_ = get_settings()
    now = now or dt.datetime.now()
    queued = []
    with session_scope() as s:
        def once(key: str, period_key: str, kind: str, payload: dict | None = None):
            if get_state(s, f"sched:{key}") != period_key:
                enqueue(s, kind, payload or {}, dedupe_key=f"sched:{key}:{period_key}")
                set_state(s, f"sched:{key}", period_key)
                queued.append(kind)

        iso_week = f"{now.isocalendar()[0]}-W{now.isocalendar()[1]}"
        if now.weekday() == s_.digest_weekday and now.hour >= s_.digest_hour:
            once("digest", iso_week, "digest", {"days": 7})
        if now.weekday() == 2 and now.day <= 7 and now.hour >= 6:  # first Wednesday of the month
            once("stale", f"{now.year}-{now.month:02d}", "stale_check")
        if now.hour >= 2 and s_.gitlab_token:
            once("scan", now.date().isoformat(), "scan_dependencies")
            once("poll", now.date().isoformat(), "poll_tags", {"days": 2})
    return queued


class Worker:
    def __init__(self, poll: float | None = None):
        self.poll = poll or get_settings().worker_poll_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_tick = 0.0

    def start(self) -> None:
        self._thread = threading.Thread(target=self.run, name="contrail-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)

    def run(self) -> None:
        log.info("contrail worker started")
        while not self._stop.is_set():
            try:
                if time.time() - self._last_tick > 60:
                    scheduler_tick()
                    self._last_tick = time.time()
                while run_one():
                    if self._stop.is_set():
                        break
            except Exception:  # never let the loop die
                log.exception("worker loop error")
            self._stop.wait(self.poll)

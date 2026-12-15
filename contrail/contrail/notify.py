"""Getting the word out: email (via the toolset's shared hook), Teams, and outbound webhooks."""

from __future__ import annotations

import hashlib
import hmac
import html
import importlib.util
import json
import logging
import os
import uuid
from functools import lru_cache
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Entry, Follow, Release, WebhookSubscription, utcnow
from .settings import get_settings

log = logging.getLogger(__name__)

EVENTS = (
    "entry.published", "entry.updated", "entry.archived", "entry.drafted",
    "release.drafted", "release.published", "usage.added",
)


# ------------------------------------------------------------------ people

def email_for(s: Session | None, username: str) -> str:
    username = (username or "").strip()
    if not username:
        return ""
    if s is not None:
        f = s.get(Follow, username.lower())
        if f and f.email:
            return f.email
    if "@" in username:
        return username
    dom = get_settings().email_domain.lstrip("@")
    return f"{username}@{dom}" if dom else ""


def admin_emails(s: Session | None) -> list[str]:
    return [e for e in (email_for(s, a) for a in get_settings().admins) if e]


# ------------------------------------------------------------------ email

@lru_cache
def _hook():
    path = os.environ.get("CONTRAIL_NOTIFY_HOOK")
    if path:
        spec = importlib.util.spec_from_file_location("toolset_notify_hook", path)
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod.send_notification
    from .notify_hook import send_notification
    return send_notification


def send_email(recipients: list[str], subject: str, body_text: str, body_html: str | None = None, **context) -> bool:
    recipients = sorted({r for r in recipients if r})
    if not recipients:
        return False
    body_html = body_html or f"<pre style='font:14px/1.5 system-ui'>{html.escape(body_text)}</pre>"
    try:
        _hook()(recipients, subject, body_text, body_html, None, app="contrail", **context)
        return True
    except Exception as exc:
        log.warning("email hook failed (%s): %s", subject, exc)
        return False


# ------------------------------------------------------------------ Teams

def post_teams(title: str, text: str, url: str = "", facts: dict[str, str] | None = None, webhook: str | None = None) -> bool:
    """Post an Adaptive Card to a Teams channel (Workflows 'post to channel when a webhook request is received')."""
    webhook = webhook or get_settings().teams_webhook_url
    if not webhook:
        return False
    body: list[dict[str, Any]] = [
        {"type": "TextBlock", "text": title, "weight": "Bolder", "size": "Medium", "wrap": True},
        {"type": "TextBlock", "text": text, "wrap": True},
    ]
    if facts:
        body.append({"type": "FactSet", "facts": [{"title": k, "value": v} for k, v in facts.items()]})
    card = {"type": "AdaptiveCard", "$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "version": "1.4",
            "body": body, "actions": [{"type": "Action.OpenUrl", "title": "Open in Contrail", "url": url}] if url else []}
    try:
        r = httpx.post(webhook, json={"type": "message", "attachments": [
            {"contentType": "application/vnd.microsoft.card.adaptive", "content": card}]},
            timeout=15, verify=get_settings().ca_bundle or True)
        return r.status_code < 300
    except httpx.HTTPError as exc:
        log.warning("Teams post failed: %s", exc)
        return False


# ------------------------------------------------------------------ releases

def _release_link(rel: Release) -> str:
    return f"{get_settings().public_url}/#/release/{rel.id}"


def notify_release_draft(s: Session, rel: Release) -> int:
    """Ask the owner (or admins) to approve AI-drafted release notes."""
    entry = s.get(Entry, rel.entry_id) if rel.entry_id else None
    to = [email_for(s, entry.owner_username)] if entry and entry.owner_username else admin_emails(s)
    name = entry.name if entry else rel.gitlab_project
    summary = rel.summary or {}
    text = (f"Contrail drafted release notes for {name} {rel.tag}.\n\n"
            f"{summary.get('headline', '')}\nRisk: {rel.risk}{'  (BREAKING)' if rel.breaking else ''}"
            f"{'  (UNITS/FRAMES CHANGED)' if rel.units_flag else ''}\n\n"
            f"Review, edit and approve: {_release_link(rel)}\n\n---\n{rel.notes_md}")
    ok = send_email(to, f"[Contrail] Approve release notes: {name} {rel.tag}", text, event="release.draft", actor="contrail")
    return len(to) if ok else 0


def notify_release(s: Session, rel: Release, entry: Entry | None, deps: dict[str, list]) -> int:
    """Breaking releases: tell dependents now. Everything else waits for the digest. Teams gets all of them."""
    name = entry.name if entry else rel.gitlab_project
    summary = rel.summary or {}
    recipients: set[str] = set()
    if entry:
        for f in s.scalars(select(Follow)).all():
            if entry.id in (f.entries or []):
                recipients.add(f.username)
    if rel.breaking or rel.units_flag:
        for d in deps.get("entries", []):
            recipients.add(d.get("owner_username", ""))
        for u in deps.get("users", []):
            recipients.add(u.get("username", ""))
    recipients.discard("")
    # Restricted work is only announced to people who can see it.
    if entry is not None and entry.visibility == "restricted":
        from .security import can_view_entry, principal_for_user
        recipients = {u for u in recipients if can_view_entry(principal_for_user(s, u), entry)}
    recipients = {email_for(s, u) for u in recipients} - {""}
    sent = 0
    if recipients and (rel.breaking or rel.units_flag or entry):
        flag = "⚠️ BREAKING: " if rel.breaking else ""
        flag = "⚠️ UNITS/FRAMES CHANGED: " if rel.units_flag else flag
        text = (f"{name} {rel.tag} was released.\n{summary.get('headline', '')}\n\n"
                f"You're getting this because you use or follow {name}.\n\n{rel.notes_md}\n\nIn Contrail: {_release_link(rel)}")
        if send_email(sorted(recipients), f"[Contrail] {flag}{name} {rel.tag}", text, event="release.breaking" if rel.breaking else "release.published", actor="contrail"):
            sent = len(recipients)
    for hook in teams_channels(s, entry):
        post_teams(f"{name} {rel.tag} released" + (" ⚠️ breaking" if rel.breaking else ""),
                   summary.get("headline", ""), _release_link(rel),
                   {"Risk": rel.risk, "Previous": rel.previous_tag or "-", "Project": rel.gitlab_project}, webhook=hook)
    return sent


def teams_channels(s: Session, entry: Entry | None) -> list[str]:
    """Common work goes to the org-wide channel; restricted work only to its tenants' own channels."""
    from .db import Tenant
    if entry is None or entry.visibility != "restricted":
        return [get_settings().teams_webhook_url] if get_settings().teams_webhook_url else []
    hooks = [t.teams_webhook_url for t in s.scalars(select(Tenant).where(Tenant.id.in_(entry.tenants or ["-"]))).all()]
    return sorted({h for h in hooks if h})


# ------------------------------------------------------------------ outbound webhooks

def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def emit_event(s: Session, event: str, data: dict[str, Any]) -> int:
    """Queue a delivery for every subscription that wants this event. Delivery happens in the worker."""
    from .jobs import enqueue

    entry_id = data.get("entry_id") or (data.get("release") or {}).get("entry_id")
    entry = s.get(Entry, entry_id) if entry_id else None
    restricted = entry is not None and entry.visibility == "restricted"
    data = {**data, "visibility": entry.visibility if entry else "common", "tenants": list(entry.tenants or []) if entry else []}
    n = 0
    for sub in s.scalars(select(WebhookSubscription).where(WebhookSubscription.active.is_(True))).all():
        if sub.events and event not in sub.events:
            continue
        if restricted and not (set(sub.tenants or []) & set(entry.tenants or [])):
            continue  # restricted events only reach subscriptions registered for one of its tenants
        enqueue(s, "webhook_delivery", {"subscription_id": sub.id, "event": event, "data": data,
                                        "delivery_id": uuid.uuid4().hex, "at": utcnow().isoformat() + "Z"})
        n += 1
    return n


def deliver_webhook(s: Session, payload: dict[str, Any]) -> dict[str, Any]:
    sub = s.get(WebhookSubscription, payload["subscription_id"])
    if not sub or not sub.active:
        return {"skipped": True}
    body = json.dumps({"event": payload["event"], "delivery_id": payload["delivery_id"], "sent_at": payload["at"],
                       "data": payload["data"]}, default=str).encode()
    headers = {"Content-Type": "application/json", "X-Contrail-Event": payload["event"],
               "X-Contrail-Delivery": payload["delivery_id"], "X-Contrail-Signature": sign(sub.secret, body),
               "User-Agent": "Contrail-Webhooks/1"}
    try:
        r = httpx.post(sub.url, content=body, headers=headers, timeout=10, verify=get_settings().ca_bundle or True)
        sub.last_status = f"{r.status_code} at {utcnow().isoformat()}Z"
        if r.status_code >= 300:
            raise RuntimeError(f"HTTP {r.status_code}")
        sub.failures = 0
        return {"status": r.status_code}
    except Exception as exc:
        sub.failures += 1
        sub.last_status = f"error: {exc}"[:200]
        if sub.failures >= 20:
            sub.active = False  # stop hammering a dead endpoint; an admin can re-enable it
        raise

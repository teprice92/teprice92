"""Weekly digest: '5 new things in your areas', per person, from the tags they follow."""

from __future__ import annotations

import datetime as dt
import html
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import prompts
from .db import Entry, Follow, Release, utcnow
from .llm import get_llm
from .notify import email_for, send_email
from .settings import get_settings
from .taxonomy import get_taxonomy

MAX_ITEMS = 8


def recent_activity(s: Session, days: int = 7) -> dict[str, list]:
    since = utcnow() - dt.timedelta(days=days)
    entries = s.scalars(select(Entry).where(Entry.status == "published", Entry.published_at >= since)).all()
    releases = s.scalars(select(Release).where(Release.status == "published", Release.published_at >= since)).all()
    return {"entries": list(entries), "releases": list(releases)}


def _matches(follow: Follow, tags: dict[str, Any], entry_id: str | None) -> bool:
    if entry_id and entry_id in (follow.entries or []):
        return True
    wanted = set(follow.tags or [])
    return bool(wanted & set(get_taxonomy().flat(tags)))


def build_for(s: Session, follow: Follow, activity: dict[str, list], principal=None) -> dict[str, Any] | None:
    from .security import can_view_entry, principal_for_user
    p = principal or principal_for_user(s, follow.username)
    url = get_settings().public_url
    items = []
    for e in activity["entries"]:
        if not can_view_entry(p, e):
            continue
        if _matches(follow, e.tags or {}, e.id):
            items.append({"kind": "new", "restricted": e.visibility == "restricted", "title": e.name, "text": e.summary, "who": e.owner_name or e.owner_username,
                          "url": f"{url}/#/entry/{e.id}", "sort": 1})
    for r in activity["releases"]:
        e = r.entry
        if e is None or not can_view_entry(p, e) or not _matches(follow, e.tags or {}, e.id):
            continue
        items.append({"kind": "release", "restricted": e.visibility == "restricted", "title": f"{e.name} {r.tag}", "text": (r.summary or {}).get("headline", ""),
                      "who": e.owner_name or e.owner_username, "url": f"{url}/#/release/{r.id}",
                      "breaking": r.breaking, "sort": 0 if r.breaking else 2})
    if not items:
        return None
    items.sort(key=lambda i: i["sort"])
    return {"items": items[:MAX_ITEMS], "more": max(0, len(items) - MAX_ITEMS)}


def render(digest: dict[str, Any], intro: str) -> tuple[str, str]:
    s = get_settings()
    lines = [intro, ""]
    rows = []
    for i in digest["items"]:
        label = "⚠️ Breaking release" if i.get("breaking") else ("New" if i["kind"] == "new" else "Release")
        lines.append(f"- [{label}] {i['title']}: {i['text']} ({i['who']})\n  {i['url']}")
        rows.append(
            f"<tr><td style='padding:10px 0;border-bottom:1px solid #eee'><div style='font:600 11px system-ui;"
            f"text-transform:uppercase;color:{'#d70015' if i.get('breaking') else '#0071e3'}'>{label}</div>"
            f"<a href='{html.escape(i['url'])}' style='font:600 15px system-ui;color:#1d1d1f;text-decoration:none'>"
            f"{html.escape(i['title'])}</a><div style='font:14px system-ui;color:#5f5f66'>{html.escape(i['text'] or '')}"
            f" · {html.escape(i['who'] or '')}</div></td></tr>")
    if digest["more"]:
        lines.append(f"\n...and {digest['more']} more: {s.public_url}")
    lines.append(f"\nChange what you follow: {s.public_url}/#/me")
    body_html = (f"<div style='max-width:560px;font:14px/1.5 system-ui;color:#1d1d1f'><p>{html.escape(intro)}</p>"
                 f"<table style='width:100%;border-collapse:collapse'>{''.join(rows)}</table>"
                 f"<p style='color:#6e6e76;font-size:12px'><a href='{s.public_url}/#/me'>Change what you follow</a></p></div>")
    return "\n".join(lines), body_html


def send_digests(s: Session, *, days: int = 7, only: str | None = None, dry_run: bool = False) -> list[dict[str, Any]]:
    activity = recent_activity(s, days)
    llm = get_llm()
    out = []
    q = select(Follow).where(Follow.digest.is_(True))
    if only:
        q = q.where(Follow.username == only.lower())
    for f in s.scalars(q).all():
        d = build_for(s, f, activity)
        if not d:
            continue
        intro = f"{len(d['items'])} new things in the areas you follow this week."
        # The friendly intro is written by the default AI, so only when every item is common content.
        if llm and not dry_run and not any(i.get("restricted") for i in d["items"]):
            try:
                intro = llm.complete_json(prompts.DIGEST_INTRO_SYSTEM,
                                          "\n".join(f"- {i['title']}: {i['text']}" for i in d["items"]),
                                          task="digest_intro").get("intro") or intro
            except Exception:
                pass
        text, body_html = render(d, intro)
        to = email_for(s, f.username)
        if not dry_run:
            send_email([to], f"[{get_settings().app_title}] What's new in your areas", text, body_html,
                       event="digest", actor="contrail")
        out.append({"username": f.username, "email": to, "items": len(d["items"]), "text": text if dry_run else None})
    return out

#!/usr/bin/env python3
"""
Scheduled jobs for the calendar: the weekly digest, day-before reminders and
database backups. Run it from cron (or Windows Task Scheduler) once each morning:

    python3 /path/to/ooo-calendar/api/scheduled.py daily

``daily`` does everything that is due today:
  * reminders  -- emails anyone whose time off starts on the next working day
  * backup     -- copies the database to data/backups/ (once a day, keeps 30)
  * digest     -- on the configured weekday, emails "who's out this week"

Each job can also be run on its own:

    scheduled.py digest     [--to a@x.com,b@x.com] [--force]
    scheduled.py reminders
    scheduled.py backup

Options:
    --dry-run       print the emails instead of sending them; record nothing
    --date D        pretend today is D (YYYY-MM-DD), handy for testing
    --to LIST       send the digest to these addresses instead of the configured ones
    --force         send the digest even if it isn't the digest day or was already sent

Run it as the same user Apache runs as (www-data, apache...) so it can write
to the database. Mail goes through the same notify_hook.py as everything else.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ooo_core as core  # noqa: E402

E = html.escape


# --------------------------------------------------------------------------- helpers

def counts(cfg, r) -> bool:
    return core.type_info(cfg, r["type"]).get("counts_as_time_off") is not False


def day_label(d: dt.date) -> str:
    return f"{d:%a}, {d:%b} {d.day}"


def back_on(cfg, r) -> str:
    end = dt.date.fromisoformat(r["end"])
    if r.get("half_end") and r["start"] != r["end"]:
        return f"{end:%A}, {end:%B} {end.day} (afternoon)"
    d = core.next_working_day(cfg, end)
    return f"{d:%A}, {d:%B} {d.day}"


def auto_reply(cfg, r) -> str:
    a, b = dt.date.fromisoformat(r["start"]), dt.date.fromisoformat(r["end"])
    long = lambda d: f"{d:%A}, {d:%B} {d.day}"  # noqa: E731
    if a == b:
        first = f"Thank you for your email. I'm out of the office on {long(a)}" + \
                (" (half day)" if r.get("half_start") else "") + " with limited access to email."
    else:
        first = f"Thank you for your email. I'm out of the office from {long(a)} through {long(b)} " \
                "with limited access to email."
    lines = ["Hello,", "", first, f"I'll be back on {back_on(cfg, r)} and will reply as soon as I can."]
    if r.get("coverage"):
        lines += ["", f"If it's urgent, please contact {r['coverage']}."]
    lines += ["", "Thanks,", r["name"]]
    return "\n".join(lines)


def shell(cfg, kicker: str, title: str, inner: str, color: str = "#0071e3") -> str:
    """Wrap email content in the same simple card layout as the request emails."""
    link = (f'<p style="margin:22px 0 0"><a href="{E(cfg["app_url"])}" style="color:{color};font-weight:600;'
            f'text-decoration:none">Open the team calendar &rarr;</a></p>') if cfg.get("app_url") else ""
    return f"""<!doctype html><html><body style="margin:0;padding:24px;background:#f5f5f7;font-family:Segoe UI,Helvetica,Arial,sans-serif">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center">
<table role="presentation" width="600" cellspacing="0" cellpadding="0" style="max-width:600px;background:#ffffff;border-radius:14px;border:1px solid #e5e5ea">
<tr><td style="padding:26px 30px">
<div style="font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:{color};font-weight:700">{E(kicker)}</div>
<h1 style="margin:6px 0 18px;font-size:24px;line-height:1.2;color:#1d1d1f">{E(title)}</h1>
{inner}{link}
</td></tr></table>
<p style="color:#86868b;font-size:12px;margin:14px 0 0">Sent by {E(cfg.get('app_title') or 'Elsewhere')}</p>
</td></tr></table></body></html>"""


def h2(text: str) -> str:
    return (f'<h2 style="margin:22px 0 8px;font-size:13px;letter-spacing:.06em;text-transform:uppercase;'
            f'color:#86868b">{E(text)}</h2>')


def deliver(cfg, recipients, subject, text, body_html, event, dry_run, **ctx) -> dict:
    if dry_run:
        print("=" * 72)
        print(f"[dry run] event={event}\nTo: {', '.join(recipients) or '(nobody)'}\nSubject: {subject}\n\n{text}\n")
        return {"sent": False, "reason": "dry run"}
    return core.send_via_hook(cfg, recipients, subject, text, body_html, None, event, **ctx)


def load(con, sql, args=()):
    return [core.row_to_dict(r) for r in con.execute(sql, args)]


# --------------------------------------------------------------------------- digest

def build_digest(cfg, con, today: dt.date):
    week_end = today + dt.timedelta(days=6 - today.weekday())          # through Sunday
    next_start, next_end = week_end + dt.timedelta(days=1), week_end + dt.timedelta(days=7)
    horizon = next_end if (cfg.get("digest") or {}).get("include_next_week", True) else week_end
    reqs = load(con, "SELECT * FROM requests WHERE deleted=0 AND start<=? AND end>=? ORDER BY start, name",
                (horizon.isoformat(), today.isoformat()))
    shade = core.shaded_days(cfg, today, horizon + dt.timedelta(days=45))
    weekend = core.weekend_set(cfg)
    this_week = [r for r in reqs if r["start"] <= week_end.isoformat()]
    later = [r for r in reqs if r["start"] > week_end.isoformat()]
    away = [r for r in this_week if counts(cfg, r)]
    other = [r for r in this_week if not counts(cfg, r)]
    people = {r["email"].lower() for r in away}
    prefix = (cfg.get("notifications") or {}).get("subject_prefix") or ""
    team = cfg.get("org_name") or "the team"
    subject = (f"{prefix} This week: {len(people)} {'person' if len(people) == 1 else 'people'} out"
               f" ({day_label(today)} – {week_end:%b} {week_end.day})").strip()
    if not people:
        subject = f"{prefix} This week: everyone's in ({day_label(today)} – {week_end:%b} {week_end.day})".strip()

    text = [f"Who's out for {team}, week of {today:%B} {today.day}.", ""]
    body = []

    # --- day by day
    text.append("DAY BY DAY")
    rows = []
    d = today
    while d <= week_end:
        iso = d.isoformat()
        tags = [t["name"] for t in shade.get(iso, [])]
        if d.weekday() in weekend and not any(r["start"] <= iso <= r["end"] for r in away):
            d += dt.timedelta(days=1)
            continue
        out = [r for r in away if r["start"] <= iso <= r["end"]]
        names = ", ".join(r["name"] + (" (½)" if (r["half_start"] and iso == r["start"]) or
                                       (r["half_end"] and iso == r["end"] and r["start"] != r["end"]) else "")
                          for r in out)
        note = " · ".join(tags)
        text.append(f"  {day_label(d):<13} {names or 'Everyone in'}" + (f"  [{note}]" if note else ""))
        rows.append(f'<tr><td style="padding:7px 14px 7px 0;color:#86868b;font-size:13px;white-space:nowrap;vertical-align:top">{E(day_label(d))}</td>'
                    f'<td style="padding:7px 0;font-size:14px;color:#1d1d1f">{E(names) if names else "<span style=color:#86868b>Everyone in</span>"}'
                    + (f' <span style="display:inline-block;margin-left:6px;padding:1px 8px;border-radius:99px;background:#fff4e5;color:#9a5b00;font-size:12px">{E(note)}</span>' if note else "")
                    + "</td></tr>")
        d += dt.timedelta(days=1)
    body.append(h2("Day by day") + f'<table role="presentation" cellspacing="0" cellpadding="0" style="border-collapse:collapse">{"".join(rows)}</table>')

    # --- details
    def person_rows(items, show_back=True):
        out_t, out_h = [], []
        for r in items:
            t = core.type_info(cfg, r["type"])
            line = f"  - {r['name']}: {t['label']}{' (tentative)' if r['tentative'] else ''}, {core.short_range(r)}"
            extra = []
            if show_back and counts(cfg, r):
                extra.append(f"back {back_on(cfg, r)}")
            if r.get("coverage"):
                extra.append(f"backup: {r['coverage']}")
            out_t.append(line + (f" ({'; '.join(extra)})" if extra else ""))
            out_h.append(
                f'<tr><td style="padding:8px 0;border-top:1px solid #f0f0f2;vertical-align:top">'
                f'<span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:{t.get("color") or "#64748b"};margin-right:8px"></span>'
                f'<b style="color:#1d1d1f;font-size:14px">{E(r["name"])}</b> '
                f'<span style="color:#6e6e73;font-size:13px">{E(t["label"])}{" · tentative" if r["tentative"] else ""} · {E(core.short_range(r))}</span>'
                + (f'<div style="color:#6e6e73;font-size:13px;margin:2px 0 0 16px">{E(" · ".join(extra))}</div>' if extra else "")
                + "</td></tr>")
        return out_t, f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0">{"".join(out_h)}</table>'

    if away:
        t_lines, h_tbl = person_rows(away)
        text += ["", "OUT THIS WEEK"] + t_lines
        body.append(h2("Out this week") + h_tbl)
    if other:
        t_lines, h_tbl = person_rows(other, show_back=False)
        text += ["", "ALSO THIS WEEK"] + t_lines
        body.append(h2("Also this week") + h_tbl)
    if later:
        t_lines, h_tbl = person_rows(later)
        text += ["", f"NEXT WEEK ({day_label(next_start)} – {next_end:%b} {next_end.day})"] + t_lines
        body.append(h2("Coming up next week") + h_tbl)

    # --- blackouts and holidays
    notes = []
    for bo in core.blackouts_between(cfg, today, horizon):
        how = "no time off can be booked" if bo["mode"] == "block" else "please avoid booking time off"
        notes.append(f"{bo['name']}: {core.short_range(bo)}, {how}")
    hol = []
    for iso, tags in sorted(shade.items()):
        for t in tags:
            if t["kind"] != "offday" and iso >= today.isoformat():
                hol.append(f"{t['name']}: {day_label(dt.date.fromisoformat(iso))}")
    hol = list(dict.fromkeys(hol))[:3]
    if notes or hol:
        text += ["", "GOOD TO KNOW"] + [f"  - {n}" for n in notes + [f'Holiday, {h}' for h in hol]]
        items = "".join(f'<li style="margin:4px 0;color:#1d1d1f;font-size:14px">{E(n)}</li>' for n in notes) + \
            "".join(f'<li style="margin:4px 0;color:#1d1d1f;font-size:14px">Holiday, {E(h)}</li>' for h in hol)
        body.append(h2("Good to know") + f'<ul style="margin:0;padding-left:18px">{items}</ul>')

    if cfg.get("app_url"):
        text += ["", f"Team calendar: {cfg['app_url']}"]
    title = (f"{len(people)} {'person is' if len(people) == 1 else 'people are'} out this week"
             if people else "Everyone's in this week")
    return subject, "\n".join(text), shell(cfg, f"{team} · week of {today:%b} {today.day}", title, "".join(body))


def job_digest(cfg, con, today, dry_run=False, force=False, to=None) -> str:
    dg = cfg.get("digest") or {}
    if not force:
        if not dg.get("enabled"):
            return "digest: turned off (digest.enabled is false)"
        if core.WEEKDAYS.get(str(dg.get("weekday") or "mon").lower()[:3], 0) != today.weekday():
            return "digest: not today"
        if core.get_state(con, "job.digest") == today.isoformat():
            return "digest: already sent today"
    recipients = core.unique(to or dg.get("recipients") or (cfg.get("notifications") or {}).get("always_notify") or [])
    if not recipients:
        return "digest: no recipients (set digest.recipients in config or on the admin page)"
    subject, text, body = build_digest(cfg, con, today)
    res = deliver(cfg, recipients, subject, text, body, "digest", dry_run, actor="", date=today.isoformat())
    if not dry_run and res.get("sent"):
        core.set_state(con, "job.digest", today.isoformat(), "scheduled")
        con.commit()
    return f"digest: {'sent to ' + str(len(recipients)) if res.get('sent') else res.get('error') or res.get('reason')}"


# --------------------------------------------------------------------------- reminders

def build_reminder(cfg, r):
    t = core.type_info(cfg, r["type"])
    a = dt.date.fromisoformat(r["start"])
    prefix = (cfg.get("notifications") or {}).get("subject_prefix") or ""
    first = r["name"].split()[0] if r["name"].strip() else "there"
    subject = f"{prefix} Reminder: you're off from {day_label(a)}".strip()
    reply = auto_reply(cfg, r)
    text = [f"Hi {first},", "", f"Your {t['label'].lower()} starts {a:%A}, {a:%B} {a.day}. "
            f"You're back on {back_on(cfg, r)}.", "", "Before you go:", "",
            "1. Turn on your automatic reply. Here's one you can paste in:", "",
            *["   " + ln for ln in reply.splitlines()], ""]
    if r.get("handoff"):
        text += ["2. Your hand-off notes (sent to the people you notified):", "",
                 *["   " + ln for ln in r["handoff"].splitlines()], ""]
    else:
        text += ["2. You haven't added hand-off notes. Open your request on the calendar to add what's in flight "
                 "and who to ask for what.", ""]
    text.append(f"3. Backup contact: {r['coverage']}" if r.get("coverage") else
                "3. You haven't named a backup contact. Worth adding one so people know who to ask.")
    intl = core.international_info(cfg) if r.get("international") else None
    if intl:
        text += ["", f"4. {intl['label']}: make sure your extra approval is done."]
        if intl["help"]:
            text.append("   " + intl["help"])
        if intl["link_url"]:
            text.append(f"   {intl['link_text']}: {intl['link_url']}")
    if cfg.get("app_url"):
        text += ["", f"Team calendar: {cfg['app_url']}"]
    text += ["", "Enjoy your time off!"]

    step = lambda n, title, inner: (  # noqa: E731
        f'<tr><td style="vertical-align:top;padding:12px 12px 0 0"><span style="display:inline-block;width:24px;height:24px;'
        f'line-height:24px;text-align:center;border-radius:50%;background:#f2f2f5;font-weight:700;font-size:13px;color:#1d1d1f">{n}</span></td>'
        f'<td style="padding:12px 0 0"><b style="font-size:15px;color:#1d1d1f">{E(title)}</b>{inner}</td></tr>')
    pre = 'margin:8px 0 0;padding:12px 14px;background:#f5f5f7;border-radius:10px;font-size:13px;color:#1d1d1f;white-space:pre-wrap;font-family:Menlo,Consolas,monospace'
    muted = 'margin:4px 0 0;font-size:14px;color:#6e6e73'
    steps = step(1, "Turn on your automatic reply", f'<div style="{muted}">Here’s one you can paste in:</div><div style="{pre}">{E(reply)}</div>')
    steps += step(2, "Hand-off notes", f'<div style="{pre};font-family:inherit">{E(r["handoff"])}</div>' if r.get("handoff")
                  else f'<div style="{muted}">You haven’t added any yet. Open your request on the calendar to add what’s in flight and who to ask for what.</div>')
    steps += step(3, "Backup contact", f'<div style="{muted}">{E(r["coverage"])}</div>' if r.get("coverage")
                  else f'<div style="{muted}">None named yet. Worth adding one so people know who to ask.</div>')
    if intl:
        steps += step(4, f'{intl["label"]}: approval done?',
                      (f'<div style="{muted}">{E(intl["help"])}</div>' if intl["help"] else "")
                      + (f'<div style="margin-top:6px"><a href="{E(intl["link_url"])}" style="color:#0071e3;font-weight:600;'
                         f'text-decoration:none">{E(intl["link_text"])} &rarr;</a></div>' if intl["link_url"] else ""))
    inner = (f'<p style="margin:0;font-size:15px;color:#1d1d1f">Your {E(t["label"].lower())} starts <b>{a:%A}, {a:%B} {a.day}</b>. '
             f'You’re back on {E(back_on(cfg, r))}.</p>'
             f'<table role="presentation" cellspacing="0" cellpadding="0" style="margin-top:8px">{steps}</table>'
             f'<p style="margin:22px 0 0;font-size:15px;color:#1d1d1f">Enjoy your time off!</p>')
    return subject, "\n".join(text), shell(cfg, "Before you go", f"See you soon, {first}", inner, t.get("color") or "#0071e3")


def job_reminders(cfg, con, today, dry_run=False) -> str:
    if not (cfg.get("reminders") or {}).get("enabled", True):
        return "reminders: turned off"
    nxt = core.next_working_day(cfg, today)
    due = [r for r in load(con, "SELECT * FROM requests WHERE deleted=0 AND reminder_sent='' AND start>? AND start<=? "
                                "ORDER BY start", (today.isoformat(), nxt.isoformat())) if counts(cfg, r)]
    sent = 0
    for r in due:
        subject, text, body = build_reminder(cfg, r)
        res = deliver(cfg, [r["email"].lower()], subject, text, body, "reminder", dry_run, request=r, actor="")
        if res.get("sent"):
            sent += 1
            con.execute("UPDATE requests SET reminder_sent=? WHERE id=?", (today.isoformat(), r["id"]))
    if not dry_run:
        con.commit()
    return f"reminders: {sent} sent, {len(due)} due (time off starting by {nxt})"


# --------------------------------------------------------------------------- backup

def job_backup(cfg, con, today, dry_run=False, daily=False) -> str:
    if daily and not (cfg.get("backups") or {}).get("enabled", True):
        return "backup: turned off"
    if daily and core.get_state(con, "job.backup") == today.isoformat():
        return "backup: already done today"
    if dry_run:
        return f"backup: would write to {core.backup_dir(cfg)}"
    info = core.make_backup(cfg, con)
    core.set_state(con, "job.backup", today.isoformat(), "scheduled")
    con.commit()
    return f"backup: wrote {info['name']} ({info['size']:,} bytes)"


# --------------------------------------------------------------------------- main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Scheduled jobs for the OOO calendar")
    ap.add_argument("job", choices=["daily", "digest", "reminders", "backup"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--date")
    ap.add_argument("--to")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)
    today = dt.date.fromisoformat(args.date) if args.date else dt.date.today()
    to = [x for x in (args.to or "").replace(";", ",").split(",") if x.strip()] or None

    cfg0 = core.load_config()
    con = core.connect(cfg0)
    try:
        cfg = core.apply_overrides(cfg0, con)
        results = []
        if args.job in ("daily", "reminders"):
            results.append(job_reminders(cfg, con, today, args.dry_run))
        if args.job in ("daily", "backup"):
            results.append(job_backup(cfg, con, today, args.dry_run, daily=args.job == "daily"))
        if args.job in ("daily", "digest"):
            results.append(job_digest(cfg, con, today, args.dry_run, force=args.force or args.job == "digest", to=to))
    finally:
        con.close()
    for line in results:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())

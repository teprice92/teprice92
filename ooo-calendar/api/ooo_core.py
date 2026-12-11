"""
OOO Calendar -- backend core.

Pure Python standard library (3.8+). No pip installs, no network access.
Storage is a single SQLite file in the data directory.

The web glue lives in ``ooo.cgi`` (Apache CGI) and ``wsgi.py`` (mod_wsgi /
dev server); both call :func:`handle`.
"""

from __future__ import annotations

import csv
import datetime as dt
import html
import io
import json
import os
import re
import sqlite3
import sys
import traceback
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
APP_ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

EMAIL_RE = re.compile(r"^[^@\s<>\"',;()]+@[^@\s<>\"',;()]+\.[^@\s<>\"',;()]+$")
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_SPAN_DAYS = 366
MAX_NOTIFY = 50
WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}

DEFAULT_CONFIG = {
    "app_title": "Out of Office",
    "org_name": "",
    "app_url": "",
    "email_domain": "",
    "default_theme": "space",
    "week_start": 0,
    "weekend_days": ["sat", "sun"],
    "staffing_alert": 0,
    "data_dir": "data",
    "permissions": {"anyone_can_edit": False, "admins": [], "trust_remote_user": True,
                    "remote_user_domain": ""},
    "notifications": {"enabled": True, "always_notify": [], "cc_requester": True,
                      "subject_prefix": "[OOO]"},
    "types": [{"id": "vacation", "label": "Vacation", "emoji": "🌴", "color": "#3b82f6"}],
    "off_fridays": {"enabled": False},
    "holidays": [],
    "closures": [],
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    email       TEXT NOT NULL,
    type        TEXT NOT NULL,
    start       TEXT NOT NULL,
    end         TEXT NOT NULL,
    half_start  INTEGER NOT NULL DEFAULT 0,
    half_end    INTEGER NOT NULL DEFAULT 0,
    tentative   INTEGER NOT NULL DEFAULT 0,
    note        TEXT NOT NULL DEFAULT '',
    coverage    TEXT NOT NULL DEFAULT '',
    notify      TEXT NOT NULL DEFAULT '[]',
    created_by  TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    deleted     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_requests_start ON requests(start);
CREATE INDEX IF NOT EXISTS ix_requests_end   ON requests(end);
CREATE INDEX IF NOT EXISTS ix_requests_email ON requests(email);
CREATE TABLE IF NOT EXISTS prefs (
    email        TEXT PRIMARY KEY,
    name         TEXT NOT NULL DEFAULT '',
    last_notify  TEXT NOT NULL DEFAULT '[]',
    updated_at   TEXT NOT NULL
);
"""


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# --------------------------------------------------------------------------- config

_cfg_cache: dict = {}


def config_path() -> str:
    return os.environ.get("OOO_CONFIG") or os.path.join(APP_ROOT, "config", "config.json")


def load_config() -> dict:
    path = config_path()
    mtime = os.path.getmtime(path)
    if _cfg_cache.get("path") == path and _cfg_cache.get("mtime") == mtime:
        return _cfg_cache["cfg"]
    with open(path, encoding="utf-8") as fh:
        user = json.load(fh)
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    for key, value in user.items():
        if isinstance(value, dict) and isinstance(cfg.get(key), dict):
            cfg[key].update(value)
        else:
            cfg[key] = value
    _cfg_cache.update(path=path, mtime=mtime, cfg=cfg)
    return cfg


def data_dir(cfg: dict) -> str:
    d = os.environ.get("OOO_DATA_DIR") or cfg.get("data_dir") or "data"
    if not os.path.isabs(d):
        d = os.path.join(APP_ROOT, d)
    os.makedirs(d, exist_ok=True)
    return d


def connect(cfg: dict) -> sqlite3.Connection:
    con = sqlite3.connect(os.path.join(data_dir(cfg), "ooo.sqlite3"), timeout=15)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA journal_mode=WAL")
    except sqlite3.DatabaseError:
        pass
    con.executescript(SCHEMA)
    return con


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


# --------------------------------------------------------------------------- dates

def parse_date(value, field="date") -> dt.date:
    if not isinstance(value, str) or not ISO_RE.match(value):
        raise ApiError(400, f"{field} must be a date like 2026-12-31")
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        raise ApiError(400, f"{field} is not a real date")


def daterange(a: dt.date, b: dt.date):
    d = a
    while d <= b:
        yield d
        d += dt.timedelta(days=1)


def nth_weekday(year: int, month: int, weekday: int, n: int):
    if n > 0:
        d = dt.date(year, month, 1)
        d += dt.timedelta(days=(weekday - d.weekday()) % 7)
        d += dt.timedelta(weeks=n - 1)
    else:
        nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
        d = nxt - dt.timedelta(days=1)
        d -= dt.timedelta(days=(d.weekday() - weekday) % 7)
        d += dt.timedelta(weeks=n + 1)
    return d if d.month == month else None


def easter(year: int) -> dt.date:
    """Gregorian Easter Sunday (anonymous algorithm)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return dt.date(year, month, day)


def holidays_for_year(cfg: dict, year: int):
    """Yield (date, name) for every holiday rule in the given year."""
    for rule in cfg.get("holidays") or []:
        try:
            name = str(rule.get("name") or "Holiday")
            if rule.get("from_year") and year < int(rule["from_year"]):
                continue
            if rule.get("until_year") and year > int(rule["until_year"]):
                continue
            kind = rule.get("rule") or ("date" if rule.get("date") else "fixed")
            d = None
            if kind == "date":
                d = dt.date.fromisoformat(rule["date"])
                if d.year != year:
                    continue
            elif kind == "fixed":
                d = dt.date(year, int(rule["month"]), int(rule["day"]))
                if rule.get("observed"):
                    if d.weekday() == 5:
                        d -= dt.timedelta(days=1)
                        name += " (observed)"
                    elif d.weekday() == 6:
                        d += dt.timedelta(days=1)
                        name += " (observed)"
            elif kind == "nth_weekday":
                d = nth_weekday(year, int(rule["month"]),
                                WEEKDAYS[str(rule["weekday"]).lower()[:3]], int(rule["n"]))
            elif kind == "easter":
                d = easter(year)
            if d is None:
                continue
            d += dt.timedelta(days=int(rule.get("offset_days") or 0))
            yield d, name
        except (KeyError, ValueError, TypeError):
            continue  # a bad rule should never take the calendar down


def shaded_days(cfg: dict, start: dt.date, end: dt.date) -> dict:
    """Map ISO date -> list of {kind, name} for holidays, closures and off Fridays."""
    days: dict = {}

    def add(d, kind, name):
        if start <= d <= end:
            days.setdefault(d.isoformat(), []).append({"kind": kind, "name": name})

    holiday_dates = set()
    for year in range(start.year - 1, end.year + 2):
        for d, name in holidays_for_year(cfg, year):
            if start <= d <= end:
                holiday_dates.add(d)
                add(d, "holiday", name)

    for c in cfg.get("closures") or []:
        try:
            a = dt.date.fromisoformat(c["start"])
            b = dt.date.fromisoformat(c.get("end") or c["start"])
        except (KeyError, ValueError, TypeError):
            continue
        for d in daterange(max(a, start), min(b, end)):
            holiday_dates.add(d)
            add(d, "closure", str(c.get("name") or "Office closed"))

    for d in off_fridays(cfg, start, end, holiday_dates):
        add(d, "offday", str((cfg.get("off_fridays") or {}).get("label") or "Off Friday"))
    return days


def off_fridays(cfg: dict, start: dt.date, end: dt.date, holiday_dates=()):
    o = cfg.get("off_fridays") or {}
    if not o.get("enabled"):
        return []
    mode = o.get("mode", "biweekly")
    result = set()
    anchor = None
    if mode == "biweekly":
        try:
            anchor = dt.date.fromisoformat(o.get("anchor") or "")
        except ValueError:
            anchor = None
    nth = set(int(n) for n in (o.get("nth") or []))
    d = start + dt.timedelta(days=(4 - start.weekday()) % 7)
    while d <= end:
        if mode == "all":
            result.add(d)
        elif mode == "biweekly" and anchor:
            if ((d - anchor).days // 7) % 2 == 0:
                result.add(d)
        elif mode == "nth_of_month":
            n = (d.day - 1) // 7 + 1
            is_last = (d + dt.timedelta(days=7)).month != d.month
            if n in nth or (-1 in nth and is_last):
                result.add(d)
        d += dt.timedelta(days=7)
    for s in o.get("dates") or []:
        try:
            x = dt.date.fromisoformat(s)
            if start <= x <= end:
                result.add(x)
        except ValueError:
            pass
    for s in o.get("exclude") or []:
        try:
            result.discard(dt.date.fromisoformat(s))
        except ValueError:
            pass
    if o.get("skip_if_holiday", True):
        result -= set(holiday_dates)
    return sorted(result)


def weekend_set(cfg: dict) -> set:
    return {WEEKDAYS[str(x).lower()[:3]] for x in cfg.get("weekend_days") or [] if str(x).lower()[:3] in WEEKDAYS}


def working_days(cfg: dict, req: dict) -> float:
    a, b = dt.date.fromisoformat(req["start"]), dt.date.fromisoformat(req["end"])
    shade = shaded_days(cfg, a, b)
    weekend = weekend_set(cfg)

    def is_work(d):
        return d.weekday() not in weekend and d.isoformat() not in shade

    total = sum(1.0 for d in daterange(a, b) if is_work(d))
    if a == b:
        if req.get("half_start") and is_work(a):
            total -= 0.5
    else:
        if req.get("half_start") and is_work(a):
            total -= 0.5
        if req.get("half_end") and is_work(b):
            total -= 0.5
    return total


def fmt_day(d: dt.date) -> str:
    return f"{d:%a}, {d:%b} {d.day}, {d.year}"


def fmt_range(req: dict) -> str:
    a, b = dt.date.fromisoformat(req["start"]), dt.date.fromisoformat(req["end"])
    if a == b:
        return fmt_day(a) + (" (half day)" if req.get("half_start") else "")
    left = fmt_day(a) + (" from noon" if req.get("half_start") else "")
    right = fmt_day(b) + (" until noon" if req.get("half_end") else "")
    return f"{left} – {right}"


# --------------------------------------------------------------------------- requests

def row_to_dict(row) -> dict:
    return {
        "id": row["id"], "name": row["name"], "email": row["email"], "type": row["type"],
        "start": row["start"], "end": row["end"],
        "half_start": bool(row["half_start"]), "half_end": bool(row["half_end"]),
        "tentative": bool(row["tentative"]), "note": row["note"], "coverage": row["coverage"],
        "notify": json.loads(row["notify"] or "[]"), "created_by": row["created_by"],
        "created_at": row["created_at"], "updated_at": row["updated_at"],
    }


def clean_emails(values, cfg) -> list:
    if isinstance(values, str):
        values = re.split(r"[,;\s]+", values)
    out, seen = [], set()
    domain = (cfg.get("email_domain") or "").strip().lstrip("@")
    for v in values or []:
        v = str(v).strip().strip("<>").lower()
        if not v:
            continue
        if "@" not in v and domain:
            v = f"{v}@{domain}"
        if not EMAIL_RE.match(v):
            raise ApiError(400, f"'{v}' doesn't look like an email address")
        if v not in seen:
            seen.add(v)
            out.append(v)
    if len(out) > MAX_NOTIFY:
        raise ApiError(400, f"At most {MAX_NOTIFY} people can be notified")
    return out


def clean_request(payload: dict, cfg: dict) -> dict:
    if not isinstance(payload, dict):
        raise ApiError(400, "Expected a JSON object")
    name = str(payload.get("name") or "").strip()[:120]
    if not name:
        raise ApiError(400, "Please enter a name")
    email = clean_emails([payload.get("email") or ""], cfg)
    if not email:
        raise ApiError(400, "Please enter an email address")
    types = {t["id"] for t in cfg.get("types") or []}
    rtype = str(payload.get("type") or "")
    if rtype not in types:
        raise ApiError(400, "Please pick a type of time off")
    start = parse_date(payload.get("start"), "Start date")
    end = parse_date(payload.get("end") or payload.get("start"), "End date")
    if end < start:
        raise ApiError(400, "End date is before the start date")
    if (end - start).days >= MAX_SPAN_DAYS:
        raise ApiError(400, "A single request can cover at most one year")
    single = start == end
    return {
        "name": name, "email": email[0], "type": rtype,
        "start": start.isoformat(), "end": end.isoformat(),
        "half_start": bool(payload.get("half_start")),
        "half_end": bool(payload.get("half_end")) and not single,
        "tentative": bool(payload.get("tentative")),
        "note": str(payload.get("note") or "").strip()[:2000],
        "coverage": str(payload.get("coverage") or "").strip()[:200],
        "notify": clean_emails(payload.get("notify") or [], cfg),
    }


def get_request(con, rid: str) -> dict:
    row = con.execute("SELECT * FROM requests WHERE id=? AND deleted=0", (str(rid),)).fetchone()
    if not row:
        raise ApiError(404, "That request no longer exists")
    return row_to_dict(row)


def is_admin(cfg, identity: str) -> bool:
    admins = {a.lower() for a in (cfg.get("permissions") or {}).get("admins") or []}
    return bool(identity) and identity.lower() in admins


def can_edit(cfg, identity: str, req: dict) -> bool:
    perms = cfg.get("permissions") or {}
    if perms.get("anyone_can_edit"):
        return True
    if not identity:
        return False
    ident = identity.lower()
    return ident in (req["email"].lower(), (req.get("created_by") or "").lower()) or is_admin(cfg, ident)


def remember_notify(con, email: str, name: str, notify: list):
    con.execute(
        "INSERT INTO prefs(email, name, last_notify, updated_at) VALUES(?,?,?,?) "
        "ON CONFLICT(email) DO UPDATE SET name=excluded.name, last_notify=excluded.last_notify, "
        "updated_at=excluded.updated_at",
        (email.lower(), name, json.dumps(notify), now_iso()))


# --------------------------------------------------------------------------- email + ics

def type_info(cfg, type_id):
    for t in cfg.get("types") or []:
        if t["id"] == type_id:
            return t
    return {"id": type_id, "label": type_id.title(), "emoji": "📌", "color": "#64748b"}


def build_email(cfg: dict, event: str, req: dict, previous=None):
    t = type_info(cfg, req["type"])
    prefix = (cfg.get("notifications") or {}).get("subject_prefix") or ""
    rng = fmt_range(req)
    days = working_days(cfg, req)
    days_txt = f"{days:g} working day{'s' if days != 1 else ''}"
    verb = {"created": "will be out", "updated": "updated their time off", "cancelled": "cancelled their time off"}[event]
    tentative = " (tentative)" if req.get("tentative") else ""
    subject = f"{prefix} {req['name']}: {t['label']}{tentative}, {rng}".strip()
    if event == "cancelled":
        subject = f"{prefix} Cancelled: {req['name']}, {t['label']}, {rng}".strip()

    lines = [f"{req['name']} {verb}.", "", f"  What:  {t['label']}{tentative}", f"  When:  {rng}",
             f"  Total: {days_txt}"]
    if req.get("coverage"):
        lines.append(f"  Backup contact: {req['coverage']}")
    if req.get("note"):
        lines += ["", req["note"]]
    if previous and event == "updated":
        lines += ["", f"Previously: {type_info(cfg, previous['type'])['label']}, {fmt_range(previous)}"]
    if cfg.get("app_url"):
        lines += ["", f"Team calendar: {cfg['app_url']}"]
    text = "\n".join(lines)

    e = html.escape
    color = t.get("color") or "#3b82f6"
    banner = {"created": "Time off scheduled", "updated": "Time off updated",
              "cancelled": "Time off cancelled"}[event]
    rows = [("What", f"{e(t.get('emoji', ''))} {e(t['label'])}{e(tentative)}"),
            ("When", e(rng)), ("Total", e(days_txt))]
    if req.get("coverage"):
        rows.append(("Backup", e(req["coverage"])))
    if previous and event == "updated":
        rows.append(("Was", e(f"{type_info(cfg, previous['type'])['label']}, {fmt_range(previous)}")))
    row_html = "".join(
        f'<tr><td style="padding:6px 16px 6px 0;color:#64748b;font-size:13px;white-space:nowrap;vertical-align:top">{k}</td>'
        f'<td style="padding:6px 0;color:#0f172a;font-size:15px">{v}</td></tr>' for k, v in rows)
    note_html = (f'<p style="margin:16px 0 0;padding:12px 14px;background:#f1f5f9;border-radius:8px;'
                 f'color:#334155;font-size:14px;white-space:pre-wrap">{e(req["note"])}</p>') if req.get("note") else ""
    link_html = (f'<p style="margin:20px 0 0"><a href="{e(cfg["app_url"])}" style="color:{color};'
                 f'font-weight:600;text-decoration:none">Open the team calendar &rarr;</a></p>') if cfg.get("app_url") else ""
    strike = "text-decoration:line-through;" if event == "cancelled" else ""
    body_html = f"""<!doctype html><html><body style="margin:0;padding:24px;background:#f8fafc;font-family:Segoe UI,Helvetica,Arial,sans-serif">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center">
<table role="presentation" width="560" cellspacing="0" cellpadding="0" style="max-width:560px;background:#ffffff;border-radius:14px;overflow:hidden;border:1px solid #e2e8f0">
<tr><td style="background:{color};padding:4px 0"></td></tr>
<tr><td style="padding:24px 28px">
<div style="font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:{color};font-weight:700">{banner}</div>
<h1 style="margin:6px 0 16px;font-size:22px;color:#0f172a;{strike}">{e(req['name'])} {e(verb)}</h1>
<table role="presentation" cellspacing="0" cellpadding="0">{row_html}</table>
{note_html}{link_html}
</td></tr></table>
<p style="color:#94a3b8;font-size:12px;margin:14px 0 0">Sent by {e(cfg.get('app_title') or 'OOO Calendar')} on behalf of {e(req['email'])}</p>
</td></tr></table></body></html>"""
    return subject, text, body_html


def ics_escape(s: str) -> str:
    return (str(s).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n"))


def ics_fold(line: str) -> str:
    out, cur, size = [], "", 0
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > 74:
            out.append(cur)
            cur, size = " ", 1
        cur += ch
        size += n
    out.append(cur)
    return "\r\n".join(out)


def build_ics(cfg: dict, reqs: list, method: str = "PUBLISH", cancelled: bool = False) -> str:
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    title = cfg.get("app_title") or "Out of Office"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//OOO Calendar//EN", "CALSCALE:GREGORIAN",
             f"METHOD:{method}", f"X-WR-CALNAME:{ics_escape(title)}"]
    for r in reqs:
        t = type_info(cfg, r["type"])
        end = dt.date.fromisoformat(r["end"]) + dt.timedelta(days=1)
        summary = f"{r['name']} – {t['label']}" + (" (tentative)" if r.get("tentative") else "")
        desc = fmt_range(r)
        if r.get("coverage"):
            desc += f"\nBackup: {r['coverage']}"
        if r.get("note"):
            desc += f"\n\n{r['note']}"
        status = "CANCELLED" if cancelled else ("TENTATIVE" if r.get("tentative") else "CONFIRMED")
        lines += ["BEGIN:VEVENT", f"UID:{r['id']}@ooo-calendar", f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{r['start'].replace('-', '')}",
                  f"DTEND;VALUE=DATE:{end.strftime('%Y%m%d')}",
                  f"SUMMARY:{ics_escape(summary)}", f"DESCRIPTION:{ics_escape(desc)}",
                  f"CATEGORIES:{ics_escape(t['label'])}", f"STATUS:{status}",
                  "TRANSP:TRANSPARENT", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(ics_fold(l) for l in lines) + "\r\n"


def log_notify_error(cfg, message: str):
    try:
        with open(os.path.join(data_dir(cfg), "notifications.log"), "a", encoding="utf-8") as fh:
            fh.write(f"{now_iso()}  ERROR  {message}\n")
    except OSError:
        pass


def notify(cfg: dict, event: str, req: dict, actor: str, previous=None) -> dict:
    ncfg = cfg.get("notifications") or {}
    if not ncfg.get("enabled", True):
        return {"sent": False, "reason": "Email notifications are turned off on the server"}
    recipients = list(req.get("notify") or [])
    recipients += [x.lower() for x in ncfg.get("always_notify") or []]
    if ncfg.get("cc_requester", True):
        recipients.append(req["email"].lower())
    seen, uniq = set(), []
    for r in recipients:
        if r and r not in seen:
            seen.add(r)
            uniq.append(r)
    if not uniq:
        return {"sent": False, "reason": "Nobody to notify"}
    subject, text, body_html = build_email(cfg, event, req, previous)
    ics = build_ics(cfg, [req], method="CANCEL" if event == "cancelled" else "PUBLISH",
                    cancelled=event == "cancelled")
    try:
        import notify_hook  # the file you customise
        result = notify_hook.send_notification(
            recipients=uniq, subject=subject, body_text=text, body_html=body_html, ics=ics,
            event=event, request=req, previous=previous, actor=actor, config=cfg)
    except Exception as exc:  # never lose a saved request because email failed
        log_notify_error(cfg, f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}")
        return {"sent": False, "error": f"{type(exc).__name__}: {exc}", "recipients": uniq}
    if result is False:
        return {"sent": False, "reason": "The mail hook chose not to send", "recipients": uniq}
    return {"sent": True, "recipients": uniq}


# --------------------------------------------------------------------------- routing

def identity_from(cfg: dict, headers: dict, env: dict) -> tuple:
    """Return (identity_email, source). REMOTE_USER wins when Apache auth is on."""
    perms = cfg.get("permissions") or {}
    remote = (env.get("REMOTE_USER") or "").strip()
    if remote and perms.get("trust_remote_user", True):
        remote = remote.split("\\")[-1].lower()  # DOMAIN\\user -> user
        if "@" not in remote:
            dom = (perms.get("remote_user_domain") or cfg.get("email_domain") or "").lstrip("@")
            if dom:
                remote = f"{remote}@{dom}"
        return remote, "server"
    hdr = (headers.get("x-ooo-user") or "").strip().lower()
    return (hdr if EMAIL_RE.match(hdr) else ""), "browser"


def public_config(cfg: dict) -> dict:
    keys = ["app_title", "org_name", "app_url", "email_domain", "default_theme", "week_start",
            "weekend_days", "staffing_alert", "types"]
    out = {k: cfg.get(k) for k in keys}
    o = cfg.get("off_fridays") or {}
    out["off_label"] = o.get("label") or "Off Friday"
    out["off_enabled"] = bool(o.get("enabled"))
    n = cfg.get("notifications") or {}
    out["notifications_enabled"] = bool(n.get("enabled", True))
    out["always_notify"] = n.get("always_notify") or []
    out["anyone_can_edit"] = bool((cfg.get("permissions") or {}).get("anyone_can_edit"))
    return out


def _range_params(q: dict, default_days=400):
    today = dt.date.today()
    start = parse_date(q.get("from"), "from") if q.get("from") else today - dt.timedelta(days=default_days)
    end = parse_date(q.get("to"), "to") if q.get("to") else today + dt.timedelta(days=default_days)
    if end < start:
        raise ApiError(400, "'to' is before 'from'")
    if (end - start).days > 366 * 6:
        raise ApiError(400, "Date range too large")
    return start, end


def route(method: str, action: str, q: dict, body: bytes, headers: dict, env: dict):
    cfg = load_config()
    identity, id_source = identity_from(cfg, headers, env)

    def payload():
        try:
            return json.loads(body.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "Body must be JSON")

    if method == "POST":
        # Same-origin guard: browsers can't send this header cross-site without a CORS preflight.
        if (headers.get("x-requested-with") or "").lower() != "ooo":
            raise ApiError(403, "Missing X-Requested-With header")

    if action == "health":
        return 200, {"ok": True}

    if action == "bootstrap" and method == "GET":
        return 200, {"config": public_config(cfg), "identity": identity, "identity_source": id_source,
                     "is_admin": is_admin(cfg, identity), "today": dt.date.today().isoformat()}

    if action == "calendar" and method == "GET":
        start, end = _range_params(q)
        return 200, {"from": start.isoformat(), "to": end.isoformat(), "days": shaded_days(cfg, start, end)}

    con = connect(cfg)
    try:
        if action == "requests" and method == "GET":
            start, end = _range_params(q)
            sql = "SELECT * FROM requests WHERE deleted=0 AND start<=? AND end>=?"
            args = [end.isoformat(), start.isoformat()]
            if q.get("email"):
                sql += " AND lower(email)=?"
                args.append(q["email"].lower())
            rows = con.execute(sql + " ORDER BY start, name", args).fetchall()
            return 200, {"requests": [row_to_dict(r) for r in rows]}

        if action == "search" and method == "GET":
            term = (q.get("q") or "").strip().lower()
            if len(term) < 2:
                return 200, {"requests": []}
            like = f"%{term}%"
            rows = con.execute(
                "SELECT * FROM requests WHERE deleted=0 AND (lower(name) LIKE ? OR lower(email) LIKE ? "
                "OR lower(note) LIKE ? OR lower(coverage) LIKE ? OR lower(type) LIKE ?) "
                "ORDER BY start DESC LIMIT 60", (like,) * 5).fetchall()
            return 200, {"requests": [row_to_dict(r) for r in rows]}

        if action == "prefs" and method == "GET":
            email = (q.get("email") or "").lower()
            row = con.execute("SELECT * FROM prefs WHERE email=?", (email,)).fetchone()
            return 200, {"email": email, "last_notify": json.loads(row["last_notify"]) if row else []}

        if action == "contacts" and method == "GET":
            people = {}
            for r in con.execute("SELECT email, name, notify, updated_at FROM requests WHERE deleted=0 "
                                 "ORDER BY updated_at"):
                people[r["email"].lower()] = r["name"]
                for e in json.loads(r["notify"] or "[]"):
                    people.setdefault(e.lower(), "")
            for r in con.execute("SELECT email, name FROM prefs"):
                if r["name"]:
                    people[r["email"]] = r["name"]
                else:
                    people.setdefault(r["email"], "")
            return 200, {"contacts": [{"email": e, "name": n} for e, n in sorted(people.items())]}

        if action == "create" and method == "POST":
            data = payload()
            req = clean_request(data, cfg)
            ts = now_iso()
            req.update(id=uuid.uuid4().hex[:12], created_by=identity or req["email"], created_at=ts, updated_at=ts)
            con.execute(
                "INSERT INTO requests(id,name,email,type,start,end,half_start,half_end,tentative,note,coverage,"
                "notify,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (req["id"], req["name"], req["email"], req["type"], req["start"], req["end"],
                 int(req["half_start"]), int(req["half_end"]), int(req["tentative"]), req["note"],
                 req["coverage"], json.dumps(req["notify"]), req["created_by"], ts, ts))
            remember_notify(con, identity or req["email"], req["name"], req["notify"])
            con.commit()
            note = notify(cfg, "created", req, identity) if data.get("send_email", True) else {"sent": False, "reason": "skipped"}
            return 201, {"request": req, "notification": note}

        if action == "update" and method == "POST":
            data = payload()
            old = get_request(con, data.get("id"))
            if not can_edit(cfg, identity, old):
                raise ApiError(403, "Only the person who booked this (or an admin) can change it")
            req = clean_request(data, cfg)
            req.update(id=old["id"], created_by=old["created_by"], created_at=old["created_at"], updated_at=now_iso())
            con.execute(
                "UPDATE requests SET name=?,email=?,type=?,start=?,end=?,half_start=?,half_end=?,tentative=?,"
                "note=?,coverage=?,notify=?,updated_at=? WHERE id=?",
                (req["name"], req["email"], req["type"], req["start"], req["end"], int(req["half_start"]),
                 int(req["half_end"]), int(req["tentative"]), req["note"], req["coverage"],
                 json.dumps(req["notify"]), req["updated_at"], req["id"]))
            remember_notify(con, identity or req["email"], req["name"], req["notify"])
            con.commit()
            note = notify(cfg, "updated", req, identity, old) if data.get("send_email", True) else {"sent": False, "reason": "skipped"}
            return 200, {"request": req, "notification": note}

        if action == "delete" and method == "POST":
            data = payload()
            old = get_request(con, data.get("id"))
            if not can_edit(cfg, identity, old):
                raise ApiError(403, "Only the person who booked this (or an admin) can cancel it")
            con.execute("UPDATE requests SET deleted=1, updated_at=? WHERE id=?", (now_iso(), old["id"]))
            con.commit()
            note = notify(cfg, "cancelled", old, identity) if data.get("send_email", True) else {"sent": False, "reason": "skipped"}
            return 200, {"deleted": old["id"], "notification": note}

        if action == "ics" and method == "GET":
            if q.get("id"):
                reqs = [get_request(con, q["id"])]
            else:
                start, end = _range_params(q, default_days=365)
                sql, args = "SELECT * FROM requests WHERE deleted=0 AND start<=? AND end>=?", [end.isoformat(), start.isoformat()]
                if q.get("email"):
                    sql += " AND lower(email)=?"
                    args.append(q["email"].lower())
                reqs = [row_to_dict(r) for r in con.execute(sql + " ORDER BY start", args)]
            fname = "time-off.ics" if q.get("id") else "ooo-calendar.ics"
            return 200, ("text/calendar; charset=utf-8", build_ics(cfg, reqs), fname)

        if action == "csv" and method == "GET":
            start, end = _range_params(q, default_days=365)
            rows = con.execute("SELECT * FROM requests WHERE deleted=0 AND start<=? AND end>=? ORDER BY start, name",
                               (end.isoformat(), start.isoformat())).fetchall()
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["Name", "Email", "Type", "Start", "End", "Half day start", "Half day end",
                        "Working days", "Tentative", "Backup", "Note", "Notified"])
            for r in rows:
                d = row_to_dict(r)
                w.writerow([d["name"], d["email"], type_info(cfg, d["type"])["label"], d["start"], d["end"],
                            "yes" if d["half_start"] else "", "yes" if d["half_end"] else "",
                            f"{working_days(cfg, d):g}", "yes" if d["tentative"] else "",
                            d["coverage"], d["note"], "; ".join(d["notify"])])
            return 200, ("text/csv; charset=utf-8", "\ufeff" + buf.getvalue(), "time-off.csv")
    finally:
        con.close()

    raise ApiError(404, f"Unknown action '{action}'")


STATUS_TEXT = {200: "OK", 201: "Created", 400: "Bad Request", 403: "Forbidden", 404: "Not Found",
               405: "Method Not Allowed", 500: "Internal Server Error"}


def handle(method: str, query: dict, body: bytes, headers: dict, env: dict):
    """Framework-neutral entry point. Returns (status, [(header, value)], bytes)."""
    headers = {k.lower(): v for k, v in (headers or {}).items()}
    q = {k: (v[0] if isinstance(v, list) else v) for k, v in (query or {}).items()}
    base = [("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff")]
    try:
        status, result = route(method.upper(), q.get("action") or "", q, body or b"", headers, env or {})
        if isinstance(result, tuple):
            ctype, text, fname = result
            disp = "attachment" if q.get("download") == "1" else "inline"
            return status, base + [("Content-Type", ctype),
                                   ("Content-Disposition", f'{disp}; filename="{fname}"')], text.encode("utf-8")
        payload = json.dumps(result, ensure_ascii=False).encode("utf-8")
        return status, base + [("Content-Type", "application/json; charset=utf-8")], payload
    except ApiError as exc:
        return exc.status, base + [("Content-Type", "application/json; charset=utf-8")], \
            json.dumps({"error": exc.message}).encode("utf-8")
    except Exception as exc:  # pragma: no cover - last-resort guard
        traceback.print_exc(file=sys.stderr)
        return 500, base + [("Content-Type", "application/json; charset=utf-8")], \
            json.dumps({"error": f"Server error: {type(exc).__name__}: {exc}"}).encode("utf-8")

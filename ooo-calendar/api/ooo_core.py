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
import hmac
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
    "app_title": "Elsewhere",
    "org_name": "",
    "app_url": "",
    "email_domain": "",
    "default_theme": "minimal",
    "week_start": 0,
    "weekend_days": ["sat", "sun"],
    "staffing_alert": 0,
    "data_dir": "data",
    "permissions": {"anyone_can_edit": False, "admins": [], "trust_remote_user": True,
                    "remote_user_domain": "", "admin_key": "", "reports_admin_only": False},
    "notifications": {"enabled": True, "always_notify": [], "cc_requester": True,
                      "subject_prefix": "[OOO]"},
    "types": [{"id": "vacation", "label": "Vacation", "emoji": "🌴", "color": "#3b82f6"}],
    "off_fridays": {"enabled": False},
    "holidays": [],
    "closures": [],
    "blackouts": [],
    "digest": {"enabled": False, "weekday": "mon", "recipients": [], "include_next_week": True},
    "reminders": {"enabled": True},
    "international": {
        "enabled": True,
        "label": "International travel",
        "help": "Travelling outside the country needs extra approval before you go. "
                "Follow the steps on the international travel page and allow at least two weeks.",
        "link_url": "https://intranet.example.com/travel/international",
        "link_text": "Start international travel approval",
        "types": [],
    },
    "backups": {"enabled": True, "keep": 30, "dir": ""},
    # Functional teams and program teams, for the Group picker. "source" is a URL that returns
    # [{id, name, kind, members:[{username}|email]}] (Contrail's /api/v1/tenants?members=true does);
    # "auto" uses Contrail when both apps are served together. "list" works on its own.
    "groups": {"source": "auto", "list": []},
}

# Config keys an admin may override from the admin page (stored in the database).
EDITABLE_KEYS = ("org_name", "staffing_alert", "holidays", "closures", "blackouts", "off_fridays",
                 "digest", "reminders", "international")
MAX_SERIES = 60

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
    deleted     INTEGER NOT NULL DEFAULT 0,
    handoff     TEXT NOT NULL DEFAULT '',
    international INTEGER NOT NULL DEFAULT 0,
    series_id   TEXT NOT NULL DEFAULT '',
    reminder_sent TEXT NOT NULL DEFAULT ''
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
CREATE TABLE IF NOT EXISTS audit (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    at          TEXT NOT NULL,
    actor       TEXT NOT NULL DEFAULT '',
    action      TEXT NOT NULL,
    request_id  TEXT NOT NULL DEFAULT '',
    summary     TEXT NOT NULL DEFAULT '',
    before      TEXT NOT NULL DEFAULT '',
    after       TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_audit_req ON audit(request_id);
CREATE TABLE IF NOT EXISTS settings (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    updated_by  TEXT NOT NULL DEFAULT ''
);
"""

# Columns added after the first release; connect() adds any that are missing.
MIGRATIONS = {
    "handoff": "ALTER TABLE requests ADD COLUMN handoff TEXT NOT NULL DEFAULT ''",
    "series_id": "ALTER TABLE requests ADD COLUMN series_id TEXT NOT NULL DEFAULT ''",
    "reminder_sent": "ALTER TABLE requests ADD COLUMN reminder_sent TEXT NOT NULL DEFAULT ''",
    "international": "ALTER TABLE requests ADD COLUMN international INTEGER NOT NULL DEFAULT 0",
}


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
    cols = {r[1] for r in con.execute("PRAGMA table_info(requests)")}
    for col, sql in MIGRATIONS.items():
        if col not in cols:
            con.execute(sql)
    con.commit()
    return con


def apply_overrides(cfg: dict, con) -> dict:
    """Return the config with any admin-page overrides from the database applied."""
    rows = con.execute("SELECT key, value FROM settings WHERE key LIKE 'cfg.%'").fetchall()
    if not rows:
        return cfg
    out = json.loads(json.dumps(cfg))
    for r in rows:
        key = r["key"][4:]
        if key in EDITABLE_KEYS:
            try:
                out[key] = json.loads(r["value"])
            except ValueError:
                pass
    return out


def get_state(con, key: str, default=None):
    row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def set_state(con, key: str, value, actor: str = ""):
    con.execute("INSERT INTO settings(key, value, updated_at, updated_by) VALUES(?,?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at, "
                "updated_by=excluded.updated_by", (key, json.dumps(value), now_iso(), actor))


def audit(con, actor: str, action: str, request_id: str = "", summary: str = "", before=None, after=None):
    con.execute("INSERT INTO audit(at, actor, action, request_id, summary, before, after) VALUES(?,?,?,?,?,?,?)",
                (now_iso(), actor or "", action, request_id or "", summary[:500],
                 json.dumps(before) if before is not None else "", json.dumps(after) if after is not None else ""))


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


def working_days(cfg: dict, req: dict, clip_from: dt.date = None, clip_to: dt.date = None,
                 shade: dict = None) -> float:
    """Working days a request uses, optionally only the part between clip_from and clip_to."""
    s0, e0 = dt.date.fromisoformat(req["start"]), dt.date.fromisoformat(req["end"])
    a = max(s0, clip_from) if clip_from else s0
    b = min(e0, clip_to) if clip_to else e0
    if b < a:
        return 0.0
    if shade is None:
        shade = shaded_days(cfg, a, b)
    weekend = weekend_set(cfg)

    def is_work(d):
        return d.weekday() not in weekend and d.isoformat() not in shade

    total = sum(1.0 for d in daterange(a, b) if is_work(d))
    if req.get("half_start") and a == s0 and is_work(s0):
        total -= 0.5
    if req.get("half_end") and s0 != e0 and b == e0 and is_work(e0):
        total -= 0.5
    return max(0.0, total)


def is_working_day(cfg: dict, d: dt.date, shade: dict = None) -> bool:
    if shade is None:
        shade = shaded_days(cfg, d, d)
    return d.weekday() not in weekend_set(cfg) and d.isoformat() not in shade


def next_working_day(cfg: dict, d: dt.date) -> dt.date:
    shade = shaded_days(cfg, d, d + dt.timedelta(days=60))
    x = d + dt.timedelta(days=1)
    for _ in range(60):
        if is_working_day(cfg, x, shade):
            return x
        x += dt.timedelta(days=1)
    return x


# --------------------------------------------------------------------------- blackouts

def blackouts_between(cfg: dict, start: dt.date, end: dt.date) -> list:
    """Blackout periods (release freezes, quarter end...) overlapping start..end."""
    out = []
    for b in cfg.get("blackouts") or []:
        try:
            a = dt.date.fromisoformat(b["start"])
            z = dt.date.fromisoformat(b.get("end") or b["start"])
        except (KeyError, ValueError, TypeError):
            continue
        if a <= end and z >= start:
            out.append({"name": str(b.get("name") or "Blackout"), "start": a.isoformat(), "end": z.isoformat(),
                        "mode": "block" if b.get("mode") == "block" else "warn",
                        "exempt_types": list(b["exempt_types"]) if isinstance(b.get("exempt_types"), list) else ["sick"]})
    return out


def blackout_conflicts(cfg: dict, req: dict) -> list:
    if type_info(cfg, req["type"]).get("counts_as_time_off") is False:
        return []
    a, b = dt.date.fromisoformat(req["start"]), dt.date.fromisoformat(req["end"])
    return [x for x in blackouts_between(cfg, a, b) if req["type"] not in x["exempt_types"]]


def check_blackouts(cfg: dict, req: dict, identity: str):
    for bo in blackout_conflicts(cfg, req):
        if bo["mode"] == "block" and not is_admin(cfg, identity):
            a, b = dt.date.fromisoformat(bo["start"]), dt.date.fromisoformat(bo["end"])
            when = f"{a:%b} {a.day}" + ("" if a == b else f" – {b:%b} {b.day}")
            raise ApiError(400, f"{when} is blocked ({bo['name']}), so time off can't be booked then. "
                                "Ask an admin if you need an exception.")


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
        "handoff": row["handoff"], "series_id": row["series_id"], "international": bool(row["international"]),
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
        "handoff": str(payload.get("handoff") or "").strip()[:4000],
        "international": bool(payload.get("international")),
        "notify": clean_emails(payload.get("notify") or [], cfg),
    }


def occurrences(cfg: dict, req: dict, repeat) -> list:
    """Expand a repeat rule ({"every_weeks": 1|2, "until": date}) into (start, end) pairs."""
    if not repeat:
        return [(req["start"], req["end"])]
    if not isinstance(repeat, dict):
        raise ApiError(400, "Bad repeat rule")
    try:
        every = int(repeat.get("every_weeks") or 1)
    except (TypeError, ValueError):
        raise ApiError(400, "Bad repeat rule")
    if every not in (1, 2, 3, 4):
        raise ApiError(400, "Repeat every 1 to 4 weeks")
    start, end = dt.date.fromisoformat(req["start"]), dt.date.fromisoformat(req["end"])
    until = parse_date(repeat.get("until"), "Repeat until")
    if until < start:
        raise ApiError(400, "'Repeat until' is before the first day")
    if (until - start).days > MAX_SPAN_DAYS:
        raise ApiError(400, "A repeating request can run for at most a year")
    span = (end - start).days
    if span >= 7 * every:
        raise ApiError(400, "Each repeat would overlap the next one. Shorten the dates or repeat less often.")
    out, k = [], 0
    shade = shaded_days(cfg, start, until + dt.timedelta(days=span))
    while True:
        a = start + dt.timedelta(weeks=every * k)
        if a > until:
            break
        b = a + dt.timedelta(days=span)
        if working_days(cfg, {**req, "start": a.isoformat(), "end": b.isoformat()}, shade=shade) > 0:
            out.append((a.isoformat(), b.isoformat()))
        k += 1
    if not out:
        raise ApiError(400, "Every repeat falls on a weekend or holiday")
    if len(out) > MAX_SERIES:
        raise ApiError(400, f"That's {len(out)} repeats; the limit is {MAX_SERIES}")
    return out


def short_range(req: dict) -> str:
    a, b = dt.date.fromisoformat(req["start"]), dt.date.fromisoformat(req["end"])
    first = f"{a:%b} {a.day}"
    if a == b:
        return f"{first}, {a.year}"
    return f"{first} – {b:%b} {b.day}, {b.year}" if a.year == b.year else f"{first}, {a.year} – {b:%b} {b.day}, {b.year}"


def change_summary(cfg: dict, old: dict, new: dict) -> str:
    parts = []
    if (old["start"], old["end"], old["half_start"], old["half_end"]) != \
            (new["start"], new["end"], new["half_start"], new["half_end"]):
        parts.append(f"Dates {short_range(old)} → {short_range(new)}")
    if old["type"] != new["type"]:
        parts.append(f"Type {type_info(cfg, old['type'])['label']} → {type_info(cfg, new['type'])['label']}")
    if bool(old.get("international")) != bool(new.get("international")):
        parts.append("Marked as international travel" if new.get("international") else "No longer international travel")
    if old["tentative"] != new["tentative"]:
        parts.append("Marked tentative" if new["tentative"] else "Confirmed (no longer tentative)")
    if old["email"].lower() != new["email"].lower() or old["name"] != new["name"]:
        parts.append(f"Person {old['name']} → {new['name']}")
    for field, label in (("coverage", "backup contact"), ("note", "note"), ("handoff", "hand-off notes")):
        if (old.get(field) or "") != (new.get(field) or ""):
            parts.append(f"{'Added' if not old.get(field) else 'Removed' if not new.get(field) else 'Changed'} {label}")
    added = set(new["notify"]) - set(old["notify"])
    removed = set(old["notify"]) - set(new["notify"])
    if added:
        parts.append("Now notifying " + ", ".join(sorted(added)))
    if removed:
        parts.append("Stopped notifying " + ", ".join(sorted(removed)))
    return "; ".join(parts) or "Saved with no changes"


def get_request(con, rid: str) -> dict:
    row = con.execute("SELECT * FROM requests WHERE id=? AND deleted=0", (str(rid),)).fetchone()
    if not row:
        raise ApiError(404, "That request no longer exists")
    return row_to_dict(row)


def is_admin(cfg, identity: str) -> bool:
    admins = {a.lower() for a in (cfg.get("permissions") or {}).get("admins") or []}
    return bool(identity) and identity.lower() in admins


def admin_check(cfg, identity: str, source: str, headers: dict) -> str:
    """Return '' if this caller may use the admin tools, else the reason why not."""
    if not is_admin(cfg, identity):
        return "Only admins can do that"
    if source == "server":
        return ""
    key = str((cfg.get("permissions") or {}).get("admin_key") or "")
    if not key:
        return ("Admin tools need either Apache login (REMOTE_USER) or an admin_key in config.json. "
                "See the README.")
    given = str(headers.get("x-ooo-admin-key") or "")
    if not hmac.compare_digest(given.encode("utf-8"), key.encode("utf-8")):
        return "Enter the admin key to use the admin tools"
    return ""


def require_admin(cfg, identity, source, headers):
    why = admin_check(cfg, identity, source, headers)
    if why:
        raise ApiError(403, why)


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
    days = req["series_total"] if "series_total" in req else working_days(cfg, req)
    days_txt = f"{days:g} working day{'s' if days != 1 else ''}"
    verb = {"created": "will be out", "updated": "updated their time off", "cancelled": "cancelled their time off",
            "restored": "restored their time off"}[event]
    tentative = " (tentative)" if req.get("tentative") else ""
    subject = f"{prefix} {req['name']}: {t['label']}{tentative}, {rng}".strip()
    if event == "cancelled":
        subject = f"{prefix} Cancelled: {req['name']}, {t['label']}, {rng}".strip()
    if event == "restored":
        subject = f"{prefix} Back on: {req['name']}, {t['label']}, {rng}".strip()
    repeat = req.get("repeat_text") or ""
    intl = international_info(cfg) if req.get("international") else None

    lines = [f"{req['name']} {verb}.", "", f"  What:  {t['label']}{tentative}", f"  When:  {rng}"]
    if repeat:
        lines.append(f"  Repeats: {repeat}")
    lines.append(f"  Total: {days_txt}")
    if intl:
        lines.append(f"  Travel: {intl['label']}")
    if req.get("coverage"):
        lines.append(f"  Backup contact: {req['coverage']}")
    if req.get("note"):
        lines += ["", req["note"]]
    if intl and event != "cancelled" and (intl["help"] or intl["link_url"]):
        lines += ["", f"{intl['label']}: extra approval needed.", *([intl["help"]] if intl["help"] else []),
                  *([f"{intl['link_text']}: {intl['link_url']}"] if intl["link_url"] else [])]
    if req.get("handoff") and event != "cancelled":
        lines += ["", "Hand-off notes:", req["handoff"]]
    if previous and event == "updated":
        lines += ["", f"Previously: {type_info(cfg, previous['type'])['label']}, {fmt_range(previous)}"]
    if cfg.get("app_url"):
        lines += ["", f"Team calendar: {cfg['app_url']}"]
    text = "\n".join(lines)

    e = html.escape
    color = t.get("color") or "#3b82f6"
    banner = {"created": "Time off scheduled", "updated": "Time off updated",
              "cancelled": "Time off cancelled", "restored": "Time off restored"}[event]
    rows = [("What", f"{e(t['label'])}{e(tentative)}"), ("When", e(rng))]
    if repeat:
        rows.append(("Repeats", e(repeat)))
    rows.append(("Total", e(days_txt)))
    if intl:
        rows.append(("Travel", e(intl["label"])))
    if req.get("coverage"):
        rows.append(("Backup", e(req["coverage"])))
    if previous and event == "updated":
        rows.append(("Was", e(f"{type_info(cfg, previous['type'])['label']}, {fmt_range(previous)}")))
    row_html = "".join(
        f'<tr><td style="padding:6px 16px 6px 0;color:#64748b;font-size:13px;white-space:nowrap;vertical-align:top">{k}</td>'
        f'<td style="padding:6px 0;color:#0f172a;font-size:15px">{v}</td></tr>' for k, v in rows)
    note_html = (f'<p style="margin:16px 0 0;padding:12px 14px;background:#f1f5f9;border-radius:8px;'
                 f'color:#334155;font-size:14px;white-space:pre-wrap">{e(req["note"])}</p>') if req.get("note") else ""
    if intl and event != "cancelled" and (intl["help"] or intl["link_url"]):
        note_html += (f'<div style="margin:16px 0 0;padding:12px 14px;background:#fff7ed;border:1px solid #fed7aa;'
                      f'border-radius:8px;color:#7c2d12;font-size:14px">'
                      f'<b>{e(intl["label"])}: extra approval needed.</b>'
                      + (f'<div style="margin-top:4px">{e(intl["help"])}</div>' if intl["help"] else "")
                      + (f'<div style="margin-top:8px"><a href="{e(intl["link_url"])}" style="color:#c2410c;font-weight:600">'
                         f'{e(intl["link_text"])} &rarr;</a></div>' if intl["link_url"] else "")
                      + '</div>')
    if req.get("handoff") and event != "cancelled":
        note_html += (f'<div style="margin:18px 0 0;font-size:12px;letter-spacing:.06em;text-transform:uppercase;'
                      f'color:#64748b;font-weight:700">Hand-off notes</div>'
                      f'<p style="margin:6px 0 0;padding:12px 14px;border:1px solid #e2e8f0;border-radius:8px;'
                      f'color:#334155;font-size:14px;white-space:pre-wrap">{e(req["handoff"])}</p>')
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
<p style="color:#94a3b8;font-size:12px;margin:14px 0 0">Sent by {e(cfg.get('app_title') or 'Elsewhere')} on behalf of {e(req['email'])}</p>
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
    title = cfg.get("app_title") or "Elsewhere"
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
        if r.get("international"):
            desc += "\n\n" + international_info(cfg)["label"]
        if r.get("handoff"):
            desc += f"\n\nHand-off notes:\n{r['handoff']}"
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


def unique(items) -> list:
    seen, out = set(), []
    for x in items:
        x = (x or "").strip().lower()
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def send_via_hook(cfg: dict, recipients: list, subject: str, text: str, body_html: str, ics, event: str,
                  **context) -> dict:
    """Hand one rendered message to notify_hook.send_notification; never raises."""
    if not recipients:
        return {"sent": False, "reason": "Nobody to notify"}
    try:
        import notify_hook  # the file you customise
        result = notify_hook.send_notification(
            recipients=recipients, subject=subject, body_text=text, body_html=body_html, ics=ics,
            event=event, config=cfg, **context)
    except Exception as exc:  # never lose a saved request because email failed
        log_notify_error(cfg, f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}")
        return {"sent": False, "error": f"{type(exc).__name__}: {exc}", "recipients": recipients}
    if result is False:
        return {"sent": False, "reason": "The mail hook chose not to send", "recipients": recipients}
    return {"sent": True, "recipients": recipients}


def notify(cfg: dict, event: str, req: dict, actor: str, previous=None, series=None) -> dict:
    ncfg = cfg.get("notifications") or {}
    if not ncfg.get("enabled", True):
        return {"sent": False, "reason": "Email notifications are turned off on the server"}
    recipients = list(req.get("notify") or [])
    recipients += [x.lower() for x in ncfg.get("always_notify") or []]
    if ncfg.get("cc_requester", True):
        recipients.append(req["email"].lower())
    uniq = unique(recipients)
    if not uniq:
        return {"sent": False, "reason": "Nobody to notify"}
    subject, text, body_html = build_email(cfg, event, req, previous)
    ics = build_ics(cfg, series or [req], method="CANCEL" if event == "cancelled" else "PUBLISH",
                    cancelled=event == "cancelled")
    return send_via_hook(cfg, uniq, subject, text, body_html, ics, event,
                         request=req, previous=previous, actor=actor, series=series)


# --------------------------------------------------------------------------- admin settings

def _s(v, field, maxlen=120, required=False):
    v = str(v if v is not None else "").strip()
    if required and not v:
        raise ApiError(400, f"{field} is required")
    return v[:maxlen]


def _i(v, field, lo, hi):
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise ApiError(400, f"{field} must be a whole number")
    if not lo <= n <= hi:
        raise ApiError(400, f"{field} must be between {lo} and {hi}")
    return n


def _list(v, field, limit=300):
    if not isinstance(v, list):
        raise ApiError(400, f"{field} must be a list")
    if len(v) > limit:
        raise ApiError(400, f"{field} has too many entries")
    return v


def _dates(values, field):
    return sorted({parse_date(x, field).isoformat() for x in _list(values or [], field)})


def validate_setting(key: str, value, cfg: dict):
    """Check an admin-page value and return the cleaned version to store."""
    if key == "org_name":
        return _s(value, "Team name")
    if key == "staffing_alert":
        return _i(value, "Staffing alert", 0, 999)
    if key == "holidays":
        out = []
        for i, h in enumerate(_list(value, "Holidays", 200), 1):
            if not isinstance(h, dict):
                raise ApiError(400, f"Holiday {i} is not valid")
            name = _s(h.get("name"), f"Holiday {i} name", 80, required=True)
            rule = h.get("rule") or "fixed"
            item = {"name": name, "rule": rule}
            if rule == "fixed":
                item["month"] = _i(h.get("month"), f"{name}: month", 1, 12)
                item["day"] = _i(h.get("day"), f"{name}: day", 1, 31)
                try:
                    dt.date(2024, item["month"], item["day"])
                except ValueError:
                    raise ApiError(400, f"{name}: that day doesn't exist")
                item["observed"] = bool(h.get("observed"))
            elif rule == "nth_weekday":
                item["month"] = _i(h.get("month"), f"{name}: month", 1, 12)
                wd = str(h.get("weekday") or "").lower()[:3]
                if wd not in WEEKDAYS:
                    raise ApiError(400, f"{name}: pick a weekday")
                item["weekday"] = wd
                item["n"] = _i(h.get("n"), f"{name}: which week", -1, 5)
                if item["n"] == 0:
                    raise ApiError(400, f"{name}: pick which week")
            elif rule == "date":
                item["date"] = parse_date(h.get("date"), f"{name}: date").isoformat()
            elif rule == "easter":
                pass
            else:
                raise ApiError(400, f"{name}: unknown rule '{rule}'")
            if h.get("offset_days") not in (None, "", 0, "0"):
                item["offset_days"] = _i(h.get("offset_days"), f"{name}: offset", -400, 400)
            for yk in ("from_year", "until_year"):
                if h.get(yk) not in (None, ""):
                    item[yk] = _i(h.get(yk), f"{name}: {yk.replace('_', ' ')}", 1900, 2200)
            out.append(item)
        return out
    if key in ("closures", "blackouts"):
        label = "Closure" if key == "closures" else "Blackout"
        types = {t["id"] for t in cfg.get("types") or []}
        out = []
        for i, c in enumerate(_list(value, label + "s", 200), 1):
            if not isinstance(c, dict):
                raise ApiError(400, f"{label} {i} is not valid")
            name = _s(c.get("name"), f"{label} {i} name", 80, required=True)
            a = parse_date(c.get("start"), f"{name}: first day")
            b = parse_date(c.get("end") or c.get("start"), f"{name}: last day")
            if b < a:
                raise ApiError(400, f"{name}: last day is before the first day")
            item = {"name": name, "start": a.isoformat(), "end": b.isoformat()}
            if key == "blackouts":
                item["mode"] = "block" if c.get("mode") == "block" else "warn"
                ex = c.get("exempt_types")
                item["exempt_types"] = [x for x in (ex if isinstance(ex, list) else ["sick"]) if x in types]
            out.append(item)
        return out
    if key == "off_fridays":
        if not isinstance(value, dict):
            raise ApiError(400, "Off Fridays must be an object")
        mode = value.get("mode") or "biweekly"
        if mode not in ("biweekly", "nth_of_month", "all", "list"):
            raise ApiError(400, "Unknown off-Friday pattern")
        out = {"enabled": bool(value.get("enabled")), "label": _s(value.get("label") or "Off Friday", "Label", 40),
               "mode": mode, "skip_if_holiday": bool(value.get("skip_if_holiday", True)),
               "dates": _dates(value.get("dates"), "Extra off day"),
               "exclude": _dates(value.get("exclude"), "Skipped off day")}
        if mode == "biweekly":
            anchor = parse_date(value.get("anchor"), "First off Friday")
            if anchor.weekday() != 4:
                raise ApiError(400, "The first off Friday has to be a Friday")
            out["anchor"] = anchor.isoformat()
        nth = sorted({_i(n, "Week of month", -1, 5) for n in _list(value.get("nth") or [], "Weeks")} - {0})
        if mode == "nth_of_month" and not nth:
            raise ApiError(400, "Pick at least one Friday of the month")
        out["nth"] = nth
        return out
    if key == "digest":
        if not isinstance(value, dict):
            raise ApiError(400, "Digest settings must be an object")
        wd = str(value.get("weekday") or "mon").lower()[:3]
        if wd not in WEEKDAYS:
            raise ApiError(400, "Pick a day for the digest")
        return {"enabled": bool(value.get("enabled")), "weekday": wd,
                "recipients": clean_emails(value.get("recipients") or [], cfg),
                "include_next_week": bool(value.get("include_next_week", True))}
    if key == "international":
        if not isinstance(value, dict):
            raise ApiError(400, "International travel settings must be an object")
        url = str(value.get("link_url") or "").strip()
        if url and not safe_url(url):
            raise ApiError(400, "The approval link must start with https://, http://, mailto: or /")
        types = {t["id"] for t in cfg.get("types") or []}
        return {"enabled": bool(value.get("enabled")),
                "label": _s(value.get("label") or "International travel", "Tick box label", 60),
                "help": _s(value.get("help"), "Help text", 800),
                "link_url": url, "link_text": _s(value.get("link_text") or "", "Link text", 80),
                "types": [t for t in _list(value.get("types") or [], "Types", 50) if t in types]}
    if key == "reminders":
        if not isinstance(value, dict):
            raise ApiError(400, "Reminder settings must be an object")
        return {"enabled": bool(value.get("enabled"))}
    raise ApiError(400, f"'{key}' can't be changed here")


def holiday_preview(cfg: dict, years) -> list:
    out = []
    for y in years:
        a, b = dt.date(y, 1, 1), dt.date(y, 12, 31)
        for iso, tags in sorted(shaded_days(cfg, a, b).items()):
            for t in tags:
                if t["kind"] != "offday":
                    out.append({"date": iso, "name": t["name"], "kind": t["kind"]})
    return out


# --------------------------------------------------------------------------- reports

def build_report(cfg: dict, con, start: dt.date, end: dt.date) -> dict:
    rows = [row_to_dict(r) for r in con.execute(
        "SELECT * FROM requests WHERE deleted=0 AND start<=? AND end>=? ORDER BY start",
        (end.isoformat(), start.isoformat()))]
    shade = shaded_days(cfg, start, end)
    people, types, months = {}, {}, {}
    total = 0.0
    for r in rows:
        counts = type_info(cfg, r["type"]).get("counts_as_time_off") is not False
        d = working_days(cfg, r, start, end, shade=shade)
        p = people.setdefault(r["email"].lower(), {"email": r["email"].lower(), "name": r["name"], "total": 0.0,
                                                   "by_type": {}, "requests": 0, "not_counted": 0.0})
        p["name"] = r["name"]
        p["requests"] += 1
        p["by_type"][r["type"]] = p["by_type"].get(r["type"], 0) + d
        types[r["type"]] = types.get(r["type"], 0) + d
        if not counts:
            p["not_counted"] += d
            continue
        p["total"] += d
        total += d
        # split by month for the trend chart
        a = max(dt.date.fromisoformat(r["start"]), start)
        z = min(dt.date.fromisoformat(r["end"]), end)
        m = dt.date(a.year, a.month, 1)
        while m <= z:
            nxt = dt.date(m.year + (m.month == 12), m.month % 12 + 1, 1)
            part = working_days(cfg, r, max(a, m), min(z, nxt - dt.timedelta(days=1)), shade=shade)
            key = f"{m:%Y-%m}"
            months[key] = months.get(key, 0) + part
            m = nxt
    # every month in range, so gaps show as zero
    month_list = []
    m = dt.date(start.year, start.month, 1)
    while m <= end:
        month_list.append({"month": f"{m:%Y-%m}", "days": months.get(f"{m:%Y-%m}", 0)})
        m = dt.date(m.year + (m.month == 12), m.month % 12 + 1, 1)

    # people who haven't had real time off in six months
    today = dt.date.today()
    since = today - dt.timedelta(days=730)
    last_off, names, booked = {}, {}, set()
    for r in con.execute("SELECT name, email, type, start, end FROM requests WHERE deleted=0 AND end>=?",
                         (since.isoformat(),)):
        e = r["email"].lower()
        names[e] = r["name"]
        if type_info(cfg, r["type"]).get("counts_as_time_off") is False:
            continue
        if r["start"] > today.isoformat():
            booked.add(e)
            continue
        last = min(r["end"], today.isoformat())
        if last > last_off.get(e, ""):
            last_off[e] = last
    cutoff = (today - dt.timedelta(days=182)).isoformat()
    stale = sorted(({"email": e, "name": names[e], "last": last_off.get(e, "")} for e in names
                    if last_off.get(e, "") < cutoff and e not in booked), key=lambda x: (x["last"], x["name"]))
    plist = sorted(people.values(), key=lambda p: (-p["total"], p["name"].lower()))
    return {"from": start.isoformat(), "to": end.isoformat(), "total": total, "people": plist,
            "types": types, "months": month_list, "stale": stale, "requests": len(rows)}


# --------------------------------------------------------------------------- backups

BACKUP_RE = re.compile(r"^ooo-\d{4}-\d{2}-\d{2}(?:-\d{6})?\.sqlite3$")


def backup_dir(cfg: dict) -> str:
    d = (cfg.get("backups") or {}).get("dir") or os.path.join(data_dir(cfg), "backups")
    if not os.path.isabs(d):
        d = os.path.join(APP_ROOT, d)
    os.makedirs(d, exist_ok=True)
    return d


def list_backups(cfg: dict) -> list:
    d = backup_dir(cfg)
    out = []
    for name in os.listdir(d):
        if BACKUP_RE.match(name):
            st = os.stat(os.path.join(d, name))
            out.append({"name": name, "size": st.st_size,
                        "modified": dt.datetime.fromtimestamp(st.st_mtime, dt.timezone.utc).replace(microsecond=0).isoformat()})
    return sorted(out, key=lambda b: b["name"], reverse=True)


def make_backup(cfg: dict, con=None, manual: bool = False) -> dict:
    """Copy the live database safely (SQLite online backup) and prune old copies."""
    now = dt.datetime.now()
    name = f"ooo-{now:%Y-%m-%d}" + (f"-{now:%H%M%S}" if manual else "") + ".sqlite3"
    d = backup_dir(cfg)
    final, tmp = os.path.join(d, name), os.path.join(d, name + ".tmp")
    own = con is None
    src = connect(cfg) if own else con
    try:
        dst = sqlite3.connect(tmp)
        with dst:
            src.backup(dst)
        dst.close()
        os.replace(tmp, final)
    finally:
        if own:
            src.close()
        if os.path.exists(tmp):
            os.remove(tmp)
    keep = int((cfg.get("backups") or {}).get("keep") or 30)
    for old in list_backups(cfg)[keep:]:
        try:
            os.remove(os.path.join(d, old["name"]))
        except OSError:
            pass
    return {"name": name, "size": os.path.getsize(final)}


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


def safe_url(url) -> str:
    """Only allow http(s), mailto and site-relative links in config-provided URLs."""
    u = str(url or "").strip()
    if re.match(r"^(https?://|mailto:|/)", u, re.I) and not u.startswith("//") and len(u) <= 500:
        return u
    return ""


def international_info(cfg: dict) -> dict:
    i = {**DEFAULT_CONFIG["international"], **(cfg.get("international") or {})}
    return {"enabled": bool(i.get("enabled")), "label": str(i.get("label") or "International travel"),
            "help": str(i.get("help") or ""), "link_url": safe_url(i.get("link_url")),
            "link_text": str(i.get("link_text") or "International travel approval"),
            "types": [str(t) for t in i.get("types") or []]}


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
    out["reports_admin_only"] = bool((cfg.get("permissions") or {}).get("reports_admin_only"))
    out["digest_enabled"] = bool((cfg.get("digest") or {}).get("enabled"))
    out["reminders_enabled"] = bool((cfg.get("reminders") or {}).get("enabled", True))
    out["international"] = international_info(cfg)
    out["groups"] = groups_info(cfg)
    return out


GROUP_KINDS = ("functional", "program", "group")


def groups_info(cfg: dict) -> dict:
    """Groups from config, cleaned up: ids, a known kind, lower-case member emails."""
    g = cfg.get("groups") or {}
    dom = (cfg.get("email_domain") or "").lstrip("@")
    out = []
    for item in g.get("list") or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        members = []
        for m in item.get("members") or []:
            m = str(m.get("username", "") if isinstance(m, dict) else m).strip().lower()
            if m and "@" not in m and dom:
                m = f"{m}@{dom}"
            if m:
                members.append(m)
        kind = item.get("kind") if item.get("kind") in GROUP_KINDS else "group"
        out.append({"id": str(item["id"])[:64], "name": str(item.get("name") or item["id"])[:120],
                    "kind": kind, "members": sorted(set(members))})
    source = str(g.get("source") or "")
    if source not in ("", "auto") and not source.startswith(("/", "https://", "http://")):
        source = ""
    return {"source": source, "list": out}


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
    file_cfg = load_config()

    def payload():
        try:
            data = json.loads(body.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "Body must be JSON")
        if not isinstance(data, dict):
            raise ApiError(400, "Expected a JSON object")
        return data

    if method == "POST":
        # Same-origin guard: browsers can't send this header cross-site without a CORS preflight.
        if (headers.get("x-requested-with") or "").lower() != "ooo":
            raise ApiError(403, "Missing X-Requested-With header")

    if action == "health":
        return 200, {"ok": True}

    con = connect(file_cfg)
    try:
        cfg = apply_overrides(file_cfg, con)
        identity, id_source = identity_from(cfg, headers, env)
        actor = identity

        def admin():
            require_admin(cfg, identity, id_source, headers)

        if action == "bootstrap" and method == "GET":
            perms = cfg.get("permissions") or {}
            admin_why = admin_check(cfg, identity, id_source, headers) if is_admin(cfg, identity) else ""
            return 200, {"config": public_config(cfg), "identity": identity, "identity_source": id_source,
                         "is_admin": is_admin(cfg, identity), "admin_ready": is_admin(cfg, identity) and not admin_why,
                         "admin_needs_key": is_admin(cfg, identity) and id_source != "server"
                         and bool(perms.get("admin_key")),
                         "today": dt.date.today().isoformat()}

        if action == "calendar" and method == "GET":
            start, end = _range_params(q)
            days = shaded_days(cfg, start, end)
            for bo in blackouts_between(cfg, start, end):
                a, b = dt.date.fromisoformat(bo["start"]), dt.date.fromisoformat(bo["end"])
                for d in daterange(max(a, start), min(b, end)):
                    days.setdefault(d.isoformat(), []).append(
                        {"kind": "blackout", "name": bo["name"], "mode": bo["mode"], "exempt": bo["exempt_types"],
                         "start": bo["start"], "end": bo["end"]})
            return 200, {"from": start.isoformat(), "to": end.isoformat(), "days": days}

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
                "OR lower(note) LIKE ? OR lower(coverage) LIKE ? OR lower(type) LIKE ? OR lower(handoff) LIKE ? OR (international=1 AND 'international travel' LIKE ?)) "
                "ORDER BY start DESC LIMIT 60", (like,) * 7).fetchall()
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
            dates = occurrences(cfg, req, data.get("repeat"))
            for a, b in dates:
                check_blackouts(cfg, {**req, "start": a, "end": b}, identity)
            ts = now_iso()
            series_id = uuid.uuid4().hex[:12] if len(dates) > 1 else ""
            created = []
            for a, b in dates:
                item = {**req, "start": a, "end": b, "id": uuid.uuid4().hex[:12], "created_by": identity or req["email"],
                        "created_at": ts, "updated_at": ts, "series_id": series_id}
                con.execute(
                    "INSERT INTO requests(id,name,email,type,start,end,half_start,half_end,tentative,note,coverage,"
                    "notify,created_by,created_at,updated_at,handoff,series_id,international) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (item["id"], item["name"], item["email"], item["type"], a, b,
                     int(item["half_start"]), int(item["half_end"]), int(item["tentative"]), item["note"],
                     item["coverage"], json.dumps(item["notify"]), item["created_by"], ts, ts, item["handoff"], series_id,
                     int(item["international"])))
                created.append(item)
            first = created[0]
            summary = f"Booked {type_info(cfg, req['type'])['label']}, {short_range(first)}"
            if series_id:
                summary += f" (repeats: {len(created)} times, until {short_range(created[-1])})"
            for item in created:
                audit(con, actor or req["email"], "created", item["id"], summary, after=item)
            remember_notify(con, identity or req["email"], req["name"], req["notify"])
            con.commit()
            note = {"sent": False, "reason": "skipped"}
            if data.get("send_email", True):
                mail_req = dict(first)
                if series_id:
                    every = int(data["repeat"].get("every_weeks") or 1)
                    a0 = dt.date.fromisoformat(first["start"])
                    mail_req["repeat_text"] = (f"every {'week' if every == 1 else f'{every} weeks'} on {a0:%A}, "
                                               f"{len(created)} times until {short_range(created[-1])}")
                    mail_req["series_total"] = sum(working_days(cfg, x) for x in created)
                note = notify(cfg, "created", mail_req, identity, series=created)
            return 201, {"request": first, "requests": created, "notification": note}

        if action == "update" and method == "POST":
            data = payload()
            old = get_request(con, data.get("id"))
            if not can_edit(cfg, identity, old):
                raise ApiError(403, "Only the person who booked this (or an admin) can change it")
            req = clean_request(data, cfg)
            check_blackouts(cfg, req, identity)
            req.update(id=old["id"], created_by=old["created_by"], created_at=old["created_at"], updated_at=now_iso(),
                       series_id=old["series_id"])
            moved = (old["start"], old["end"]) != (req["start"], req["end"])
            con.execute(
                "UPDATE requests SET name=?,email=?,type=?,start=?,end=?,half_start=?,half_end=?,tentative=?,"
                "note=?,coverage=?,notify=?,updated_at=?,handoff=?,international=?" + (",reminder_sent=''" if moved else "") +
                " WHERE id=?",
                (req["name"], req["email"], req["type"], req["start"], req["end"], int(req["half_start"]),
                 int(req["half_end"]), int(req["tentative"]), req["note"], req["coverage"],
                 json.dumps(req["notify"]), req["updated_at"], req["handoff"], int(req["international"]), req["id"]))
            audit(con, actor, "updated", req["id"], change_summary(cfg, old, req), before=old, after=req)
            remember_notify(con, identity or req["email"], req["name"], req["notify"])
            con.commit()
            note = notify(cfg, "updated", req, identity, old) if data.get("send_email", True) else {"sent": False, "reason": "skipped"}
            return 200, {"request": req, "notification": note}

        if action == "delete" and method == "POST":
            data = payload()
            old = get_request(con, data.get("id"))
            if not can_edit(cfg, identity, old):
                raise ApiError(403, "Only the person who booked this (or an admin) can cancel it")
            targets = [old]
            if data.get("series") and old["series_id"]:
                targets = [row_to_dict(r) for r in con.execute(
                    "SELECT * FROM requests WHERE deleted=0 AND series_id=? AND start>=? ORDER BY start",
                    (old["series_id"], old["start"]))]
            ts = now_iso()
            for t in targets:
                con.execute("UPDATE requests SET deleted=1, updated_at=? WHERE id=?", (ts, t["id"]))
                audit(con, actor, "cancelled", t["id"],
                      f"Cancelled {type_info(cfg, t['type'])['label']}, {short_range(t)}"
                      + (f" (with {len(targets) - 1} later repeats)" if len(targets) > 1 else ""), before=t)
            con.commit()
            note = {"sent": False, "reason": "skipped"}
            if data.get("send_email", True):
                mail_req = dict(old)
                if len(targets) > 1:
                    mail_req["repeat_text"] = f"this and the {len(targets) - 1} later repeats are all cancelled"
                    mail_req["series_total"] = sum(working_days(cfg, x) for x in targets)
                note = notify(cfg, "cancelled", mail_req, identity, series=targets)
            return 200, {"deleted": old["id"], "deleted_ids": [t["id"] for t in targets], "notification": note}

        if action == "restore" and method == "POST":
            data = payload()
            ids = data.get("ids") or ([data["id"]] if data.get("id") else [])
            if not isinstance(ids, list) or not ids or len(ids) > MAX_SERIES:
                raise ApiError(400, "Nothing to restore")
            restored = []
            for rid in ids:
                row = con.execute("SELECT * FROM requests WHERE id=? AND deleted=1", (str(rid),)).fetchone()
                if not row:
                    continue
                r = row_to_dict(row)
                if not can_edit(cfg, identity, r):
                    raise ApiError(403, "Only the person who booked this (or an admin) can restore it")
                restored.append(r)
            if not restored:
                raise ApiError(404, "That request can't be restored (it may already be back)")
            ts = now_iso()
            for r in restored:
                con.execute("UPDATE requests SET deleted=0, updated_at=? WHERE id=?", (ts, r["id"]))
                r["updated_at"] = ts
                audit(con, actor, "restored", r["id"], f"Restored {type_info(cfg, r['type'])['label']}, {short_range(r)}",
                      after=r)
            con.commit()
            note = {"sent": False, "reason": "skipped"}
            if data.get("send_email"):
                mail_req = dict(restored[0])
                if len(restored) > 1:
                    mail_req["repeat_text"] = f"this and {len(restored) - 1} more repeats are back on"
                    mail_req["series_total"] = sum(working_days(cfg, x) for x in restored)
                note = notify(cfg, "restored", mail_req, identity, series=restored)
            return 200, {"requests": restored, "notification": note}

        if action == "history" and method == "GET":
            rid = str(q.get("id") or "")
            rows = con.execute("SELECT at, actor, action, summary FROM audit WHERE request_id=? ORDER BY id",
                               (rid,)).fetchall()
            return 200, {"history": [dict(r) for r in rows]}

        if action == "report" and method == "GET":
            if (cfg.get("permissions") or {}).get("reports_admin_only"):
                admin()
            start, end = _range_params(q, default_days=180)
            return 200, build_report(cfg, con, start, end)

        if action == "report_csv" and method == "GET":
            if (cfg.get("permissions") or {}).get("reports_admin_only"):
                admin()
            start, end = _range_params(q, default_days=180)
            rep = build_report(cfg, con, start, end)
            types = cfg.get("types") or []
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["Name", "Email", "Working days off"] + [t["label"] for t in types] + ["Requests"])
            for p in rep["people"]:
                w.writerow([p["name"], p["email"], f"{p['total']:g}"]
                           + [f"{p['by_type'].get(t['id'], 0):g}" for t in types] + [p["requests"]])
            return 200, ("text/csv; charset=utf-8", "﻿" + buf.getvalue(),
                         f"time-off-report-{start}-to-{end}.csv")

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
                        "Working days", "Tentative", "International", "Backup", "Note", "Hand-off notes", "Notified"])
            for r in rows:
                d = row_to_dict(r)
                w.writerow([d["name"], d["email"], type_info(cfg, d["type"])["label"], d["start"], d["end"],
                            "yes" if d["half_start"] else "", "yes" if d["half_end"] else "",
                            f"{working_days(cfg, d):g}", "yes" if d["tentative"] else "",
                            "yes" if d["international"] else "", d["coverage"], d["note"], d["handoff"], "; ".join(d["notify"])])
            return 200, ("text/csv; charset=utf-8", "﻿" + buf.getvalue(), "time-off.csv")

        # ------------------------------------------------------------- admin only
        if action == "admin_settings" and method == "GET":
            admin()
            overridden = [r["key"][4:] for r in con.execute("SELECT key FROM settings WHERE key LIKE 'cfg.%'")]
            y = dt.date.today().year
            return 200, {"values": {k: cfg.get(k) for k in EDITABLE_KEYS},
                         "file": {k: file_cfg.get(k) for k in EDITABLE_KEYS},
                         "overridden": overridden, "preview": holiday_preview(cfg, [y, y + 1]),
                         "types": cfg.get("types"), "notifications_enabled": bool((cfg.get("notifications") or {}).get("enabled", True))}

        if action == "admin_settings" and method == "POST":
            admin()
            data = payload()
            changes = data.get("changes") or {}
            resets = data.get("reset") or []
            if not isinstance(changes, dict) or not isinstance(resets, list):
                raise ApiError(400, "Bad settings payload")
            for key in list(changes) + list(resets):
                if key not in EDITABLE_KEYS:
                    raise ApiError(400, f"'{key}' can't be changed here")
            cleaned = {k: validate_setting(k, v, cfg) for k, v in changes.items()}
            for k, v in cleaned.items():
                if v == cfg.get(k):
                    continue
                set_state(con, "cfg." + k, v, actor)
                audit(con, actor, "settings", "", f"Changed {k.replace('_', ' ')}", before=cfg.get(k), after=v)
            for k in resets:
                if con.execute("DELETE FROM settings WHERE key=?", ("cfg." + k,)).rowcount:
                    audit(con, actor, "settings", "", f"Reset {k.replace('_', ' ')} to config.json",
                          before=cfg.get(k), after=file_cfg.get(k))
            con.commit()
            return 200, {"ok": True}

        if action == "audit" and method == "GET":
            admin()
            limit = min(200, max(1, int(q.get("limit") or 50)))
            sql, args = "SELECT id, at, actor, action, request_id, summary FROM audit", []
            where = []
            if q.get("before"):
                where.append("id < ?")
                args.append(int(q["before"]))
            if q.get("q"):
                where.append("(lower(actor) LIKE ? OR lower(summary) LIKE ? OR action LIKE ?)")
                args += [f"%{q['q'].lower()}%"] * 3
            if where:
                sql += " WHERE " + " AND ".join(where)
            rows = [dict(r) for r in con.execute(sql + " ORDER BY id DESC LIMIT ?", args + [limit])]
            ids = {r["request_id"] for r in rows if r["request_id"]}
            who = {}
            if ids:
                marks = ",".join("?" * len(ids))
                for r in con.execute(f"SELECT id, name, deleted FROM requests WHERE id IN ({marks})", list(ids)):
                    who[r["id"]] = {"name": r["name"], "deleted": bool(r["deleted"])}
            for r in rows:
                r["request"] = who.get(r["request_id"])
            return 200, {"entries": rows, "more": len(rows) == limit}

        if action == "deleted" and method == "GET":
            admin()
            rows = con.execute("SELECT * FROM requests WHERE deleted=1 ORDER BY updated_at DESC LIMIT 100").fetchall()
            return 200, {"requests": [{**row_to_dict(r), "deleted_at": r["updated_at"]} for r in rows]}

        if action == "backups" and method == "GET":
            admin()
            return 200, {"backups": list_backups(cfg), "dir": backup_dir(cfg),
                         "last_daily": get_state(con, "job.backup", "")}

        if action == "backup_now" and method == "POST":
            admin()
            info = make_backup(cfg, con, manual=True)
            audit(con, actor, "backup", "", f"Made a backup: {info['name']}")
            con.commit()
            return 200, {"backup": info}

        if action == "backup_download" and method == "GET":
            admin()
            name = str(q.get("name") or "")
            if not BACKUP_RE.match(name):
                raise ApiError(400, "Bad backup name")
            path = os.path.join(backup_dir(cfg), name)
            if not os.path.isfile(path):
                raise ApiError(404, "No such backup")
            with open(path, "rb") as fh:
                return 200, ("application/vnd.sqlite3", fh.read(), name)
    finally:
        con.close()

    raise ApiError(404, f"Unknown action '{action}'")


STATUS_TEXT = {200: "OK", 201: "Created", 400: "Bad Request", 403: "Forbidden", 404: "Not Found",
               405: "Method Not Allowed", 409: "Conflict", 500: "Internal Server Error"}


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
            data = text if isinstance(text, bytes) else text.encode("utf-8")
            if not isinstance(text, bytes) and q.get("download") != "1":
                disp = "inline"
            elif isinstance(text, bytes):
                disp = "attachment"
            return status, base + [("Content-Type", ctype),
                                   ("Content-Disposition", f'{disp}; filename="{fname}"')], data
        payload = json.dumps(result, ensure_ascii=False).encode("utf-8")
        return status, base + [("Content-Type", "application/json; charset=utf-8")], payload
    except ApiError as exc:
        return exc.status, base + [("Content-Type", "application/json; charset=utf-8")], \
            json.dumps({"error": exc.message}).encode("utf-8")
    except Exception as exc:  # pragma: no cover - last-resort guard
        traceback.print_exc(file=sys.stderr)
        return 500, base + [("Content-Type", "application/json; charset=utf-8")], \
            json.dumps({"error": f"Server error: {type(exc).__name__}: {exc}"}).encode("utf-8")

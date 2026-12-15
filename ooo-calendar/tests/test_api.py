"""Backend tests. Run from the app folder:  python3 -m unittest discover tests"""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(APP, "api"))

import ooo_core  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["OOO_DATA_DIR"] = self.tmp
        with open(os.path.join(APP, "config", "config.json"), encoding="utf-8") as fh:
            cfg = json.load(fh)
        cfg["permissions"]["admins"] = ["boss@example.com"]
        cfg["email_domain"] = "example.com"
        self.cfg_path = os.path.join(self.tmp, "config.json")
        with open(self.cfg_path, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh)
        os.environ["OOO_CONFIG"] = self.cfg_path
        ooo_core._cfg_cache.clear()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        os.environ.pop("OOO_DATA_DIR", None)
        os.environ.pop("OOO_CONFIG", None)

    def call(self, action, method="GET", body=None, user="", env=None, **params):
        headers = {"X-Requested-With": "ooo"}
        if user:
            headers["X-OOO-User"] = user
        status, hdrs, payload = ooo_core.handle(method, {"action": action, **params},
                                                json.dumps(body).encode() if body is not None else b"",
                                                headers, env or {})
        ctype = dict(hdrs)["Content-Type"]
        return status, (json.loads(payload) if "json" in ctype else payload.decode())

    def make(self, user="ann@example.com", **over):
        body = {"name": "Ann Lee", "email": user, "type": "vacation", "start": "2026-12-21",
                "end": "2026-12-24", "notify": ["bob@example.com", "carl"], **over}
        return self.call("create", "POST", body, user=user)


class HolidayTests(Base):
    def test_nth_weekday(self):
        self.assertEqual(ooo_core.nth_weekday(2026, 11, 3, 4), dt.date(2026, 11, 26))  # Thanksgiving
        self.assertEqual(ooo_core.nth_weekday(2026, 5, 0, -1), dt.date(2026, 5, 25))   # Memorial Day

    def test_observed_and_cross_year(self):
        cfg = ooo_core.load_config()
        days = ooo_core.shaded_days(cfg, dt.date(2027, 12, 1), dt.date(2028, 1, 31))
        # Jan 1 2028 is a Saturday -> observed Fri Dec 31 2027
        self.assertIn("2027-12-31", days)
        self.assertIn("observed", days["2027-12-31"][0]["name"])
        # Christmas 2027 is a Saturday -> observed Friday Dec 24
        self.assertEqual(days["2027-12-24"][0]["kind"], "holiday")

    def test_easter(self):
        self.assertEqual(ooo_core.easter(2026), dt.date(2026, 4, 5))

    def test_biweekly_off_fridays(self):
        cfg = ooo_core.load_config()
        days = ooo_core.shaded_days(cfg, dt.date(2026, 1, 1), dt.date(2026, 1, 31))
        offs = sorted(d for d, tags in days.items() if any(t["kind"] == "offday" for t in tags))
        self.assertEqual(offs, ["2026-01-09", "2026-01-23"])

    def test_off_friday_skipped_on_holiday(self):
        cfg = ooo_core.load_config()
        # Day after Thanksgiving 2026 = Nov 27; anchor 2026-01-09 + 46 weeks = Nov 27 -> holiday wins
        days = ooo_core.shaded_days(cfg, dt.date(2026, 11, 27), dt.date(2026, 11, 27))
        self.assertEqual([t["kind"] for t in days["2026-11-27"]], ["holiday"])

    def test_working_days(self):
        cfg = ooo_core.load_config()
        # Mon Dec 21 - Fri Dec 25 2026: Christmas is a holiday, Dec 25 off -> 4 days
        self.assertEqual(ooo_core.working_days(cfg, {"start": "2026-12-21", "end": "2026-12-25"}), 4)
        self.assertEqual(ooo_core.working_days(cfg, {"start": "2026-12-21", "end": "2026-12-21", "half_start": True}), 0.5)


class ApiTests(Base):
    def test_bootstrap(self):
        s, d = self.call("bootstrap", user="ann@example.com")
        self.assertEqual(s, 200)
        self.assertEqual(d["identity"], "ann@example.com")
        self.assertFalse(d["is_admin"])
        self.assertIn("types", d["config"])
        self.assertNotIn("admins", json.dumps(d))

    def test_remote_user_wins(self):
        s, d = self.call("bootstrap", user="spoof@example.com", env={"REMOTE_USER": "CORP\\Boss"})
        self.assertEqual(d["identity"], "boss@example.com")
        self.assertEqual(d["identity_source"], "server")
        self.assertTrue(d["is_admin"])

    def test_create_list_and_remember(self):
        s, d = self.make()
        self.assertEqual(s, 201, d)
        self.assertEqual(d["request"]["notify"], ["bob@example.com", "carl@example.com"])
        self.assertTrue(d["notification"]["sent"])
        self.assertIn("ann@example.com", d["notification"]["recipients"])
        s, d = self.call("requests", **{"from": "2026-12-01", "to": "2026-12-31"})
        self.assertEqual(len(d["requests"]), 1)
        s, d = self.call("prefs", email="ann@example.com")
        self.assertEqual(d["last_notify"], ["bob@example.com", "carl@example.com"])
        s, d = self.call("contacts")
        self.assertIn("bob@example.com", [c["email"] for c in d["contacts"]])
        with open(os.path.join(self.tmp, "notifications.log"), encoding="utf-8") as fh:
            log = fh.read()
        self.assertIn("Ann Lee", log)
        self.assertIn("Subject: [OOO]", log)

    def test_validation(self):
        s, d = self.make(end="2026-12-01")
        self.assertEqual(s, 400)
        s, d = self.make(type="nope")
        self.assertEqual(s, 400)
        s, d = self.make(notify=["not an email!"])
        self.assertEqual(s, 400)
        s, d = self.call("create", "POST", {"name": "x"}, user="a@example.com")
        self.assertEqual(s, 400)

    def test_csrf_header_required(self):
        status, _, _ = ooo_core.handle("POST", {"action": "create"}, b"{}", {}, {})
        self.assertEqual(status, 403)

    def test_permissions(self):
        _, d = self.make()
        rid = d["request"]["id"]
        s, d = self.call("update", "POST", {"id": rid, "name": "Hacker", "email": "ann@example.com",
                                            "type": "sick", "start": "2026-12-21"}, user="eve@example.com")
        self.assertEqual(s, 403)
        s, d = self.call("update", "POST", {"id": rid, "name": "Ann Lee", "email": "ann@example.com",
                                            "type": "sick", "start": "2026-12-22", "send_email": False},
                         user="boss@example.com")
        self.assertEqual(s, 200, d)
        self.assertEqual(d["request"]["type"], "sick")
        self.assertEqual(d["notification"]["reason"], "skipped")
        s, d = self.call("delete", "POST", {"id": rid}, user="eve@example.com")
        self.assertEqual(s, 403)
        s, d = self.call("delete", "POST", {"id": rid}, user="ann@example.com")
        self.assertEqual(s, 200)
        _, d = self.call("requests", **{"from": "2026-12-01", "to": "2026-12-31"})
        self.assertEqual(d["requests"], [])

    def test_search_ics_csv(self):
        self.make(note="Skiing in Colorado")
        _, d = self.call("search", q="colorado")
        self.assertEqual(len(d["requests"]), 1)
        _, d = self.make(user="zed@example.com", name="Zed")
        s, ics = self.call("ics", id=d["request"]["id"])
        self.assertIn("BEGIN:VEVENT", ics)
        self.assertIn("DTSTART;VALUE=DATE:20261221", ics)
        self.assertIn("DTEND;VALUE=DATE:20261225", ics)
        s, ics = self.call("ics", email="ann@example.com", **{"from": "2026-01-01", "to": "2026-12-31"})
        self.assertEqual(ics.count("BEGIN:VEVENT"), 1)
        s, text = self.call("csv", **{"from": "2026-01-01", "to": "2026-12-31"})
        self.assertIn("Skiing in Colorado", text)
        self.assertIn("Working days", text)

    def test_hook_failure_does_not_lose_request(self):
        import notify_hook
        orig = notify_hook.send_notification

        def boom(**kw):
            raise RuntimeError("SMTP down")
        notify_hook.send_notification = boom
        try:
            s, d = self.make()
        finally:
            notify_hook.send_notification = orig
        self.assertEqual(s, 201)
        self.assertFalse(d["notification"]["sent"])
        self.assertIn("SMTP down", d["notification"]["error"])

    def test_email_content(self):
        cfg = ooo_core.load_config()
        req = {"name": "Ann <b>", "email": "a@x.com", "type": "vacation", "start": "2026-12-21",
               "end": "2026-12-24", "note": "<script>", "coverage": "Bob", "half_end": True}
        subj, text, html_body = ooo_core.build_email(cfg, "created", req)
        self.assertIn("Vacation", subj)
        self.assertIn("3.5 working days", text)
        self.assertNotIn("<script>", html_body)
        self.assertIn("&lt;script&gt;", html_body)


class CgiTests(Base):
    def test_cgi_roundtrip(self):
        env = dict(os.environ, REQUEST_METHOD="GET", QUERY_STRING="action=bootstrap")
        out = subprocess.run([sys.executable, os.path.join(APP, "api", "ooo.cgi")], env=env,
                             capture_output=True, check=True).stdout
        head, _, body = out.partition(b"\r\n\r\n")
        self.assertIn(b"Status: 200 OK", head)
        self.assertIn("config", json.loads(body))

    def test_cgi_post(self):
        body = json.dumps({"name": "Cy", "email": "cy@example.com", "type": "sick", "start": "2026-03-02"}).encode()
        env = dict(os.environ, REQUEST_METHOD="POST", QUERY_STRING="action=create", CONTENT_LENGTH=str(len(body)),
                   HTTP_X_REQUESTED_WITH="ooo", HTTP_X_OOO_USER="cy@example.com", CONTENT_TYPE="application/json")
        out = subprocess.run([sys.executable, os.path.join(APP, "api", "ooo.cgi")], env=env, input=body,
                             capture_output=True, check=True).stdout
        self.assertIn(b"Status: 201", out)


if __name__ == "__main__":
    unittest.main()


class NewFeatureBase(Base):
    def patch_cfg(self, **over):
        with open(self.cfg_path, encoding="utf-8") as fh:
            cfg = json.load(fh)
        for k, v in over.items():
            if k == "permissions":
                cfg["permissions"].update(v)
            else:
                cfg[k] = v
        with open(self.cfg_path, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh)
        ooo_core._cfg_cache.clear()

    def capture(self):
        import notify_hook
        sent = []
        orig = notify_hook.send_notification
        notify_hook.send_notification = lambda **kw: sent.append(kw)
        self.addCleanup(setattr, notify_hook, "send_notification", orig)
        return sent


class BlackoutTests(NewFeatureBase):
    def setUp(self):
        super().setUp()
        self.patch_cfg(blackouts=[
            {"name": "Freeze", "start": "2027-03-01", "end": "2027-03-05", "mode": "block"},
            {"name": "Quarter end", "start": "2027-03-29", "end": "2027-03-31", "mode": "warn"}])

    def test_block_rejects_and_admin_overrides(self):
        s, d = self.make(start="2027-03-04", end="2027-03-08")
        self.assertEqual(s, 400)
        self.assertIn("Freeze", d["error"])
        s, _ = self.make(user="boss@example.com", start="2027-03-04", end="2027-03-08")
        self.assertEqual(s, 201)

    def test_exempt_and_warn(self):
        self.assertEqual(self.make(type="sick", start="2027-03-02", end="2027-03-02")[0], 201)
        self.assertEqual(self.make(start="2027-03-30", end="2027-03-30")[0], 201)

    def test_update_into_block_rejected(self):
        s, d = self.make(start="2027-02-15", end="2027-02-16")
        rid = d["request"]["id"]
        body = {**d["request"], "start": "2027-03-03", "end": "2027-03-03"}
        s, d = self.call("update", "POST", body, user="ann@example.com")
        self.assertEqual(s, 400)

    def test_calendar_tags(self):
        s, d = self.call("calendar", user="ann@example.com", start="2027-03-01", end="2027-03-31")
        self.assertEqual(s, 200)
        tags = [t for t in d["days"].get("2027-03-02", []) if t["kind"] == "blackout"]
        self.assertEqual(tags[0]["mode"], "block")


class RepeatTests(NewFeatureBase):
    def test_weekly_series_and_series_delete(self):
        sent = self.capture()
        s, d = self.make(start="2027-02-01", end="2027-02-01", repeat={"every_weeks": 1, "until": "2027-03-01"})
        self.assertEqual(s, 201)
        starts = [r["start"] for r in d["requests"]]
        self.assertEqual(starts[0], "2027-02-01")
        self.assertTrue(all(r["series_id"] == d["request"]["series_id"] for r in d["requests"]))
        self.assertGreaterEqual(len(starts), 4)
        self.assertEqual(len(sent), 1)  # one email for the whole series
        self.assertIn("times until", sent[0]["body_text"])
        third = d["requests"][2]["id"]
        s, d2 = self.call("delete", "POST", {"id": third, "series": True, "send_email": False}, user="ann@example.com")
        self.assertEqual(s, 200)
        self.assertEqual(len(d2["deleted_ids"]), len(starts) - 2)
        _, lst = self.call("requests", user="ann@example.com", start="2027-01-01", end="2027-12-31")
        self.assertEqual(len(lst["requests"]), 2)

    def test_bad_repeats(self):
        self.assertEqual(self.make(start="2027-02-01", end="2027-02-09",
                                   repeat={"every_weeks": 1, "until": "2027-03-01"})[0], 400)
        self.assertEqual(self.make(start="2027-02-01", end="2027-02-01",
                                   repeat={"every_weeks": 9, "until": "2027-03-01"})[0], 400)
        self.assertEqual(self.make(start="2027-02-01", end="2027-02-01",
                                   repeat={"every_weeks": 1, "until": "2026-03-01"})[0], 400)


class UndoAndHistoryTests(NewFeatureBase):
    def test_delete_restore_history(self):
        _, d = self.make(handoff="Deploys: ask Bob")
        rid = d["request"]["id"]
        self.assertEqual(d["request"]["handoff"], "Deploys: ask Bob")
        self.call("update", "POST", {**d["request"], "end": "2026-12-28"}, user="ann@example.com")
        self.call("delete", "POST", {"id": rid, "send_email": False}, user="ann@example.com")
        s, _ = self.call("restore", "POST", {"ids": [rid]}, user="eve@example.com")
        self.assertEqual(s, 403)
        s, r = self.call("restore", "POST", {"ids": [rid]}, user="ann@example.com")
        self.assertEqual(s, 200)
        self.assertEqual(r["requests"][0]["id"], rid)
        self.assertEqual(self.call("restore", "POST", {"ids": [rid]}, user="ann@example.com")[0], 404)
        _, h = self.call("history", user="ann@example.com", id=rid)
        self.assertEqual([x["action"] for x in h["history"]], ["created", "updated", "cancelled", "restored"])
        self.assertIn("Dec 28", h["history"][1]["summary"])

    def test_restore_email(self):
        _, d = self.make()
        self.call("delete", "POST", {"id": d["request"]["id"], "send_email": False}, user="ann@example.com")
        sent = self.capture()
        self.call("restore", "POST", {"ids": [d["request"]["id"]], "send_email": True}, user="ann@example.com")
        self.assertEqual(sent[0]["event"], "restored")
        self.assertIn("Back on", sent[0]["subject"])


class AdminTests(NewFeatureBase):
    def test_browser_mode_needs_key(self):
        s, d = self.call("admin_settings", user="boss@example.com")
        self.assertEqual(s, 403)
        self.patch_cfg(permissions={"admin_key": "sekret"})
        self.assertEqual(self.call("admin_settings", user="boss@example.com")[0], 403)
        self.assertEqual(self.call("admin_settings", user="ann@example.com")[0], 403)
        s, _ = self.call_key("admin_settings", "boss@example.com", "wrong")
        self.assertEqual(s, 403)
        s, d = self.call_key("admin_settings", "boss@example.com", "sekret")
        self.assertEqual(s, 200)
        self.assertIn("holidays", d["values"])
        _, b = self.call("bootstrap", user="boss@example.com")
        self.assertNotIn("sekret", json.dumps(b))

    def test_non_admin_with_key_refused(self):
        self.patch_cfg(permissions={"admin_key": "sekret"})
        self.assertEqual(self.call_key("admin_settings", "ann@example.com", "sekret")[0], 403)

    def test_server_mode_and_settings(self):
        env = {"REMOTE_USER": "boss"}
        body = {"changes": {"org_name": "Rocket Team", "blackouts": [
            {"name": "Freeze", "start": "2027-05-03", "end": "2027-05-04", "mode": "block"}]}}
        s, _ = self.call("admin_settings", "POST", body, env=env)
        self.assertEqual(s, 200)
        _, b = self.call("bootstrap", user="ann@example.com")
        self.assertEqual(b["config"]["org_name"], "Rocket Team")
        self.assertEqual(self.make(start="2027-05-03", end="2027-05-03")[0], 400)
        s, d = self.call("admin_settings", "POST", {"changes": {"holidays": [{"name": "X", "rule": "fixed",
                                                                             "month": 2, "day": 31}]}}, env=env)
        self.assertEqual(s, 400)
        self.assertEqual(self.call("admin_settings", "POST", {"changes": {"admin_key": "x"}}, env=env)[0], 400)
        self.call("admin_settings", "POST", {"reset": ["org_name"]}, env=env)
        _, b = self.call("bootstrap", user="ann@example.com")
        self.assertNotEqual(b["config"]["org_name"], "Rocket Team")
        _, log = self.call("audit", env=env)
        self.assertEqual([e["action"] for e in log["entries"]][:3], ["settings", "settings", "settings"])

    def test_deleted_list(self):
        _, d = self.make()
        self.call("delete", "POST", {"id": d["request"]["id"], "send_email": False}, user="ann@example.com")
        _, lst = self.call("deleted", env={"REMOTE_USER": "boss"})
        self.assertEqual(lst["requests"][0]["id"], d["request"]["id"])

    def call_key(self, action, user, key):
        headers = {"X-Requested-With": "ooo", "X-OOO-User": user, "X-OOO-Admin-Key": key}
        s, _, p = ooo_core.handle("GET", {"action": action}, b"", headers, {})
        return s, json.loads(p)


class ReportTests(NewFeatureBase):
    def test_report(self):
        self.make()  # Dec 21-24, 2026
        self.make(user="bob@example.com", name="Bob Ray", type="sick", start="2026-12-07", end="2026-12-07")
        s, d = self.call("report", user="ann@example.com", start="2026-12-01", end="2026-12-31")
        self.assertEqual(s, 200)
        people = {p["email"]: p for p in d["people"]}
        self.assertGreater(people["ann@example.com"]["total"], 0)
        self.assertEqual(people["bob@example.com"]["total"], 1)
        s, csv = self.call("report_csv", user="ann@example.com", start="2026-12-01", end="2026-12-31")
        self.assertEqual(s, 200)
        self.assertIn("Bob Ray", csv)

    def test_reports_admin_only(self):
        self.patch_cfg(permissions={"reports_admin_only": True})
        self.assertEqual(self.call("report", user="ann@example.com")[0], 403)
        self.assertEqual(self.call("report", env={"REMOTE_USER": "boss"})[0], 200)


class BackupTests(NewFeatureBase):
    def test_backup_list_download(self):
        self.make()
        env = {"REMOTE_USER": "boss"}
        s, d = self.call("backup_now", "POST", {}, env=env)
        self.assertEqual(s, 200)
        name = d["backup"]["name"]
        _, lst = self.call("backups", env=env)
        self.assertEqual(lst["backups"][0]["name"], name)
        hdr = {"X-Requested-With": "ooo"}
        s, h, payload = ooo_core.handle("GET", {"action": "backup_download", "name": name}, b"", hdr, env)
        self.assertEqual(s, 200)
        self.assertTrue(payload.startswith(b"SQLite format 3"))
        s, _, _ = ooo_core.handle("GET", {"action": "backup_download", "name": "../ooo.sqlite3"}, b"", hdr, env)
        self.assertEqual(s, 400)
        self.assertEqual(self.call("backups", user="ann@example.com")[0], 403)

    def test_prune(self):
        self.patch_cfg(backups={"enabled": True, "keep": 2})
        cfg = ooo_core.load_config()
        d = ooo_core.backup_dir(cfg)
        for day in ("2026-01-01", "2026-01-02", "2026-01-03"):
            open(os.path.join(d, f"ooo-{day}.sqlite3"), "wb").close()
        ooo_core.make_backup(cfg)
        self.assertEqual(len(ooo_core.list_backups(cfg)), 2)


class MigrationTests(NewFeatureBase):
    def test_old_database_upgrades(self):
        import sqlite3
        path = os.path.join(self.tmp, "ooo.sqlite3")
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE requests (id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL, "
                    "type TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL, half_start INTEGER NOT NULL DEFAULT 0, "
                    "half_end INTEGER NOT NULL DEFAULT 0, tentative INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '', "
                    "coverage TEXT NOT NULL DEFAULT '', notify TEXT NOT NULL DEFAULT '[]', created_by TEXT NOT NULL DEFAULT '', "
                    "created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted INTEGER NOT NULL DEFAULT 0)")
        con.execute("INSERT INTO requests(id,name,email,type,start,end,created_at,updated_at) "
                    "VALUES('old1','Old Timer','old@example.com','vacation','2026-12-21','2026-12-22','x','x')")
        con.commit()
        con.close()
        s, d = self.call("requests", user="ann@example.com", start="2026-12-01", end="2026-12-31")
        self.assertEqual(s, 200)
        self.assertEqual(d["requests"][0]["handoff"], "")


class ScheduledTests(NewFeatureBase):
    def run_job(self, *args):
        import scheduled
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = scheduled.main(list(args))
        return code, buf.getvalue()

    def test_reminder_once(self):
        self.make(start="2026-12-21", end="2026-12-24", handoff="Ask Bob about deploys", coverage="Bob")
        sent = self.capture()
        code, out = self.run_job("reminders", "--date", "2026-12-18")  # Friday -> Monday start
        self.assertEqual(code, 0)
        reminders = [s for s in sent if s["event"] == "reminder"]
        self.assertEqual(len(reminders), 1)
        self.assertEqual(reminders[0]["recipients"], ["ann@example.com"])
        self.assertIn("Ask Bob about deploys", reminders[0]["body_text"])
        self.run_job("reminders", "--date", "2026-12-18")
        self.assertEqual(len([s for s in sent if s["event"] == "reminder"]), 1)

    def test_digest(self):
        self.make()
        sent = self.capture()
        _, out = self.run_job("digest", "--date", "2026-12-21", "--to", "team@example.com")
        self.assertEqual(sent[0]["event"], "digest")
        self.assertEqual(sent[0]["recipients"], ["team@example.com"])
        self.assertIn("Ann Lee", sent[0]["body_text"])
        # daily: digest off by default, backup made once
        sent.clear()
        self.run_job("daily", "--date", "2026-12-21")
        self.assertFalse([s for s in sent if s["event"] == "digest"])
        cfg = ooo_core.load_config()
        self.assertEqual(len(ooo_core.list_backups(cfg)), 1)

    def test_dry_run_sends_nothing(self):
        self.make()
        sent = self.capture()
        _, out = self.run_job("digest", "--dry-run", "--date", "2026-12-21", "--to", "team@example.com")
        self.assertEqual(sent, [])
        self.assertIn("[dry run]", out)


class InternationalTests(NewFeatureBase):
    def test_flag_saved_emailed_and_exported(self):
        sent = self.capture()
        s, d = self.make(international=True)
        self.assertEqual(s, 201)
        self.assertTrue(d["request"]["international"])
        mail = sent[0]
        self.assertIn("Travel: International travel", mail["body_text"])
        self.assertIn("intranet.example.com/travel/international", mail["body_text"])
        self.assertIn("extra approval needed", mail["body_html"])
        self.assertIn("International travel", mail["ics"].replace("\r\n ", ""))
        _, csv = self.call("csv", user="ann@example.com", start="2026-12-01", end="2026-12-31")
        self.assertIn("International", csv.splitlines()[0])
        _, found = self.call("search", user="ann@example.com", q="internat")
        self.assertEqual(len(found["requests"]), 1)
        rid = d["request"]["id"]
        self.call("update", "POST", {**d["request"], "international": False, "send_email": False}, user="ann@example.com")
        _, h = self.call("history", user="ann@example.com", id=rid)
        self.assertIn("No longer international", h["history"][-1]["summary"])

    def test_plain_request_has_no_callout(self):
        sent = self.capture()
        self.make()
        self.assertNotIn("extra approval", sent[0]["body_text"])

    def test_public_config_and_admin(self):
        _, b = self.call("bootstrap", user="ann@example.com")
        self.assertTrue(b["config"]["international"]["enabled"])
        env = {"REMOTE_USER": "boss"}
        bad = {"changes": {"international": {"enabled": True, "link_url": "javascript:alert(1)"}}}
        self.assertEqual(self.call("admin_settings", "POST", bad, env=env)[0], 400)
        good = {"changes": {"international": {"enabled": True, "label": "Going abroad?", "help": "See HR.",
                                              "link_url": "https://hr.example.com/abroad", "link_text": "HR form",
                                              "types": ["vacation", "nope"]}}}
        self.assertEqual(self.call("admin_settings", "POST", good, env=env)[0], 200)
        _, b = self.call("bootstrap", user="ann@example.com")
        intl = b["config"]["international"]
        self.assertEqual((intl["label"], intl["link_url"], intl["types"]), ("Going abroad?", "https://hr.example.com/abroad", ["vacation"]))

    def test_groups_config_cleaned(self):
        self.patch_cfg(email_domain="example.com", groups={"source": "javascript:x", "list": [
            {"id": "gnc", "name": "GNC", "kind": "functional", "members": ["Ann", "bob@example.com", {"username": "cy"}]},
            {"id": "falcon", "name": "Program Falcon", "kind": "program", "members": ["ann@example.com"]},
            {"id": "x", "kind": "weird"}, {"name": "no id"}]})
        _, b = self.call("bootstrap", user="ann@example.com")
        g = b["config"]["groups"]
        self.assertEqual(g["source"], "")
        self.assertEqual([x["id"] for x in g["list"]], ["gnc", "falcon", "x"])
        self.assertEqual(g["list"][0]["members"], ["ann@example.com", "bob@example.com", "cy@example.com"])
        self.assertEqual(g["list"][2]["kind"], "group")

    def test_unsafe_url_in_config_file_dropped(self):
        self.patch_cfg(international={"enabled": True, "link_url": "javascript:alert(1)"})
        _, b = self.call("bootstrap", user="ann@example.com")
        self.assertEqual(b["config"]["international"]["link_url"], "")

    def test_reminder_mentions_approval(self):
        self.make(international=True)
        sent = self.capture()
        import scheduled, io
        from contextlib import redirect_stdout
        with redirect_stdout(io.StringIO()):
            scheduled.main(["reminders", "--date", "2026-12-18"])
        self.assertIn("make sure your extra approval is done", sent[0]["body_text"])

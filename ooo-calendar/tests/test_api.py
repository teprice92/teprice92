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

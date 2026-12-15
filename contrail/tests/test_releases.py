"""End-to-end release flow against a mocked GitLab: tag -> compare -> AI summary -> approve -> GitLab + alerts."""

import json
import re

import httpx
import pytest
from conftest import user
from contrail import db
from contrail.db import Entry, Release
from contrail.gitlab import GitLab
from contrail.jobs import run_one
from contrail.llm import FakeLLM, set_llm
from sqlalchemy import select


class FakeGitLab:
    """Just enough GitLab REST v4 to exercise the release pipeline."""

    def __init__(self):
        self.calls: list[tuple[str, str]] = []
        self.releases: dict[str, dict] = {}
        self.issues: list[dict] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v4")
        self.calls.append((request.method, path))
        if re.fullmatch(r"/projects/(7|loads%2Faero-loads-lib)", request.url.raw_path.decode().split("?")[0].removeprefix("/api/v4")):
            return httpx.Response(200, json={"id": 7, "path_with_namespace": "loads/aero-loads-lib", "default_branch": "main",
                                             "web_url": "https://gitlab.test/loads/aero-loads-lib"})
        if path == "/projects/7/repository/tags":
            return httpx.Response(200, json=[{"name": n, "commit": {"created_at": "2026-12-10T10:00:00Z"}}
                                             for n in ("v3.0.0", "v2.4.1", "v2.4.0", "v3.0.0-rc1", "nightly")])
        if path == "/projects/7/repository/compare":
            assert request.url.params["from"] == "v2.4.1" and request.url.params["to"] == "v3.0.0"
            return httpx.Response(200, json={
                "commits": [{"id": "c1", "title": "Report moments in N-m", "created_at": "2026-12-01T00:00:00Z"},
                            {"id": "c2", "title": "Add hinge moments", "created_at": "2026-12-02T00:00:00Z"}],
                "diffs": [{"new_path": "aero_loads/moments.py", "old_path": "aero_loads/moments.py",
                           "diff": "-    return m * IN_LBF_PER_NM  # in-lb\n+    return m  # N-m\n"},
                          {"new_path": "tests/test_m.py", "old_path": "tests/test_m.py", "diff": "+assert True\n"}]})
        if path == "/projects/7/merge_requests":
            return httpx.Response(200, json=[
                {"iid": 12, "title": "Switch moments to SI", "merge_commit_sha": "c1", "description": "Default units now N-m",
                 "author": {"name": "Avery"}, "labels": ["breaking"]},
                {"iid": 9, "title": "Old unrelated MR", "merge_commit_sha": "zzz"}])
        if path == "/projects/7/releases/v3.0.0" and request.method == "GET":
            r = self.releases.get("v3.0.0")
            return httpx.Response(200, json=r) if r else httpx.Response(404, json={"message": "404"})
        if path == "/projects/7/releases" and request.method == "POST":
            body = json.loads(request.content)
            self.releases[body["tag_name"]] = body
            return httpx.Response(201, json=body)
        if path.startswith("/projects/") and path.endswith("/issues"):
            self.issues.append(json.loads(request.content))
            return httpx.Response(201, json={"web_url": "https://gitlab.test/i/1"})
        return httpx.Response(404, json={"message": f"unmocked {path}"})


@pytest.fixture
def gitlab(monkeypatch):
    fake = FakeGitLab()
    gl = GitLab("https://gitlab.test", "tok", transport=httpx.MockTransport(fake.handler))
    monkeypatch.setattr(GitLab, "from_settings", classmethod(lambda cls, s=None: gl))
    return fake


def scripted_llm():
    def respond(task, system, user_msg):
        if task == "release_notes":
            assert "v2.4.1" in user_msg and "Switch moments to SI" in user_msg
            assert "Old unrelated MR" not in user_msg          # only MRs in this release
            assert "units/frames" in user_msg                  # heuristics told the model
            assert "UNITS AND FRAMES" in system
            return {"headline": "Moments in N-m by default", "whats_new": ["Hinge moments"],
                    "breaking_changes": [{"change": "compute_moments() returns N-m", "who_is_affected": "callers",
                                          "action": "pass units='in-lbf'"}],
                    "fixes": [], "upgrade_notes": [], "units_or_frames_changed": True, "risk": "low", "risk_reason": "x"}
        return None
    return FakeLLM(respond)


def test_tag_to_published_release(client, seeded, gitlab, monkeypatch):
    set_llm(scripted_llm())
    sent = []
    monkeypatch.setattr("contrail.notify.send_email", lambda to, subject, text, html=None, **kw: sent.append((sorted(to), subject)) or True)
    with db.session_scope() as s:
        e = s.get(Entry, "aero-loads-lib")
        e.gitlab_project_id = 7
        e.owner_username = "apatel@example.com"
        s.query(Release).delete()   # drop the demo release

    ev = {"object_kind": "tag_push", "ref": "refs/tags/v3.0.0", "after": "abc", "project_id": 7,
          "project": {"id": 7, "path_with_namespace": "loads/aero-loads-lib"}}
    assert client.post("/api/v1/webhooks/gitlab", json=ev, headers={"X-Gitlab-Token": "s3cret"}).status_code == 202
    while run_one():
        pass

    with db.session_scope() as s:
        rel = s.scalars(select(Release)).one()
        assert rel.status == "draft" and rel.previous_tag == "v2.4.1"
        assert rel.risk == "high", "units change forces high risk even if the model said low"
        assert rel.units_flag and rel.breaking
        assert rel.stats["merge_requests"] == 1 and rel.stats["bump"] == "major"
        rid = rel.id
    # the owner was asked to approve
    assert any("Approve release notes" in subj for _, subj in sent)

    # someone who doesn't own it can't approve
    assert client.post(f"/api/v1/releases/{rid}/approve", headers=user("jsmith@example.com"), json={}).status_code in (403, 404)
    # the owner approves with an edit
    r = client.post(f"/api/v1/releases/{rid}/approve", headers=user("apatel@example.com"),
                    json={"notes_md": "Edited by Avery\n<!-- generated-by: contrail -->"})
    out = r.json()
    assert r.status_code == 200 and out["gitlab_updated"] is True
    assert gitlab.releases["v3.0.0"]["description"].startswith("Edited by Avery")
    # dependents (wing-sizing depends on it; demo users use it) are alerted about the breaking change
    assert any("UNITS/FRAMES CHANGED" in subj for _, subj in sent)
    breaking_mail = next(to for to, subj in sent if "UNITS/FRAMES" in subj)
    assert "mgarcia@example.com" in breaking_mail
    e = client.get("/api/v1/entries/aero-loads-lib").json()
    assert e["latest_release"]["tag"] == "v3.0.0" and e["latest_release"]["breaking"] is True


def test_existing_human_notes_are_kept(gitlab):
    gitlab.releases["v3.0.0"] = {"tag_name": "v3.0.0", "description": "Hand-written notes"}
    gl = GitLab.from_settings()
    puts = []
    orig = gitlab.handler

    def handler(req):
        if req.method == "PUT":
            puts.append(json.loads(req.content)["description"])
            return httpx.Response(200, json={})
        return orig(req)

    gl.http = httpx.Client(transport=httpx.MockTransport(handler))
    gl.upsert_release_notes(7, "v3.0.0", "AI notes")
    assert puts[0].startswith("Hand-written notes") and puts[0].endswith("AI notes")


def test_failed_summary_marks_release_failed(client, gitlab):
    def boom(task, system, user_msg):
        raise RuntimeError("model unavailable")
    set_llm(FakeLLM(boom))
    from contrail.jobs import enqueue
    with db.session_scope() as s:
        job = enqueue(s, "release", {"project": 7, "project_path": "loads/aero-loads-lib", "tag": "v3.0.0"}, max_attempts=1)
        jid = job.id
    run_one()
    with db.session_scope() as s:
        assert s.get(db.Job, jid).status == "failed"
        rel = s.scalars(select(Release)).first()
        assert rel is not None and rel.status == "failed"

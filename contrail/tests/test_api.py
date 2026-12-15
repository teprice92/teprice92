"""API tests: identity, permissions, entries, AI drafting, webhooks, API keys."""

import hashlib
import hmac
import json

from conftest import user
from contrail import db
from contrail.db import Job, WebhookSubscription
from contrail.jobs import run_one
from sqlalchemy import select

OWNER = user("apatel@example.com")
OTHER = user("jsmith@example.com")


def test_health_and_openapi(client):
    assert client.get("/api/v1/health").json()["ok"] is True
    paths = client.get("/api/openapi.json").json()["paths"]
    assert "/api/v1/entries" in paths and "/api/v1/webhooks/gitlab" in paths


def test_writes_need_identity_and_csrf_header(client):
    assert client.post("/api/v1/entries", json={"name": "x"}).status_code == 403  # no X-Requested-With
    assert client.post("/api/v1/entries", json={"name": "x"}, headers={"X-Requested-With": "t"}).status_code == 401
    assert client.post("/api/v1/entries", json={"name": "x"}, headers=OWNER).status_code == 201


def test_proxy_user_header_only_trusted_from_proxy(client, monkeypatch):
    from contrail.settings import get_settings
    r = client.get("/api/v1/me", headers={"X-Remote-User": "CORP\\Admin"})
    assert r.json()["username"] == "admin@example.com" and r.json()["is_admin"] is True
    monkeypatch.setattr(get_settings(), "trusted_proxies", ["10.9.9.9"])
    assert client.get("/api/v1/me", headers={"X-Remote-User": "admin"}).json()["username"] == ""


def test_browser_identity_never_grants_admin(client):
    me = client.get("/api/v1/me", headers=user("admin@example.com")).json()
    assert me["username"] == "admin@example.com" and me["is_admin"] is False


def test_entry_lifecycle_and_ownership(client):
    r = client.post("/api/v1/entries", headers=OWNER, json={
        "name": "Mesh QC", "summary": "Checks meshes", "tags": {"discipline": ["CFD"], "type": "script", "maturity": "team-use"}})
    e = r.json()
    assert e["status"] == "draft" and e["tags"]["discipline"] == ["cfd"] and e["owner_username"] == "apatel@example.com"
    # drafts are invisible to others
    assert client.get(f"/api/v1/entries/{e['id']}", headers=OTHER).status_code == 404
    assert client.get("/api/v1/entries?status=draft", headers=OTHER).json()["total"] == 0
    # others can't edit
    assert client.patch(f"/api/v1/entries/{e['id']}", headers=OTHER, json={"summary": "hijack"}).status_code == 404
    assert client.post(f"/api/v1/entries/{e['id']}/publish", headers=OWNER).json()["status"] == "published"
    assert client.patch(f"/api/v1/entries/{e['id']}", headers=OTHER, json={"summary": "hijack"}).status_code == 403
    assert client.patch(f"/api/v1/entries/{e['id']}", headers=OWNER, json={"summary": "Better"}).json()["summary"] == "Better"
    # usage counts and dependents
    client.post(f"/api/v1/entries/{e['id']}/usage", headers=OTHER, json={"team": "Aero"})
    assert client.get(f"/api/v1/entries/{e['id']}").json()["usage_count"] == 1
    assert client.get(f"/api/v1/entries/{e['id']}/dependents").json()["users"][0]["username"] == "jsmith@example.com"
    # published entries can't be hard-deleted
    assert client.delete(f"/api/v1/entries/{e['id']}", headers=OWNER).status_code == 409


def test_publish_requires_summary_and_tags(client):
    e = client.post("/api/v1/entries", headers=OWNER, json={"name": "Bare"}).json()
    r = client.post(f"/api/v1/entries/{e['id']}/publish", headers=OWNER)
    assert r.status_code == 400


def test_ai_draft_from_text_marks_provenance_and_finds_similar(client, seeded):
    r = client.post("/api/v1/ai/draft", headers=OWNER, json={"text": "a converter for wind tunnel CSV exports", "save": True})
    body = r.json()
    assert r.status_code == 200 and body["entry_id"]
    e = client.get(f"/api/v1/entries/{body['entry_id']}", headers=OWNER).json()
    assert e["ai"]["drafted"] is True and e["ai"]["confirmed_by"] is None
    client.patch(f"/api/v1/entries/{e['id']}", headers=OWNER, json={"summary": "Mine now", "tags": {"type": "tool", "maturity": "team-use"}})
    e = client.post(f"/api/v1/entries/{e['id']}/publish", headers=OWNER).json()
    assert e["ai"]["confirmed_by"] == "apatel@example.com"
    assert "summary" not in e["ai"]["fields"]  # a person rewrote it


def test_ask_returns_matches(client, seeded):
    r = client.post("/api/v1/ai/ask", headers=OTHER, json={"question": "integrate pressures into loads"})
    assert r.json()["entries"][0]["id"] == "aero-loads-lib"


def test_gitlab_webhook_auth_and_queueing(client):
    ev = {"object_kind": "tag_push", "ref": "refs/tags/v1.2.0", "after": "abc123", "project_id": 7,
          "project": {"id": 7, "path_with_namespace": "loads/aero-loads-lib"}}
    assert client.post("/api/v1/webhooks/gitlab", json=ev).status_code == 401
    assert client.post("/api/v1/webhooks/gitlab", json=ev, headers={"X-Gitlab-Token": "nope"}).status_code == 401
    r = client.post("/api/v1/webhooks/gitlab", json=ev, headers={"X-Gitlab-Token": "s3cret"})
    assert r.status_code == 202 and r.json()["tag"] == "v1.2.0"
    # duplicate deliveries don't double-queue
    client.post("/api/v1/webhooks/gitlab", json=ev, headers={"X-Gitlab-Token": "s3cret"})
    with db.session_scope() as s:
        assert len(s.scalars(select(Job).where(Job.kind == "release")).all()) == 1
    junk = dict(ev, ref="refs/tags/nightly-test")
    assert "ignored" in client.post("/api/v1/webhooks/gitlab", json=junk, headers={"X-Gitlab-Token": "s3cret"}).json()
    deleted = dict(ev, after="0000000000000000000000000000000000000000")
    assert "ignored" in client.post("/api/v1/webhooks/gitlab", json=deleted, headers={"X-Gitlab-Token": "s3cret"}).json()


def test_api_keys_scopes_and_revocation(client):
    admin = {"X-Remote-User": "admin", "X-Requested-With": "t"}
    created = client.post("/api/v1/admin/api-keys", headers=admin, json={"name": "portal", "scopes": ["read", "write"]}).json()
    key = created["key"]
    assert key.startswith("ct_")
    h = {"Authorization": f"Bearer {key}"}
    assert client.get("/api/v1/me", headers=h).json()["username"] == "api:portal"
    # API-key writes don't need the CSRF header
    assert client.post("/api/v1/entries", headers=h, json={"name": "From a tool"}).status_code == 201
    assert client.get("/api/v1/admin/jobs", headers=h).status_code == 403  # no admin scope
    assert client.post("/api/v1/admin/api-keys", headers=OWNER, json={"name": "x"}).status_code == 403
    client.delete(f"/api/v1/admin/api-keys/{created['id']}", headers=admin)
    assert client.get("/api/v1/me", headers=h).status_code == 401


def test_outbound_webhooks_are_signed(client, monkeypatch):
    admin = {"X-Remote-User": "admin", "X-Requested-With": "t"}
    hook = client.post("/api/v1/webhooks", headers=admin, json={"name": "bot", "url": "https://bot.test/hook",
                                                                "events": ["entry.published"]}).json()
    sent = []

    class Resp:
        status_code = 200

    def fake_post(url, content, headers, **kw):
        sent.append((url, content, headers))
        return Resp()

    monkeypatch.setattr("contrail.notify.httpx.post", fake_post)
    client.post("/api/v1/entries", headers=OWNER, json={"name": "Thing", "summary": "Does it", "publish": True,
                                                        "tags": {"type": "tool", "maturity": "team-use"}})
    while run_one():
        pass
    assert len(sent) == 1
    url, body, headers = sent[0]
    assert headers["X-Contrail-Event"] == "entry.published"
    expected = "sha256=" + hmac.new(hook["secret"].encode(), body, hashlib.sha256).hexdigest()
    assert headers["X-Contrail-Signature"] == expected
    assert json.loads(body)["data"]["name"] == "Thing"
    with db.session_scope() as s:
        assert s.get(WebhookSubscription, hook["id"]).failures == 0


def test_follows_and_digest(client, seeded):
    r = client.put("/api/v1/me/follows", headers=OTHER, json={"tags": ["discipline:aero", "topics:nonsense"]})
    assert r.json()["tags"] == ["discipline:aerodynamics"]
    preview = client.get("/api/v1/me/digest-preview?days=30", headers=OTHER).json()
    assert any(i["title"].startswith("Wind tunnel CSV converter") for i in preview["items"])


def test_links_launch_and_validation(client):
    body = {"name": "Mesh viewer", "links": {"Launch": "https://tools.example.com/mesh", "repo": "https://gitlab.example.com/x",
                                             "Teams channel": "https://teams.example.com/c/1", "empty": ""}}
    r = client.post("/api/v1/entries", headers=OWNER, json=body)
    assert r.status_code == 201, r.text
    assert r.json()["links"] == {"launch": "https://tools.example.com/mesh", "repo": "https://gitlab.example.com/x",
                                 "teams-channel": "https://teams.example.com/c/1"}
    eid = r.json()["id"]
    for bad in ("javascript:alert(1)", "file:///etc/passwd", "tools.example.com/no-scheme"):
        assert client.patch(f"/api/v1/entries/{eid}", headers=OWNER, json={"links": {"launch": bad}}).status_code == 400, bad
    assert client.get(f"/api/v1/entries/{eid}", headers=OWNER).json()["links"]["launch"] == "https://tools.example.com/mesh"


def test_card_file_links_copied_without_ai():
    from contrail.ai import card_file_links
    y = "name: X\nlaunch: https://tools.example.com/x\ndocs: https://wiki/x\nlinks:\n  dashboard: https://grafana/x\n  bad: javascript:x\n"
    assert card_file_links(y) == {"launch": "https://tools.example.com/x", "docs": "https://wiki/x", "dashboard": "https://grafana/x"}
    assert card_file_links("not: [valid") == {} and card_file_links("") == {}


def test_gitlab_project_derived_from_repo_link(client):
    r = client.post("/api/v1/entries", headers=OWNER, json={
        "name": "Loads post", "links": {"repo": "https://gitlab.test/loads/tools/loads-post.git"}})
    assert r.json()["gitlab_project"] == "loads/tools/loads-post"
    r = client.post("/api/v1/entries", headers=OWNER, json={
        "name": "Elsewhere code", "links": {"repo": "https://github.com/someone/thing"}})
    assert not r.json().get("gitlab_project")
    r = client.post("/api/v1/entries", headers=OWNER, json={
        "name": "Tree link", "links": {"repo": "https://gitlab.test/aero/wt/-/tree/main?ref_type=heads"}})
    assert r.json()["gitlab_project"] == "aero/wt"

"""Tenancy: restricted entries must never leak to people outside their teams/programs, through any path."""

from conftest import user
from contrail import db
from contrail.db import Entry, Follow, Job, Tenant, TenantMember, WebhookSubscription
from sqlalchemy import select

ADMIN = {"X-Remote-User": "admin", "X-Requested-With": "t"}


def sso(name: str, groups: str | None = None) -> dict:
    h = {"X-Remote-User": name, "X-Requested-With": "t"}
    if groups is not None:
        h["X-Remote-Groups"] = groups
    return h


GNC = sso("gina", "eng-all,grp-gnc")      # member of gnc via SSO group
FALCON = sso("fred", "eng-all,grp-falcon")  # member of program-falcon
OUTSIDER = sso("olly", "eng-all")


def _tenants(client):
    assert client.post("/api/v1/tenants", headers=ADMIN, json={
        "id": "gnc", "name": "GN&C", "kind": "functional", "sso_groups": ["grp-gnc"]}).status_code == 201
    assert client.post("/api/v1/tenants", headers=ADMIN, json={
        "id": "program-falcon", "name": "Program Falcon", "kind": "program", "private_members": True,
        "sso_groups": ["GRP-Falcon"], "teams_webhook_url": "https://teams.test/falcon"}).status_code == 201


def _secret_entry(client, **extra):
    body = {"name": "Falcon seeker model", "summary": "Seeker dynamics for the falcon program",
            "visibility": "restricted", "tenants": ["program-falcon"], "publish": True,
            "tags": {"type": "library", "maturity": "supported", "discipline": ["gnc"]}, **extra}
    r = client.post("/api/v1/entries", headers=FALCON, json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_sso_groups_sync_memberships(client):
    _tenants(client)
    me = client.get("/api/v1/me", headers=FALCON).json()
    assert me["tenants"] == ["program-falcon"]
    # Group removed in AD: membership goes on next sign-in.
    assert client.get("/api/v1/me", headers=sso("fred", "eng-all")).json()["tenants"] == []
    # A proxy that sends no groups header leaves memberships alone.
    client.get("/api/v1/me", headers=FALCON)
    assert client.get("/api/v1/me", headers=sso("fred")).json()["tenants"] == ["program-falcon"]


def test_restricted_entry_hidden_everywhere(client):
    _tenants(client)
    eid = _secret_entry(client)
    client.post("/api/v1/entries", headers=OUTSIDER, json={"name": "Public plotter", "summary": "Plots seeker data",
                                                           "publish": True, "tags": {"type": "script", "maturity": "team-use"}})
    for who, sees in ((FALCON, True), (ADMIN, True), (OUTSIDER, False), (GNC, False), (user("fred@example.com"), False), ({}, False)):
        ids = [h["entry"]["id"] for h in client.get("/api/v1/entries", params={"q": "seeker"}, headers=who).json()["results"]]
        assert (eid in ids) is sees, (who, ids)
        assert (client.get(f"/api/v1/entries/{eid}", headers=who).status_code == 200) is sees
        sim = client.post("/api/v1/similar", headers=who, json={"text": "falcon seeker dynamics"})
        if sim.status_code == 200:
            assert (eid in [h["entry"]["id"] for h in sim.json()]) is sees
        stats = client.get("/api/v1/stats", headers=who).json()
        assert stats["entries"] == (2 if sees else 1)
    # The AI never quotes restricted cards to outsiders.
    ask = client.post("/api/v1/ai/ask", headers=OUTSIDER, json={"question": "falcon seeker model?"}).json()
    assert eid not in [s["id"] for s in ask.get("sources", [])]


def test_tenant_filter_and_owner_only(client):
    _tenants(client)
    eid = _secret_entry(client)
    r = client.get("/api/v1/entries", params={"tenant": "program-falcon"}, headers=FALCON).json()
    assert [h["entry"]["id"] for h in r["results"]] == [eid]
    # Restricted with no tenants = owner (and admins) only.
    r = client.post("/api/v1/entries", headers=GNC, json={"name": "Scratch", "visibility": "restricted", "tenants": []})
    assert r.status_code == 201
    sid = r.json()["id"]
    assert client.get(f"/api/v1/entries/{sid}", headers=GNC).status_code == 200
    assert client.get(f"/api/v1/entries/{sid}", headers=sso("gary", "grp-gnc")).status_code == 404


def test_cannot_restrict_to_teams_you_are_not_in(client):
    _tenants(client)
    r = client.post("/api/v1/entries", headers=GNC, json={"name": "x", "visibility": "restricted", "tenants": ["program-falcon"]})
    assert r.status_code == 403
    r = client.post("/api/v1/entries", headers=GNC, json={"name": "x", "visibility": "restricted", "tenants": ["nope"]})
    assert r.status_code == 400
    # Honour-system browser identity can't restrict (or see restricted) by default.
    r = client.post("/api/v1/entries", headers=user("gina@example.com"), json={"name": "x", "visibility": "restricted"})
    assert r.status_code == 403
    # Admins can restrict to anything.
    r = client.post("/api/v1/entries", headers=ADMIN, json={"name": "y", "visibility": "restricted", "tenants": ["program-falcon"]})
    assert r.status_code == 201


def test_private_member_lists(client):
    _tenants(client)
    client.get("/api/v1/me", headers=FALCON)  # sync fred in
    client.get("/api/v1/me", headers=GNC)
    t = {x["id"]: x for x in client.get("/api/v1/tenants", params={"members": True}, headers=OUTSIDER).json()}
    assert t["program-falcon"]["members"] is None and "sso_groups" not in t["program-falcon"]
    assert [m["username"] for m in t["gnc"]["members"]] == ["gina@example.com"]
    t = client.get("/api/v1/tenants/program-falcon", headers=FALCON).json()
    assert [m["username"] for m in t["members"]] == ["fred@example.com"] and t["is_member"]
    # Only admins / tenant admins manage members.
    assert client.put("/api/v1/tenants/gnc/members/olly", headers=OUTSIDER, json={}).status_code == 403
    assert client.put("/api/v1/tenants/gnc/members/olly", headers=ADMIN, json={"role": "admin"}).status_code == 200
    assert client.put("/api/v1/tenants/gnc/members/pat", headers=OUTSIDER, json={}).status_code == 200  # olly is now a gnc admin
    assert client.get("/api/v1/me", headers=sso("pat")).json()["tenants"] == ["gnc"]


def test_api_key_tenants_and_webhook_scoping(client):
    _tenants(client)
    eid = _secret_entry(client)
    k_plain = client.post("/api/v1/admin/api-keys", headers=ADMIN, json={"name": "bot", "scopes": ["read"]}).json()["key"]
    k_falcon = client.post("/api/v1/admin/api-keys", headers=ADMIN,
                           json={"name": "falcon-bot", "scopes": ["read"], "tenants": ["program-falcon"]}).json()["key"]
    assert client.get(f"/api/v1/entries/{eid}", headers={"Authorization": f"Bearer {k_plain}"}).status_code == 404
    assert client.get(f"/api/v1/entries/{eid}", headers={"Authorization": f"Bearer {k_falcon}"}).status_code == 200

    client.post("/api/v1/webhooks", headers=ADMIN, json={"name": "all", "url": "https://hooks.test/all"})
    client.post("/api/v1/webhooks", headers=ADMIN, json={"name": "falcon", "url": "https://hooks.test/f", "tenants": ["program-falcon"]})
    with db.session_scope() as s:
        s.execute(Job.__table__.delete())
    client.patch(f"/api/v1/entries/{eid}", headers=FALCON, json={"summary": "Updated seeker dynamics"})
    with db.session_scope() as s:
        subs = {w.id: w.name for w in s.scalars(select(WebhookSubscription)).all()}
        got = [subs[j.payload["subscription_id"]] for j in s.scalars(select(Job).where(Job.kind == "webhook_delivery")).all()]
        payload = s.scalars(select(Job).where(Job.kind == "webhook_delivery")).first().payload
    assert got == ["falcon"]
    assert payload["data"]["visibility"] == "restricted" and payload["data"]["tenants"] == ["program-falcon"]


def test_digest_and_teams_respect_visibility(client, monkeypatch):
    from contrail import notify
    from contrail.digest import build_for, recent_activity
    _tenants(client)
    client.get("/api/v1/me", headers=FALCON)
    eid = _secret_entry(client)
    with db.session_scope() as s:
        for u in ("fred@example.com", "olly@example.com"):
            s.add(Follow(username=u, tags=["discipline:gnc"], entries=[], digest=True))
    with db.session_scope() as s:
        act = recent_activity(s, 7)
        fred = build_for(s, s.get(Follow, "fred@example.com"), act)
        olly = build_for(s, s.get(Follow, "olly@example.com"), act)
        assert fred and fred["items"][0]["url"].endswith(eid)
        assert olly is None
        e = s.get(Entry, eid)
        assert notify.teams_channels(s, e) == ["https://teams.test/falcon"]
        e.visibility = "common"
        monkeypatch.setattr(notify.get_settings(), "teams_webhook_url", "https://teams.test/all")
        assert notify.teams_channels(s, e) == ["https://teams.test/all"]


def test_release_of_restricted_entry_hidden(client):
    from contrail.db import Release
    _tenants(client)
    eid = _secret_entry(client)
    with db.session_scope() as s:
        s.add(Release(gitlab_project="falcon/seeker", tag="v2.0.0", entry_id=eid, status="published", risk="high"))
        s.add(Release(gitlab_project="secret/unlinked", tag="v1.0.0", status="published", risk="low"))
    tags = lambda h: sorted(r["tag"] for r in client.get("/api/v1/releases", headers=h).json())  # noqa: E731
    assert tags(FALCON) == ["v2.0.0"]
    assert tags(OUTSIDER) == []
    assert tags(ADMIN) == ["v1.0.0", "v2.0.0"]

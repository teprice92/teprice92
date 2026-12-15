"""AI routing: restricted content only ever reaches an AI cleared for all of its teams/programs.
Admin rights come from AD groups; DevOps can pin the whole setup in a directory file."""

import pytest
from conftest import user
from contrail import airouting, db
from contrail.db import AIConnection, Entry, Release, Tenant
from contrail.llm import FakeLLM, get_llm, set_llm
from sqlalchemy import select

from test_releases import FakeGitLab, gitlab  # noqa: F401  (fixture)
from test_tenants import ADMIN, FALCON, GNC, OUTSIDER, _secret_entry, _tenants, sso

ENCLAVE = {"id": "falcon-enclave", "name": "Falcon enclave", "provider": "fake",
           "cleared_for": ["program-falcon"], "notes": "ATO 2026-114"}


@pytest.fixture(autouse=True)
def _clients():
    airouting.reset_clients()
    yield
    airouting.reset_clients()


def _enclave(client):
    r = client.post("/api/v1/admin/ai-connections", headers=ADMIN, json=ENCLAVE)
    assert r.status_code == 201, r.text
    enclave = FakeLLM()
    airouting.set_client("falcon-enclave", enclave)
    return enclave


def test_restricted_card_uses_only_the_cleared_ai(client):
    _tenants(client)
    default = FakeLLM()
    set_llm(default)
    # no AI cleared for Falcon yet: drafting says so, and nothing is sent anywhere
    r = client.post("/api/v1/ai/draft", headers=FALCON, json={"text": "falcon seeker notes", "tenants": ["program-falcon"]})
    assert r.status_code == 409 and "Nothing was sent" in r.json()["detail"]
    assert default.calls == []
    eid = _secret_entry(client)
    assert client.get(f"/api/v1/entries/{eid}", headers=FALCON).json()["ai_route"]["available"] is False

    enclave = _enclave(client)
    r = client.post("/api/v1/ai/draft", headers=FALCON, json={"text": "falcon seeker notes", "tenants": ["program-falcon"]})
    assert r.status_code == 200, r.text
    assert r.json()["ai"]["connection"] == "falcon-enclave"
    assert enclave.calls and default.calls == []
    route = client.get(f"/api/v1/entries/{eid}", headers=FALCON).json()["ai_route"]
    assert route["available"] and route["name"] == "Falcon enclave"
    # common content still goes to the default AI
    client.post("/api/v1/ai/draft", headers=GNC, json={"text": "a plotting script"})
    assert default.calls


def test_ask_never_shows_restricted_cards_to_the_default_ai(client):
    _tenants(client)
    default = FakeLLM()
    set_llm(default)
    eid = _secret_entry(client)
    r = client.post("/api/v1/ai/ask", headers=FALCON, json={"question": "falcon seeker dynamics?"}).json()
    assert r["not_read"] == 1 and eid in [m["id"] for m in r["entries"]]
    assert all("Falcon seeker model" not in c["user"] for c in default.calls)
    # scoped to the program, with its AI: the enclave reads it
    enclave = _enclave(client)
    r = client.post("/api/v1/ai/ask", headers=FALCON, json={"question": "falcon seeker dynamics?", "tenant": "program-falcon"}).json()
    assert r["ai_connection"] == "Falcon enclave" and r["not_read"] == 0
    assert any("Falcon seeker model" in c["user"] for c in enclave.calls)
    # not a member: can't scope to it
    assert client.post("/api/v1/ai/ask", headers=OUTSIDER, json={"question": "falcon seeker?", "tenant": "program-falcon"}).status_code == 403


def test_release_of_program_repo_goes_to_program_ai(client, gitlab):  # noqa: F811
    from contrail.gitlab import GitLab
    from contrail.releases import summarise_release
    _tenants(client)
    client.patch("/api/v1/tenants/program-falcon", headers=ADMIN, json={"gitlab_groups": ["loads"]})
    default = FakeLLM()
    with db.session_scope() as s:  # nothing cleared: notes are built from MR titles, no AI
        rel = summarise_release(s, GitLab.from_settings(), default, 7, "v3.0.0")
        assert rel.summary["written_by"] == "no-ai" and default.calls == []
    enclave = _enclave(client)
    with db.session_scope() as s:
        s.query(Release).delete()
        rel = summarise_release(s, GitLab.from_settings(), default, 7, "v3.0.0")
        assert rel.summary["written_by"] == "falcon-enclave"
    assert enclave.calls and default.calls == []


def test_embeddings_are_keyed_per_ai(client):
    _tenants(client)
    _enclave(client)
    eid = _secret_entry(client)
    from contrail.jobs import run_one
    while run_one():
        pass
    with db.session_scope() as s:
        e = s.get(Entry, eid)
        assert e.embedding and e.embedding_key.startswith("falcon-enclave/")
    hits = client.get("/api/v1/entries", params={"q": "seeker dynamics"}, headers=FALCON).json()["results"]
    assert hits and hits[0]["entry"]["id"] == eid and "embedding" not in hits[0]["entry"]


def test_admin_from_ad_group_and_tenant_admin_group(client, monkeypatch):
    from contrail.settings import get_settings
    monkeypatch.setattr(get_settings(), "admin_groups", ["grp-contrail-admins"])
    assert client.get("/api/v1/admin/ai-connections", headers=sso("dana", "eng-all")).status_code == 403
    assert client.get("/api/v1/admin/ai-connections", headers=sso("dana", "eng-all,GRP-Contrail-Admins")).status_code == 200
    # the honor-system header is never an admin
    assert client.get("/api/v1/admin/ai-connections", headers=user("admin@example.com")).status_code == 403
    _tenants(client)
    client.patch("/api/v1/tenants/gnc", headers=ADMIN, json={"admin_sso_groups": ["GRP-GNC-Leads"]})
    client.get("/api/v1/me", headers=sso("lee", "grp-gnc,grp-gnc-leads"))
    with db.session_scope() as s:
        roles = {(m.username, m.role) for m in s.scalars(select(db.TenantMember).where(db.TenantMember.tenant_id == "gnc"))}
    assert ("lee@example.com", "admin") in roles
    # only global admins can wire AD groups, GitLab groups and AI
    r = client.patch("/api/v1/tenants/gnc", headers=sso("lee", "grp-gnc,grp-gnc-leads"), json={"ai_connection": "default"})
    assert r.status_code == 403


def test_connection_validation_and_guards(client):
    bad = {**ENCLAVE, "provider": "litellm", "endpoint": "https://ai.test", "model": "m", "api_key_env": "GITLAB_TOKEN"}
    r = client.post("/api/v1/admin/ai-connections", headers=ADMIN, json=bad)
    assert r.status_code == 400 and "AI_KEY_" in r.json()["detail"]
    r = client.post("/api/v1/admin/ai-connections", headers=ADMIN, json={**ENCLAVE, "cleared_for": ["nope"]})
    assert r.status_code == 400
    assert client.post("/api/v1/admin/ai-connections", headers=FALCON, json=ENCLAVE).status_code == 403
    _tenants(client)
    _enclave(client)
    conns = {c["id"]: c for c in client.get("/api/v1/admin/ai-connections", headers=ADMIN).json()}
    assert conns["default"]["is_default"] and conns["falcon-enclave"]["cleared_for"][0]["name"] == "Program Falcon"
    assert client.patch("/api/v1/admin/ai-connections/default", headers=ADMIN, json={"model": "x"}).status_code == 400
    assert client.patch("/api/v1/admin/ai-connections/default", headers=ADMIN, json={"cleared_for": ["gnc"]}).status_code == 200
    assert client.post("/api/v1/admin/ai-connections/falcon-enclave/test", headers=ADMIN).json()["ok"] is True
    client.patch("/api/v1/tenants/program-falcon", headers=ADMIN, json={"ai_connection": "falcon-enclave"})
    assert client.delete("/api/v1/admin/ai-connections/falcon-enclave", headers=ADMIN).status_code == 204
    with db.session_scope() as s:
        assert s.get(Tenant, "program-falcon").ai_connection == ""
    assert client.post("/api/v1/admin/run/reembed", headers=ADMIN).status_code in (200, 202)


DIRECTORY = """
default_ai:
  cleared_for: [gnc]
ai_connections:
  - id: falcon-enclave
    name: Falcon enclave
    provider: fake
    cleared_for: [program-falcon]
tenants:
  - id: gnc
    name: GN&C
    sso_groups: [GRP-GNC]
  - id: program-falcon
    name: Program Falcon
    kind: program
    sso_groups: [GRP-Falcon]
    admin_sso_groups: [GRP-Falcon-Leads]
    gitlab_groups: [programs/falcon/]
    ai: falcon-enclave
"""


def test_directory_file_applies_and_locks(client, tmp_path, monkeypatch):
    from contrail import directory
    from contrail.settings import get_settings
    with pytest.raises(directory.DirectoryError):
        directory.apply(None, directory.parse("tenants:\n  - id: Bad Id\nai_connections:\n  - id: default\n"))
    f = tmp_path / "directory.yaml"
    f.write_text(DIRECTORY)
    monkeypatch.setattr(get_settings(), "directory_file", str(f))
    r = client.post("/api/v1/admin/directory/reload", headers=ADMIN)
    assert r.status_code == 200 and r.json()["tenants"] == ["gnc", "program-falcon"], r.text
    with db.session_scope() as s:
        t = s.get(Tenant, "program-falcon")
        assert t.managed and t.gitlab_groups == ["programs/falcon"] and t.ai_connection == "falcon-enclave"
        assert t.sso_groups == ["grp-falcon"] and s.get(AIConnection, "default").cleared_for == ["gnc"]
    assert client.patch("/api/v1/tenants/gnc", headers=ADMIN, json={"name": "x"}).status_code == 409
    assert client.patch("/api/v1/admin/ai-connections/falcon-enclave", headers=ADMIN, json={"notes": "x"}).status_code == 409
    # members still come from AD groups
    assert client.get("/api/v1/me", headers=FALCON).json()["tenants"] == ["program-falcon"]
    info = client.get("/api/v1/admin/overview", headers=ADMIN).json()
    assert info["directory"]["last_sync"]["tenants"] == ["gnc", "program-falcon"]
    exported = client.get("/api/v1/admin/directory/export", headers=ADMIN).text
    again = directory.parse(exported)
    assert not again["problems"] and {t["id"] for t in again["tenants"]} == {"gnc", "program-falcon"}
    # dropping the AI from the file removes it everywhere
    head, rest = DIRECTORY.split("ai_connections:")
    f.write_text(head + rest.split("    cleared_for: [program-falcon]\n")[1].replace("    ai: falcon-enclave\n", ""))
    client.post("/api/v1/admin/directory/reload", headers=ADMIN)
    with db.session_scope() as s:
        assert s.get(AIConnection, "falcon-enclave") is None
    # locked: nothing can be created outside the file
    monkeypatch.setattr(get_settings(), "directory_locked", True)
    assert client.post("/api/v1/tenants", headers=ADMIN, json={"id": "new", "name": "New"}).status_code == 409
    with db.session_scope() as s:
        assert directory.release_managed(s) >= 2

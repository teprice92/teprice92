"""Config-as-code for the people side: teams, programs, AD groups and AI connections in one YAML file.

DevOps keeps `directory.yaml` in git and changes it through merge requests; Contrail applies it at
startup (and when an admin presses "Reload"). Anything defined in the file is marked `managed` and is
read-only in the UI and API. With CONTRAIL_DIRECTORY_LOCKED=true nothing can be defined outside it.
Members still come from AD groups at sign-in; the file says which groups, not who is in them.

    default_ai:
      cleared_for: [loads, gnc]          # restricted content the default AI may also read
    ai_connections:
      - id: falcon-enclave
        name: Falcon enclave (Azure OpenAI)
        provider: azure                  # litellm | azure | fake | off
        endpoint: https://falcon-aoai.openai.azure.us
        model: gpt-4o                    # model name, or Azure deployment
        embedding_model: text-embedding-3-large
        api_key_env: AI_KEY_FALCON       # empty on Azure = managed identity
        cleared_for: [program-falcon]
        notes: Approved for Falcon CUI (ATO 2026-114)
    tenants:
      - id: program-falcon
        name: Program Falcon
        kind: program                    # functional | program | group
        sso_groups: [GRP-Falcon]
        admin_sso_groups: [GRP-Falcon-Leads]
        gitlab_groups: [programs/falcon]
        ai: falcon-enclave
        private_members: true
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from .airouting import DEFAULT_ID, ID_RE, KEY_ENV_RE, connections, ensure_default, key_status, validate_connection
from .db import AIConnection, Tenant, audit, get_state, set_state
from .settings import get_settings

log = logging.getLogger(__name__)

CONN_FIELDS = ("name", "provider", "endpoint", "model", "embedding_model", "api_version", "api_key_env",
               "cleared_for", "cleared_for_all", "enabled", "notes")
TENANT_FIELDS = ("name", "kind", "description", "private_members", "sso_groups", "admin_sso_groups", "gitlab_groups",
                 "teams_webhook_url")
KINDS = ("functional", "program", "group")


class DirectoryError(ValueError):
    pass


def _list(v: Any, lower: bool = False) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        v = [v]
    out = [str(x).strip() for x in v if str(x).strip()]
    return [x.lower() for x in out] if lower else out


def parse(text: str) -> dict[str, Any]:
    """Validate the file and return it normalised. Raises DirectoryError listing every problem."""
    try:
        raw = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise DirectoryError(f"Not valid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise DirectoryError("The directory file must be a mapping with tenants / ai_connections / default_ai")
    problems: list[str] = []
    tenants, conns = [], []
    for i, t in enumerate(raw.get("tenants") or []):
        where = f"tenants[{i}]"
        if not isinstance(t, dict) or not ID_RE.match(str(t.get("id", ""))):
            problems.append(f"{where}: needs an id of lowercase letters, digits and dashes")
            continue
        kind = t.get("kind", "functional")
        if kind not in KINDS:
            problems.append(f"{where} ({t['id']}): kind must be functional, program or group")
        tenants.append({
            "id": t["id"], "name": str(t.get("name") or t["id"]), "kind": kind, "description": str(t.get("description") or ""),
            "private_members": bool(t.get("private_members", False)),
            "sso_groups": _list(t.get("sso_groups"), lower=True), "admin_sso_groups": _list(t.get("admin_sso_groups"), lower=True),
            "gitlab_groups": [g.strip("/") for g in _list(t.get("gitlab_groups"))],
            "teams_webhook_url": str(t.get("teams_webhook_url") or ""), "ai_connection": str(t.get("ai") or ""),
        })
    tenant_ids = {t["id"] for t in tenants}
    for i, c in enumerate(raw.get("ai_connections") or []):
        where = f"ai_connections[{i}]"
        if not isinstance(c, dict):
            problems.append(f"{where}: must be a mapping")
            continue
        item = {"id": str(c.get("id", "")), "name": str(c.get("name") or c.get("id", "")),
                "provider": c.get("provider", "litellm"), "endpoint": str(c.get("endpoint") or ""),
                "model": str(c.get("model") or ""), "embedding_model": str(c.get("embedding_model") or ""),
                "api_version": str(c.get("api_version") or ""), "api_key_env": str(c.get("api_key_env") or ""),
                "cleared_for": _list(c.get("cleared_for")), "cleared_for_all": bool(c.get("cleared_for_all", False)),
                "enabled": bool(c.get("enabled", True)), "notes": str(c.get("notes") or "")}
        if item["id"] == DEFAULT_ID:
            problems.append(f"{where}: 'default' is the server's own AI; use default_ai: to set what it is cleared for")
            continue
        try:
            validate_connection(item)
        except ValueError as exc:
            problems.append(f"{where} ({item['id'] or '?'}): {exc}")
        conns.append(item)
    default = raw.get("default_ai") or {}
    default_cleared = _list(default.get("cleared_for")) if isinstance(default, dict) else []
    conn_ids = {c["id"] for c in conns} | {DEFAULT_ID}
    for t in tenants:
        if t["ai_connection"] and t["ai_connection"] not in conn_ids:
            problems.append(f"tenant {t['id']}: ai '{t['ai_connection']}' is not defined in ai_connections")
    return {"tenants": tenants, "ai_connections": conns, "default_cleared_for": default_cleared,
            "problems": problems, "known_tenants": tenant_ids}


def apply(s: Session, data: dict[str, Any], actor: str = "directory-file") -> dict[str, Any]:
    if data["problems"]:
        raise DirectoryError("; ".join(data["problems"]))
    report: dict[str, Any] = {"tenants": [], "ai_connections": [], "warnings": []}
    existing_tenants = {t.id: t for t in s.scalars(select(Tenant)).all()}
    for t in data["tenants"]:
        row = existing_tenants.get(t["id"]) or Tenant(id=t["id"])
        for k in TENANT_FIELDS + ("ai_connection",):
            setattr(row, k, t[k])
        row.managed = True
        s.add(row)
        report["tenants"].append(t["id"])
    for tid, row in existing_tenants.items():
        if row.managed and tid not in {t["id"] for t in data["tenants"]}:
            row.managed = False  # kept (cards may point at it), but editable again
            report["warnings"].append(f"tenant {tid} is no longer in the file; kept and unlocked")
    all_tenants = set(existing_tenants) | {t["id"] for t in data["tenants"]}
    existing_conns = {c.id: c for c in connections(s)}
    for c in data["ai_connections"]:
        row = existing_conns.get(c["id"]) or AIConnection(id=c["id"])
        for k in CONN_FIELDS:
            setattr(row, k, c[k])
        row.managed = True
        s.add(row)
        report["ai_connections"].append(c["id"])
        unknown = set(c["cleared_for"]) - all_tenants
        if unknown:
            report["warnings"].append(f"AI {c['id']} is cleared for unknown tenants: {', '.join(sorted(unknown))}")
        if key_status(row) == "missing":
            report["warnings"].append(f"AI {c['id']}: environment variable {c['api_key_env']} is not set on this server")
    for cid, row in existing_conns.items():
        if row.managed and cid != DEFAULT_ID and cid not in {c["id"] for c in data["ai_connections"]}:
            s.delete(row)  # removing an AI from the file switches it off everywhere
            for t in s.scalars(select(Tenant).where(Tenant.ai_connection == cid)).all():
                t.ai_connection = ""
            report["warnings"].append(f"AI {cid} was removed from the file and deleted")
    d = ensure_default(s)
    d.cleared_for, d.managed = data["default_cleared_for"], True
    s.flush()
    audit(s, actor, "directory.applied", "directory", tenants=len(report["tenants"]), ai=len(report["ai_connections"]))
    return report


def sync_from_file(s: Session, path: str | None = None, actor: str = "directory-file") -> dict[str, Any]:
    path = path or get_settings().directory_file
    if not path:
        return {"file": None}
    p = Path(path)
    if not p.exists():
        report = {"file": path, "error": "file not found"}
    else:
        try:
            report = {"file": path, **apply(s, parse(p.read_text(encoding="utf-8")), actor)}
        except DirectoryError as exc:
            report = {"file": path, "error": str(exc)}
    from .db import utcnow
    report["at"] = utcnow().isoformat() + "Z"
    set_state(s, "directory_sync", report)
    if report.get("error"):
        log.error("directory file %s not applied: %s", path, report["error"])
    return report


def release_managed(s: Session) -> int:
    """No directory file any more: hand everything back to the admin UI."""
    rows = [*s.scalars(select(Tenant).where(Tenant.managed.is_(True))).all(),
            *s.scalars(select(AIConnection).where(AIConnection.managed.is_(True))).all()]
    for r in rows:
        r.managed = False
    return len(rows)


def last_sync(s: Session) -> dict[str, Any] | None:
    return get_state(s, "directory_sync")


def export(s: Session) -> str:
    """The current setup as a directory file, so a UI-built setup can move into git."""
    d = ensure_default(s)
    out: dict[str, Any] = {"default_ai": {"cleared_for": list(d.cleared_for or [])}, "ai_connections": [], "tenants": []}
    for c in connections(s):
        if c.id == DEFAULT_ID:
            continue
        item = {"id": c.id, **{k: getattr(c, k) for k in CONN_FIELDS}}
        out["ai_connections"].append({k: v for k, v in item.items() if v not in ("", None, [], False) or k == "enabled"})
    for t in s.scalars(select(Tenant).order_by(Tenant.kind, Tenant.id)).all():
        item = {"id": t.id, **{k: getattr(t, k) for k in TENANT_FIELDS}, "ai": t.ai_connection}
        out["tenants"].append({k: v for k, v in item.items() if v not in ("", None, [], False)})
    return "# Contrail directory: teams, programs, AD groups and AI connections.\n" + yaml.safe_dump(out, sort_keys=False, allow_unicode=True)


def key_env_ok(name: str) -> bool:
    return not name or bool(KEY_ENV_RE.match(name))

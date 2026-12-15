"""Which AI may read which content.

Every AI call in Contrail goes through `route()`. Common content can go to any enabled AI (normally
"default", the one configured by LLM_PROVIDER). Restricted content only goes to an AI connection
that is cleared for *all* of its tenants, e.g. a program's own Azure OpenAI deployment. If none is,
the AI isn't called at all and the caller says so ("No AI is cleared for Program Falcon").

Connections are rows in `ai_connections`, edited by admins or loaded from the directory file.
Keys are never stored: a connection names an environment variable that starts with AI_KEY_.
"""

from __future__ import annotations

import dataclasses
import logging
import os
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import AIConnection, Tenant
from .llm import FakeLLM, LLMClient, OpenAICompatLLM, get_llm
from .settings import get_settings

log = logging.getLogger(__name__)

DEFAULT_ID = "default"
PROVIDERS = ("env", "litellm", "azure", "fake", "off")
# Only variables named like this can be used as AI keys, so an admin can't point an AI connection
# at another secret (GITLAB_TOKEN, DATABASE_URL, ...) and send it to an endpoint of their choosing.
KEY_ENV_RE = re.compile(r"^AI_KEY_[A-Z0-9_]{1,60}$")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9\-]{1,63}$")


@dataclass
class Route:
    conn_id: str | None
    client: LLMClient | None
    name: str = ""
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.client is not None

    def info(self) -> dict[str, Any]:
        return {"connection": self.conn_id, "name": self.name, "available": self.ok, "reason": self.reason}


# ------------------------------------------------------------------ connections

def ensure_default(s: Session) -> AIConnection:
    c = s.get(AIConnection, DEFAULT_ID)
    if c is None:
        c = AIConnection(id=DEFAULT_ID, name="Default AI (from the server settings)", provider="env", cleared_for=[],
                         notes="Configured with LLM_PROVIDER and friends. Handles common content.")
        s.add(c)
        s.flush()
    return c


def connections(s: Session) -> list[AIConnection]:
    ensure_default(s)
    return list(s.scalars(select(AIConnection).order_by(AIConnection.id)).all())


def validate_connection(data: dict[str, Any], *, is_default: bool = False) -> None:
    """Raises ValueError with a message a person can act on."""
    if not is_default and not ID_RE.match(str(data.get("id", ""))):
        raise ValueError("id must be 2-64 lowercase letters, digits and dashes")
    prov = data.get("provider", "litellm")
    if prov not in PROVIDERS or (prov == "env") != is_default:
        raise ValueError("provider must be litellm, azure, fake or off" if not is_default else "the default connection uses the server settings")
    key = (data.get("api_key_env") or "").strip()
    if key and not KEY_ENV_RE.match(key):
        raise ValueError("api_key_env must be an environment variable named AI_KEY_<SOMETHING>, e.g. AI_KEY_FALCON")
    ep = (data.get("endpoint") or "").strip()
    if prov in ("litellm", "azure"):
        if not re.match(r"^https?://[^\s/]+", ep):
            raise ValueError("endpoint must be the AI's http(s) address")
        if not (data.get("model") or "").strip():
            raise ValueError("model is required (the model name, or the Azure deployment name)")


def key_status(c: AIConnection) -> str:
    if c.provider == "env":
        return "server settings"
    if c.provider in ("fake", "off"):
        return "not needed"
    if not c.api_key_env:
        return "Entra ID (managed identity)" if c.provider == "azure" else "no key"
    return "set" if os.environ.get(c.api_key_env) else "missing"


# ------------------------------------------------------------------ clients

_cache: dict[str, tuple[Any, LLMClient | None]] = {}
_overrides: dict[str, LLMClient | None] = {}


def set_client(conn_id: str, client: LLMClient | None) -> None:
    """Tests or embedders: force the client used for a connection."""
    _overrides[conn_id] = client


def reset_clients() -> None:
    _cache.clear()
    _overrides.clear()


def client_for(c: AIConnection) -> LLMClient | None:
    if c.id in _overrides:
        return _overrides[c.id]
    if not c.enabled or c.provider == "off":
        return None
    if c.provider == "env":
        return get_llm()
    stamp = (c.updated_at, c.provider, c.endpoint, c.model, c.embedding_model, c.api_key_env, c.api_version)
    hit = _cache.get(c.id)
    if hit and hit[0] == stamp:
        return hit[1]
    if c.provider == "fake":
        client: LLMClient | None = FakeLLM()
    else:
        base = get_settings()
        key = os.environ.get(c.api_key_env, "") if c.api_key_env else ""
        conf = dataclasses.replace(
            base, llm_provider=c.provider, llm_model=c.model, embedding_model=c.embedding_model or None,
            litellm_base_url=c.endpoint, litellm_api_key=key or None,
            azure_endpoint=c.endpoint, azure_api_key=key or None, azure_deployment=c.model,
            azure_embedding_deployment=c.embedding_model or None,
            azure_api_version=c.api_version or base.azure_api_version)
        try:
            client = OpenAICompatLLM(conf)
        except Exception as exc:  # misconfigured connection: behave as "no AI", log why
            log.warning("AI connection %s unusable: %s", c.id, exc)
            client = None
    _cache[c.id] = (stamp, client)
    return client


# ------------------------------------------------------------------ the rule

def cleared(c: AIConnection, visibility: str | None, tenants: list[str] | None) -> bool:
    if not c.enabled or c.provider == "off":
        return False
    if (visibility or "common") != "restricted":
        return True
    if c.cleared_for_all:
        return True
    t = set(tenants or [])
    return bool(t) and t <= set(c.cleared_for or [])


def pick(s: Session, visibility: str | None, tenants: list[str] | None, prefer: str | None = None) -> AIConnection | None:
    conns = [c for c in connections(s) if cleared(c, visibility, tenants)]
    if not conns:
        return None
    by_id = {c.id: c for c in conns}
    if prefer and prefer in by_id:
        return by_id[prefer]
    if (visibility or "common") != "restricted":
        return by_id.get(DEFAULT_ID) or conns[0]
    # The tenants' own choice, when they agree on one.
    wanted = {t.ai_connection for t in s.scalars(select(Tenant).where(Tenant.id.in_(tenants or ["-"]))).all() if t.ai_connection}
    if len(wanted) == 1 and next(iter(wanted)) in by_id:
        return by_id[next(iter(wanted))]
    # Otherwise the most specific connection cleared for them (a program's own AI before a broad one).
    return sorted(conns, key=lambda c: (c.cleared_for_all, len(c.cleared_for or []), c.id != DEFAULT_ID, c.id))[0]


def _names(s: Session, tenants: list[str] | None) -> str:
    rows = {t.id: t.name for t in s.scalars(select(Tenant).where(Tenant.id.in_(tenants or ["-"]))).all()}
    return ", ".join(rows.get(t, t) for t in (tenants or [])) or "owner-only content"


def route(s: Session, visibility: str | None = "common", tenants: list[str] | None = None, prefer: str | None = None) -> Route:
    c = pick(s, visibility, tenants, prefer)
    if c is None:
        return Route(None, None, "", f"No AI is cleared for {_names(s, tenants)}. Ask an admin to add one, or fill it in yourself.")
    client = client_for(c)
    if client is None:
        return Route(c.id, None, c.name, f"The AI for this content ({c.name}) is switched off or misconfigured.")
    return Route(c.id, client, c.name, "")


def route_entry(s: Session, e) -> Route:
    if isinstance(e, dict):
        return route(s, e.get("visibility"), e.get("tenants"))
    return route(s, e.visibility, e.tenants)


def tenants_for_project(s: Session, project_path: str) -> list[str]:
    """Tenants whose GitLab groups contain this project ('programs/falcon' matches 'programs/falcon/seeker')."""
    path = (project_path or "").strip("/").lower()
    out = []
    for t in s.scalars(select(Tenant)).all():
        for g in t.gitlab_groups or []:
            g = g.strip("/").lower()
            if g and (path == g or path.startswith(g + "/")):
                out.append(t.id)
                break
    return sorted(out)


def audience_for_project(s: Session, project_path: str, entry=None) -> tuple[str, list[str]]:
    """Who a project's content belongs to: its card's audience, else its GitLab group's tenants, else everyone."""
    if entry is not None:
        return entry.visibility or "common", list(entry.tenants or [])
    mapped = tenants_for_project(s, project_path)
    return ("restricted", mapped) if mapped else ("common", [])


def embedding_key(r: Route) -> str:
    if not r.ok:
        return ""
    return f"{r.conn_id}/{getattr(r.client, 'embedding_model', None) or getattr(r.client, 'model', 'unknown')}"

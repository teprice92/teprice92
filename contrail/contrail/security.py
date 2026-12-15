"""Who is calling, and what may they do.

Order of precedence:
1. API key (`Authorization: Bearer ct_...` or `X-API-Key`) for tools and scripts.
2. A header set by your SSO reverse proxy (`X-Remote-User` by default), trusted only
   from CONTRAIL_TRUSTED_PROXIES. Same idea as Elsewhere trusting Apache's REMOTE_USER.
3. `X-OOO-User`, the honour-system header Elsewhere's browser app sends, so one
   sign-in works across the toolset on closed networks without SSO.
4. Anonymous: read-only.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import re
import secrets
from dataclasses import dataclass, field

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import ApiKey, Tenant, TenantMember, get_session, utcnow
from .settings import get_settings

EMAIL_RE = re.compile(r"^[^@\s<>\"',;()]+@[^@\s<>\"',;()]+\.[^@\s<>\"',;()]+$")
ALL_SCOPES = ("read", "write", "ai", "admin", "impersonate")


@dataclass
class Principal:
    username: str = ""            # normalised identity (email when CONTRAIL_EMAIL_DOMAIN is set)
    source: str = "anonymous"     # api | proxy | browser | anonymous
    scopes: set[str] = field(default_factory=set)
    api_key_name: str | None = None
    tenants: set[str] = field(default_factory=set)        # tenants this caller may see restricted entries for
    tenant_admin: set[str] = field(default_factory=set)   # tenants whose members this caller may manage

    @property
    def authenticated(self) -> bool:
        return bool(self.username)

    @property
    def is_admin(self) -> bool:
        return "admin" in self.scopes

    def can(self, scope: str) -> bool:
        return scope in self.scopes


def normalise_user(raw: str) -> str:
    u = (raw or "").strip().split("\\")[-1].lower()  # DOMAIN\jsmith -> jsmith
    if not u:
        return ""
    dom = get_settings().email_domain.lstrip("@")
    if "@" not in u and dom:
        u = f"{u}@{dom}"
    return u


def _trusted(host: str | None) -> bool:
    proxies = get_settings().trusted_proxies
    if "*" in proxies:
        return True
    if not host:
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host in proxies
    for p in proxies:
        try:
            if ip in ipaddress.ip_network(p, strict=False):
                return True
        except ValueError:
            continue
    return False


# ---------------------------------------------------------------- API keys

def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def new_api_key(s: Session, name: str, scopes: list[str], created_by: str = "",
                tenants: list[str] | None = None) -> tuple[ApiKey, str]:
    bad = set(scopes) - set(ALL_SCOPES)
    if bad:
        raise ValueError(f"unknown scopes: {', '.join(sorted(bad))}")
    prefix = secrets.token_hex(4)
    key = f"ct_{prefix}_{secrets.token_urlsafe(24)}"
    row = ApiKey(name=name, prefix=prefix, key_hash=hash_key(key), scopes=sorted(set(scopes) | {"read"}), created_by=created_by,
                 tenants=sorted(set(tenants or [])))
    s.add(row)
    s.flush()
    return row, key


def _api_key_principal(s: Session, key: str) -> Principal | None:
    settings = get_settings()
    if settings.bootstrap_api_key and hmac.compare_digest(key, settings.bootstrap_api_key):
        return Principal(username="api:bootstrap", source="api", scopes=set(ALL_SCOPES), api_key_name="bootstrap")
    m = re.match(r"^ct_([0-9a-f]{8})_", key)
    if not m:
        return None
    for row in s.scalars(select(ApiKey).where(ApiKey.prefix == m.group(1), ApiKey.revoked.is_(False))).all():
        if hmac.compare_digest(row.key_hash, hash_key(key)):
            row.last_used_at = utcnow()
            return Principal(username=f"api:{row.name}", source="api", scopes=set(row.scopes or []), api_key_name=row.name,
                             tenants=set(row.tenants or []))
    return None


# ---------------------------------------------------------------- dependency

def resolve_principal(request: Request, s: Session) -> Principal:
    settings = get_settings()
    auth = request.headers.get("authorization", "")
    key = auth[7:].strip() if auth.lower().startswith("bearer ") else request.headers.get("x-api-key", "").strip()
    if key:
        p = _api_key_principal(s, key)
        if p is None:
            raise HTTPException(401, "Invalid or revoked API key")
        # Tools that act for a person (a Teams bot, a portal) can say who, if allowed to.
        acting = request.headers.get("x-contrail-user")
        if acting and p.can("impersonate"):
            p.username = normalise_user(acting)
            # Acting for a person: see what *they* may see, limited to what the key may see.
            mine = _db_tenants(s, p.username)
            p.tenants = (p.tenants & set(mine)) if not p.is_admin else set(mine)
        return p

    base = {"read", "write", "ai"}
    proxied = request.headers.get(settings.trusted_user_header)
    if proxied and _trusted(request.client.host if request.client else None):
        user = normalise_user(proxied)
        raw_groups = request.headers.get(settings.trusted_groups_header)
        groups = [g.strip().lower() for g in re.split(r"[,;]", raw_groups or "") if g.strip()]
        # Admins: named people (CONTRAIL_ADMINS) or anyone in an admin AD group (CONTRAIL_ADMIN_GROUPS).
        is_admin = user in settings.admins or bool(set(groups) & set(settings.admin_groups))
        scopes = base | ({"admin"} if is_admin else set())
        if raw_groups is not None:  # only a proxy that sends groups can add or remove SSO memberships
            sync_sso_memberships(s, user, groups)
        mem = _db_tenants(s, user)
        return Principal(username=user, source="proxy", scopes=scopes, tenants=set(mem),
                         tenant_admin={t for t, r in mem.items() if r == "admin"})

    if settings.allow_browser_identity:
        hdr = (request.headers.get("x-ooo-user") or request.headers.get("x-contrail-user") or "").strip().lower()
        if EMAIL_RE.match(hdr):
            # Honour system: no admin rights, and (by default) no restricted entries, from a header anyone can type.
            p = Principal(username=hdr, source="browser", scopes=set(base))
            if not settings.restricted_requires_sso:
                mem = _db_tenants(s, hdr)
                p.tenants, p.tenant_admin = set(mem), {t for t, r in mem.items() if r == "admin"}
            return p

    return Principal(scopes={"read"})


def _db_tenants(s: Session, username: str) -> dict[str, str]:
    return {m.tenant_id: m.role for m in s.scalars(select(TenantMember).where(TenantMember.username == username)).all()}


def sync_sso_memberships(s: Session, username: str, groups: list[str]) -> None:
    """Keep sso-sourced memberships equal to what the SSO groups say right now. Manual ones are untouched.
    Stored so digests and alerts (which run offline) respect the same access."""
    want: dict[str, str] = {}
    if groups:
        gs = set(groups)
        for t in s.scalars(select(Tenant)).all():
            if gs & {g.lower() for g in (t.admin_sso_groups or [])}:
                want[t.id] = "admin"  # team admins come from the team's admin AD groups
            elif gs & {g.lower() for g in (t.sso_groups or [])}:
                want[t.id] = "member"
    have = {m.tenant_id: m for m in s.scalars(select(TenantMember).where(TenantMember.username == username)).all()}
    for tid, role in want.items():
        if tid not in have:
            s.add(TenantMember(tenant_id=tid, username=username, role=role, source="sso"))
        elif have[tid].source == "sso" and have[tid].role != role:
            have[tid].role = role
    for tid, m in have.items():
        if m.source == "sso" and tid not in want:
            s.delete(m)
    s.flush()


def can_view(p: "Principal", visibility: str, tenants: list | None, owner: str = "", created_by: str = "") -> bool:
    """The one rule for restricted content. Used by every endpoint, the AI, digests, alerts and webhooks."""
    if (visibility or "common") == "common":
        return True
    if p.is_admin:
        return True
    if p.source == "browser" and get_settings().restricted_requires_sso:
        return False  # anyone can type an email into a header: no owner exemption, no tenants
    if p.username and p.username.lower() in {(owner or "").lower(), (created_by or "").lower()}:
        return True
    return bool(p.tenants & set(tenants or []))


def can_view_entry(p: "Principal", e) -> bool:
    if isinstance(e, dict):
        return can_view(p, e.get("visibility", "common"), e.get("tenants"), e.get("owner_username", ""), e.get("created_by", ""))
    return can_view(p, e.visibility, e.tenants, e.owner_username, e.created_by)


def principal_for_user(s: Session, username: str) -> "Principal":
    """What a given person may see, for offline work (digests, alerts) using stored memberships."""
    settings = get_settings()
    mem = _db_tenants(s, username)
    scopes = {"read"} | ({"admin"} if username in settings.admins else set())
    return Principal(username=username, source="stored", scopes=scopes, tenants=set(mem),
                     tenant_admin={t for t, r in mem.items() if r == "admin"}) if username else Principal(scopes={"read"})


def current(request: Request, s: Session = Depends(get_session)) -> Principal:
    p = resolve_principal(request, s)
    request.state.principal = p
    return p


def require(scope: str):
    def dep(p: Principal = Depends(current)) -> Principal:
        if not p.can(scope):
            if not p.authenticated:
                raise HTTPException(401, "Sign in (or send an API key) to do this")
            raise HTTPException(403, f"This needs the '{scope}' permission")
        if scope in ("write", "ai") and not p.username:
            raise HTTPException(401, "Sign in to do this")
        return p
    return dep


def can_edit(p: Principal, owner_username: str, created_by: str = "") -> bool:
    if p.is_admin:
        return True
    if p.source == "api" and p.username.startswith("api:") and p.can("write"):
        return True  # service-account keys (integrations, CI) may update any entry
    u = p.username.lower()
    return bool(u) and u in {(owner_username or "").lower(), (created_by or "").lower(),
                             normalise_user(owner_username or "")}

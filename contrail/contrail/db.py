"""Database models (SQLAlchemy 2). SQLite for trying it out, PostgreSQL for real use."""

from __future__ import annotations

import datetime as dt
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

from .settings import get_settings


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Entry(Base):
    """One catalog card: a tool, library, method, dataset... that someone built."""

    __tablename__ = "entries"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(String(300), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    problem_solved: Mapped[str] = mapped_column(Text, default="")
    inputs: Mapped[list] = mapped_column(JSON, default=list)
    outputs: Mapped[list] = mapped_column(JSON, default=list)
    owner_username: Mapped[str] = mapped_column(String(200), default="", index=True)
    owner_name: Mapped[str] = mapped_column(String(200), default="")
    owner_team: Mapped[str] = mapped_column(String(200), default="")
    links: Mapped[dict] = mapped_column(JSON, default=dict)          # repo, docs, demo, ...
    tags: Mapped[dict] = mapped_column(JSON, default=dict)           # discipline[], type, maturity, topics[]
    suggested_tags: Mapped[list] = mapped_column(JSON, default=list)  # AI ideas outside the taxonomy
    depends_on: Mapped[list] = mapped_column(JSON, default=list)      # other entry ids
    package_names: Mapped[list] = mapped_column(JSON, default=list)   # names others import it by (pip/npm/...)
    gitlab_project: Mapped[str | None] = mapped_column(String(300), index=True, nullable=True)
    gitlab_project_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    access_note: Mapped[str] = mapped_column(String(300), default="")  # e.g. "ITAR: summary only, see repo"
    # Who can see it: "common" = everyone; "restricted" = members of any tenant in `tenants` (+ owner, admins).
    visibility: Mapped[str] = mapped_column(String(20), default="common", index=True)
    tenants: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)  # draft | published | archived
    ai: Mapped[dict] = mapped_column(JSON, default=dict)               # drafted, model, fields, confirmed_by, ...
    embedding: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # Which AI connection and model made the embedding (vectors from different models can't be compared).
    embedding_key: Mapped[str] = mapped_column(String(300), default="")
    latest_release: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_by: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    published_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    last_activity_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)

    releases: Mapped[list["Release"]] = relationship(back_populates="entry", order_by="desc(Release.created_at)")
    usages: Mapped[list["Usage"]] = relationship(back_populates="entry", cascade="all, delete-orphan")


class Release(Base):
    __tablename__ = "releases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entry_id: Mapped[str | None] = mapped_column(ForeignKey("entries.id"), nullable=True, index=True)
    gitlab_project: Mapped[str] = mapped_column(String(300), index=True)
    gitlab_project_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tag: Mapped[str] = mapped_column(String(200))
    previous_tag: Mapped[str | None] = mapped_column(String(200), nullable=True)
    web_url: Mapped[str] = mapped_column(String(500), default="")
    compare_url: Mapped[str] = mapped_column(String(500), default="")
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    notes_md: Mapped[str] = mapped_column(Text, default="")
    risk: Mapped[str] = mapped_column(String(10), default="low")
    breaking: Mapped[bool] = mapped_column(Boolean, default=False)
    units_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)  # commits, files, MRs, additions...
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)  # pending|draft|published|failed
    error: Mapped[str] = mapped_column(Text, default="")
    approved_by: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, index=True)
    published_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)

    entry: Mapped[Entry | None] = relationship(back_populates="releases")

    __table_args__ = (UniqueConstraint("gitlab_project", "tag", name="uq_release_project_tag"),)


class Usage(Base):
    """'I use this': powers the 'used by N teams' count and targeted release alerts."""

    __tablename__ = "usages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entry_id: Mapped[str] = mapped_column(ForeignKey("entries.id"), index=True)
    username: Mapped[str] = mapped_column(String(200))
    team: Mapped[str] = mapped_column(String(200), default="")
    project: Mapped[str] = mapped_column(String(300), default="")  # e.g. their GitLab project
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual | scan
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)

    entry: Mapped[Entry] = relationship(back_populates="usages")

    __table_args__ = (UniqueConstraint("entry_id", "username", "project", name="uq_usage"),)


class Follow(Base):
    __tablename__ = "follows"

    username: Mapped[str] = mapped_column(String(200), primary_key=True)
    email: Mapped[str] = mapped_column(String(300), default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)        # e.g. ["discipline:cfd", "topics:meshing"]
    entries: Mapped[list] = mapped_column(JSON, default=list)     # follow specific entries' releases
    digest: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Tenant(Base):
    """A team or permission group. Restricted entries are visible only to its members."""

    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20), default="functional")  # functional | program | group
    description: Mapped[str] = mapped_column(Text, default="")
    # Hide the member list from non-members (e.g. a sensitive program). The tenant's name stays visible.
    private_members: Mapped[bool] = mapped_column(Boolean, default=False)
    # SSO/AD groups whose members belong to this tenant automatically (from X-Remote-Groups).
    sso_groups: Mapped[list] = mapped_column(JSON, default=list)
    # Optional Teams channel for this tenant's restricted releases (never posted to the common channel).
    teams_webhook_url: Mapped[str] = mapped_column(String(1000), default="")
    # SSO/AD groups whose members become this tenant's admins (they manage members).
    admin_sso_groups: Mapped[list] = mapped_column(JSON, default=list)
    # GitLab namespaces that hold this tenant's work, e.g. "programs/falcon". Projects under them use the
    # tenant's AI and their cards start restricted to the tenant.
    gitlab_groups: Mapped[list] = mapped_column(JSON, default=list)
    # Preferred AI connection for this tenant's restricted content (it must also be cleared for it).
    ai_connection: Mapped[str] = mapped_column(String(64), default="")
    # Defined in the directory file (config-as-code): read-only in the UI and API.
    managed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)


class AIConnection(Base):
    """An AI the org can use, and which restricted content it is cleared to process.
    Secrets are never stored: `api_key_env` names an environment variable (AI_KEY_...)."""

    __tablename__ = "ai_connections"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    # env = the AI configured by LLM_PROVIDER etc. (the "default" row); litellm | azure | fake | off
    provider: Mapped[str] = mapped_column(String(20), default="litellm")
    endpoint: Mapped[str] = mapped_column(String(500), default="")
    model: Mapped[str] = mapped_column(String(200), default="")          # chat model / Azure deployment
    embedding_model: Mapped[str] = mapped_column(String(200), default="")  # empty = keyword search only
    api_version: Mapped[str] = mapped_column(String(40), default="")
    api_key_env: Mapped[str] = mapped_column(String(80), default="")      # empty for Azure = Entra ID
    cleared_for: Mapped[list] = mapped_column(JSON, default=list)          # tenant ids whose restricted data it may see
    cleared_for_all: Mapped[bool] = mapped_column(Boolean, default=False)  # any restricted content
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str] = mapped_column(Text, default="")                   # e.g. "Approved for Falcon CUI, enclave B"
    managed: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class TenantMember(Base):
    __tablename__ = "tenant_members"

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    username: Mapped[str] = mapped_column(String(200), primary_key=True)
    role: Mapped[str] = mapped_column(String(20), default="member")  # member | admin (can manage members)
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual | sso (synced on each SSO request)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200))
    prefix: Mapped[str] = mapped_column(String(16), index=True)
    key_hash: Mapped[str] = mapped_column(String(128))
    scopes: Mapped[list] = mapped_column(JSON, default=list)  # read, write, ai, admin
    tenants: Mapped[list] = mapped_column(JSON, default=list)  # restricted tenants this key may see
    created_by: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    last_used_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class Job(Base):
    """Durable background work: release summaries, AI drafts, digests. Survives restarts."""

    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(50), index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)  # pending|running|done|failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    error: Mapped[str] = mapped_column(Text, default="")
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    dedupe_key: Mapped[str | None] = mapped_column(String(300), nullable=True, index=True)
    run_after: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class WebhookSubscription(Base):
    """Outbound webhooks so other tools can react to Contrail events."""

    __tablename__ = "webhook_subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(500))
    secret: Mapped[str] = mapped_column(String(200))
    events: Mapped[list] = mapped_column(JSON, default=list)  # [] = all events
    tenants: Mapped[list] = mapped_column(JSON, default=list)  # restricted events are only sent for these tenants
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    last_status: Mapped[str] = mapped_column(String(200), default="")
    failures: Mapped[int] = mapped_column(Integer, default=0)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor: Mapped[str] = mapped_column(String(200), default="")
    action: Mapped[str] = mapped_column(String(100))
    target: Mapped[str] = mapped_column(String(300), default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow, index=True)


class State(Base):
    __tablename__ = "state"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON, nullable=True)


# --------------------------------------------------------------------------- engine

_engine = None
_SessionLocal: sessionmaker | None = None


def init_engine(url: str | None = None):
    global _engine, _SessionLocal
    url = url or get_settings().database_url
    kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        path = url.split("///", 1)[-1]
        if path and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    _engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(_engine, "connect")
        def _sqlite_pragmas(dbapi_con, _):  # pragma: no cover - trivial
            cur = dbapi_con.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()
    Base.metadata.create_all(_engine)
    _add_missing_columns(_engine)
    _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


JSON_LIST_COLUMNS = ("tenants", "admin_sso_groups", "gitlab_groups", "cleared_for")


def _add_missing_columns(engine) -> None:
    """Tiny forward-only migration: add columns that newer versions introduced.
    (For bigger changes, switch to Alembic; this covers 'new nullable/defaulted column'.)"""
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    with engine.begin() as con:
        for table in Base.metadata.sorted_tables:
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in have:
                    continue
                ddl_type = col.type.compile(dialect=engine.dialect)
                default = ""
                if isinstance(col.type, JSON):
                    default = " DEFAULT '[]'" if col.name in JSON_LIST_COLUMNS else ""
                elif col.default is not None and isinstance(getattr(col.default, "arg", None), (str, int, bool)):
                    v = col.default.arg
                    if isinstance(v, bool):
                        default = " DEFAULT TRUE" if v else " DEFAULT FALSE"
                    elif isinstance(v, str):
                        default = f" DEFAULT '{v}'"
                    else:
                        default = f" DEFAULT {int(v)}"
                con.execute(text(f'ALTER TABLE {table.name} ADD COLUMN {col.name} {ddl_type}{default}'))


def get_engine():
    if _engine is None:
        init_engine()
    return _engine


@contextmanager
def session_scope() -> Iterator[Session]:
    if _SessionLocal is None:
        init_engine()
    assert _SessionLocal is not None
    s = _SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def get_session() -> Iterator[Session]:
    """FastAPI dependency."""
    with session_scope() as s:
        yield s


def audit(s: Session, actor: str, action: str, target: str = "", **detail: Any) -> None:
    s.add(AuditLog(actor=actor or "", action=action, target=target, detail=detail))


def get_state(s: Session, key: str, default: Any = None) -> Any:
    row = s.get(State, key)
    return row.value if row else default


def set_state(s: Session, key: str, value: Any) -> None:
    row = s.get(State, key)
    if row:
        row.value = value
    else:
        s.add(State(key=key, value=value))

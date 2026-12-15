"""Settings come from environment variables (or a .env file). See .env.example."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

PKG = Path(__file__).resolve().parent
ROOT = PKG.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader so a plain `uvicorn` start picks up local settings."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(Path(os.environ.get("CONTRAIL_ENV_FILE", ROOT / ".env")))


def _env(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name)
    return v if v not in (None, "") else default


def _bool(name: str, default: bool) -> bool:
    v = _env(name)
    return default if v is None else v.strip().lower() in ("1", "true", "yes", "on")


def _list(name: str) -> list[str]:
    return [x.strip() for x in (_env(name, "") or "").split(",") if x.strip()]


@dataclass
class Settings:
    app_title: str = field(default_factory=lambda: _env("CONTRAIL_TITLE", "Contrail"))
    org_name: str = field(default_factory=lambda: _env("CONTRAIL_ORG", "Engineering"))
    public_url: str = field(default_factory=lambda: (_env("CONTRAIL_PUBLIC_URL", "http://localhost:8000") or "").rstrip("/"))
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL", f"sqlite:///{ROOT / 'data' / 'contrail.sqlite3'}"))
    taxonomy_file: Path = field(default_factory=lambda: Path(_env("CONTRAIL_TAXONOMY", str(ROOT / "config" / "taxonomy.yaml"))))

    # ---- identity ---------------------------------------------------------------
    # Header your reverse proxy (Apache/nginx doing SSO, LDAP or Kerberos) sets to the
    # signed-in user. Only trusted when the request comes from trusted_proxies.
    trusted_user_header: str = field(default_factory=lambda: _env("CONTRAIL_TRUSTED_USER_HEADER", "X-Remote-User"))
    # Header with the user's SSO/AD groups (comma or semicolon separated), mapped to tenants.
    trusted_groups_header: str = field(default_factory=lambda: _env("CONTRAIL_TRUSTED_GROUPS_HEADER", "X-Remote-Groups"))
    # Restricted (tenant-only) entries need a verified identity (SSO proxy or API key), never the
    # honour-system browser header. Only set false on a dev box.
    restricted_requires_sso: bool = field(default_factory=lambda: _bool("CONTRAIL_RESTRICTED_REQUIRES_SSO", True))
    # SSO/AD groups whose members are Contrail admins (e.g. your DevOps group). Only via the trusted proxy.
    admin_groups: list = field(default_factory=lambda: [g.strip().lower() for g in _env("CONTRAIL_ADMIN_GROUPS", "").replace(";", ",").split(",") if g.strip()])
    # Config-as-code: teams, programs, AD groups and AI connections in a YAML file, applied at startup.
    directory_file: str = field(default_factory=lambda: _env("CONTRAIL_DIRECTORY_FILE", ""))
    # true = teams/programs and AI connections can only change through the directory file.
    directory_locked: bool = field(default_factory=lambda: _bool("CONTRAIL_DIRECTORY_LOCKED", False))
    trusted_proxies: list[str] = field(default_factory=lambda: _list("CONTRAIL_TRUSTED_PROXIES") or ["127.0.0.1", "::1"])
    email_domain: str = field(default_factory=lambda: _env("CONTRAIL_EMAIL_DOMAIN", "") or "")
    # Same honour-system header Elsewhere uses (X-OOO-User) for closed networks without SSO.
    allow_browser_identity: bool = field(default_factory=lambda: _bool("CONTRAIL_ALLOW_BROWSER_IDENTITY", True))
    admins: list[str] = field(default_factory=lambda: [a.lower() for a in _list("CONTRAIL_ADMINS")])
    cors_origins: list[str] = field(default_factory=lambda: _list("CONTRAIL_CORS_ORIGINS"))
    # Bootstrap API key (e.g. for CI). Prefer `contrail api-key create` which stores a hash.
    bootstrap_api_key: str | None = field(default_factory=lambda: _env("CONTRAIL_BOOTSTRAP_API_KEY"))

    # ---- LLM ----------------------------------------------------------------------
    llm_provider: str = field(default_factory=lambda: _env("LLM_PROVIDER", "litellm"))  # litellm | azure | fake | off
    llm_model: str | None = field(default_factory=lambda: _env("LLM_MODEL"))
    llm_temperature: float = field(default_factory=lambda: float(_env("LLM_TEMPERATURE", "0.2")))
    llm_max_input_chars: int = field(default_factory=lambda: int(_env("LLM_MAX_INPUT_CHARS", "80000")))
    llm_timeout: float = field(default_factory=lambda: float(_env("LLM_TIMEOUT", "120")))
    embedding_model: str | None = field(default_factory=lambda: _env("EMBEDDING_MODEL"))  # empty = keyword search only
    litellm_base_url: str | None = field(default_factory=lambda: _env("LITELLM_BASE_URL"))
    litellm_api_key: str | None = field(default_factory=lambda: _env("LITELLM_API_KEY"))
    azure_endpoint: str | None = field(default_factory=lambda: _env("AZURE_OPENAI_ENDPOINT"))
    azure_api_key: str | None = field(default_factory=lambda: _env("AZURE_OPENAI_API_KEY"))
    azure_api_version: str = field(default_factory=lambda: _env("AZURE_OPENAI_API_VERSION", "2024-10-21"))
    azure_deployment: str | None = field(default_factory=lambda: _env("AZURE_OPENAI_DEPLOYMENT"))
    azure_embedding_deployment: str | None = field(default_factory=lambda: _env("AZURE_OPENAI_EMBEDDING_DEPLOYMENT"))
    # Corporate CA bundle for TLS. Falls back to SSL_CERT_FILE (set in the Docker image).
    ca_bundle: str | None = field(default_factory=lambda: _env("CONTRAIL_CA_BUNDLE") or _env("SSL_CERT_FILE"))

    # ---- GitLab -------------------------------------------------------------------
    gitlab_url: str = field(default_factory=lambda: (_env("GITLAB_URL", "https://gitlab.example.com") or "").rstrip("/"))
    gitlab_token: str | None = field(default_factory=lambda: _env("GITLAB_TOKEN"))
    gitlab_webhook_secret: str | None = field(default_factory=lambda: _env("GITLAB_WEBHOOK_SECRET"))
    # Semver-ish tags count as releases; anything else (e.g. "test-foo") is ignored.
    release_tag_pattern: str = field(default_factory=lambda: _env("RELEASE_TAG_PATTERN", r"^v?\d+\.\d+(\.\d+)?([-+][0-9A-Za-z.\-]+)?$"))
    # draft: maintainer approves in Contrail first. publish: write GitLab release notes immediately.
    release_notes_mode: str = field(default_factory=lambda: _env("RELEASE_NOTES_MODE", "draft"))
    track_untracked_projects: bool = field(default_factory=lambda: _bool("TRACK_UNTRACKED_PROJECTS", True))
    open_dependent_issues: bool = field(default_factory=lambda: _bool("OPEN_DEPENDENT_ISSUES", False))

    # ---- notifications ---------------------------------------------------------------
    teams_webhook_url: str | None = field(default_factory=lambda: _env("TEAMS_WEBHOOK_URL"))
    digest_weekday: int = field(default_factory=lambda: int(_env("DIGEST_WEEKDAY", "0")))  # 0 = Monday
    digest_hour: int = field(default_factory=lambda: int(_env("DIGEST_HOUR", "7")))

    # ---- background worker ----------------------------------------------------------------
    run_worker: bool = field(default_factory=lambda: _bool("CONTRAIL_RUN_WORKER", True))  # in-process worker + scheduler
    worker_poll_seconds: float = field(default_factory=lambda: float(_env("CONTRAIL_WORKER_POLL_SECONDS", "3")))
    stale_after_days: int = field(default_factory=lambda: int(_env("STALE_AFTER_DAYS", "365")))

    @property
    def chat_model(self) -> str:
        if self.llm_provider == "azure":
            return self.azure_deployment or self.llm_model or "unset"
        return self.llm_model or "unset"

    @property
    def embed_model(self) -> str | None:
        if self.llm_provider == "azure":
            return self.azure_embedding_deployment or self.embedding_model
        return self.embedding_model

    @property
    def ai_enabled(self) -> bool:
        return self.llm_provider not in ("off", "", None)


@lru_cache
def get_settings() -> Settings:
    return Settings()

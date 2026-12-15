"""Request/response models. These drive the OpenAPI spec at /api/docs."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class Tags(BaseModel):
    discipline: list[str] = []
    type: Optional[str] = None
    maturity: Optional[str] = None
    topics: list[str] = []


class EntryBase(BaseModel):
    name: Optional[str] = Field(None, max_length=200, examples=["Wind tunnel CSV converter"])
    summary: Optional[str] = Field(None, max_length=300, examples=["Converts tunnel CSV exports to the standard HDF5 layout"])
    description: Optional[str] = None
    problem_solved: Optional[str] = None
    inputs: Optional[list[str]] = None
    outputs: Optional[list[str]] = None
    owner_username: Optional[str] = None
    owner_name: Optional[str] = None
    owner_team: Optional[str] = None
    links: Optional[dict[str, str]] = Field(
        None, description="Label → http(s) URL. Well-known labels: `launch` (open or run the tool), `repo`, `docs`; "
                          "any other label is shown as-is.",
        examples=[{"launch": "https://tools.example.com/wt-convert", "repo": "https://gitlab.example.com/aero/wt-convert",
                   "docs": "https://confluence.example.com/display/AERO/wt-convert"}])
    tags: Optional[Tags] = None
    depends_on: Optional[list[str]] = None
    visibility: Optional[Literal["common", "restricted"]] = Field(
        None, description="common = everyone can see it; restricted = only members of `tenants` (plus owner and admins)")
    tenants: Optional[list[str]] = Field(None, description="Team/program ids that can see a restricted entry",
                                         examples=[["gnc", "program-falcon"]])
    package_names: Optional[list[str]] = None
    gitlab_project: Optional[str] = Field(None, examples=["aero/tools/wt-convert"])
    access_note: Optional[str] = Field(None, max_length=300, examples=["Export controlled: summary only, see repo"])


class EntryCreate(EntryBase):
    name: str = Field(..., min_length=1, max_length=200)
    id: Optional[str] = Field(None, description="Optional slug; generated from the name if omitted")
    publish: bool = Field(False, description="Publish now instead of saving a draft")
    ai: Optional[dict[str, Any]] = Field(None, description="Pass through the `ai` block from /ai/draft to keep provenance")
    suggested_tags: Optional[list[str]] = None
    gitlab_project_id: Optional[int] = None


class EntryPatch(EntryBase):
    pass


class LatestRelease(BaseModel):
    model_config = ConfigDict(extra="allow")
    tag: str
    date: Optional[str] = None
    headline: str = ""
    risk: str = "low"
    breaking: bool = False
    url: str = ""


class Entry(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    name: str
    summary: str = ""
    description: str = ""
    problem_solved: str = ""
    inputs: list[str] = []
    outputs: list[str] = []
    owner_username: str = ""
    owner_name: str = ""
    owner_team: str = ""
    links: dict[str, Any] = {}
    ai_route: Optional[dict[str, Any]] = Field(None, description="Which AI may read this entry (detail view only)")
    visibility: str = "common"
    tenants: list[str] = []
    tags: dict[str, Any] = {}
    suggested_tags: list[str] = []
    depends_on: list[str] = []
    package_names: list[str] = []
    gitlab_project: Optional[str] = None
    access_note: str = ""
    status: Literal["draft", "published", "archived"]
    ai: dict[str, Any] = {}
    latest_release: Optional[dict[str, Any]] = None
    usage_count: int = 0
    usage_teams: int = 0
    created_by: str = ""
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    published_at: Optional[str] = None
    can_edit: bool = False


class SearchHit(BaseModel):
    score: float
    entry: Entry


class SearchResponse(BaseModel):
    total: int
    limit: int
    offset: int
    semantic: bool = Field(description="Whether embeddings were used for this query")
    results: list[SearchHit]


class DraftRequest(BaseModel):
    text: Optional[str] = Field(None, description="Pasted notes, a Confluence export, slide text...")
    gitlab_project: Optional[str] = Field(None, description="'group/project' path or numeric id")
    context: Optional[str] = None
    save: bool = Field(False, description="Save the result as a draft entry owned by the caller")
    tenants: list[str] = Field([], description="Who this is for: restricted to these teams/programs, drafted by an AI "
                                               "cleared for them. Empty = everyone (or the project's GitLab group mapping).")


class DraftResponse(BaseModel):
    draft: dict[str, Any]
    similar: list[SearchHit]
    entry_id: Optional[str] = None
    source: dict[str, Any] = {}
    ai: dict[str, Any] = Field({}, description="Which AI connection drafted it")


class TextRequest(BaseModel):
    text: str = Field(..., min_length=3)
    tenants: list[str] = Field([], description="If the text belongs to these teams/programs, only an AI cleared for them reads it")


class SimilarRequest(BaseModel):
    text: str = Field(..., min_length=3)
    exclude_id: Optional[str] = None
    limit: int = Field(5, ge=1, le=20)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=3, examples=["Does anyone have a script to convert wind tunnel data to our standard format?"])
    limit: int = Field(8, ge=1, le=20)
    tenant: Optional[str] = Field(None, description="Ask within one team/program: its AI reads its restricted cards too")


class AskResponse(BaseModel):
    answer: str
    entries: list[Entry]
    ai: bool
    ai_connection: Optional[str] = Field(None, description="Name of the AI that read the matches")
    not_read: int = Field(0, description="Matches shown but not given to the AI (not cleared for them)")


class Release(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int
    entry_id: Optional[str]
    entry_name: Optional[str] = None
    gitlab_project: str
    tag: str
    previous_tag: Optional[str]
    web_url: str
    compare_url: str
    summary: dict[str, Any]
    notes_md: str
    risk: str
    breaking: bool
    units_flag: bool
    stats: dict[str, Any]
    status: str
    error: str = ""
    approved_by: str = ""
    created_at: Optional[str]
    published_at: Optional[str]
    can_approve: bool = False


class ReleaseTrigger(BaseModel):
    project: str = Field(..., description="'group/project' path or numeric id")
    tag: str


class ApproveRequest(BaseModel):
    notes_md: Optional[str] = Field(None, description="Edited notes; omit to approve as drafted")


class Follows(BaseModel):
    tags: list[str] = Field([], examples=[["discipline:cfd", "topics:meshing"]])
    entries: list[str] = []
    digest: bool = True
    email: Optional[str] = None


class UsageIn(BaseModel):
    team: str = ""
    project: str = ""


class WebhookIn(BaseModel):
    name: str
    url: str = Field(..., pattern=r"^https?://")
    events: list[str] = Field([], description="Empty = all events")
    secret: Optional[str] = Field(None, description="Generated if omitted; used for X-Contrail-Signature")
    tenants: list[str] = Field([], description="Also receive events about entries restricted to these tenants")


class WebhookOut(BaseModel):
    id: int
    name: str
    url: str
    events: list[str]
    active: bool
    last_status: str
    failures: int
    secret: Optional[str] = None


class ApiKeyIn(BaseModel):
    name: str
    scopes: list[Literal["read", "write", "ai", "admin", "impersonate"]] = ["read"]
    tenants: list[str] = Field([], description="Restricted content this key may see (a service acting for a team)")


class TenantIn(BaseModel):
    id: str = Field(..., examples=["gnc"])
    name: str = Field(..., examples=["Guidance, Navigation & Control"])
    kind: Literal["functional", "program", "group"] = "functional"
    description: Optional[str] = ""
    private_members: bool = Field(False, description="Hide the member list from non-members")
    sso_groups: list[str] = Field([], description="SSO/AD groups whose members are synced in on sign-in")
    teams_webhook_url: Optional[str] = Field("", description="Teams channel for this tenant's restricted announcements")
    admin_sso_groups: list[str] = Field([], description="SSO/AD groups whose members become this tenant's admins")
    gitlab_groups: list[str] = Field([], description="GitLab namespaces holding this tenant's work, e.g. programs/falcon")
    ai_connection: Optional[str] = Field("", description="Preferred AI connection for this tenant's restricted content")


class TenantPatch(BaseModel):
    name: Optional[str] = None
    kind: Optional[Literal["functional", "program", "group"]] = None
    description: Optional[str] = None
    private_members: Optional[bool] = None
    sso_groups: Optional[list[str]] = None
    teams_webhook_url: Optional[str] = None
    admin_sso_groups: Optional[list[str]] = None
    gitlab_groups: Optional[list[str]] = None
    ai_connection: Optional[str] = None


class AIConnectionIn(BaseModel):
    id: str = Field(..., examples=["falcon-enclave"])
    name: str = Field(..., examples=["Falcon enclave (Azure OpenAI)"])
    provider: Literal["litellm", "azure", "fake", "off"] = "litellm"
    endpoint: str = Field("", examples=["https://falcon-aoai.openai.azure.us"])
    model: str = Field("", description="Model name, or the Azure deployment")
    embedding_model: str = Field("", description="Empty = keyword search only for this AI's content")
    api_version: str = ""
    api_key_env: str = Field("", description="Name of an environment variable starting AI_KEY_. Keys are never stored.")
    cleared_for: list[str] = Field([], description="Teams/programs whose restricted content this AI may read")
    cleared_for_all: bool = Field(False, description="May read any restricted content")
    enabled: bool = True
    notes: str = Field("", examples=["Approved for Falcon CUI, ATO 2026-114"])


class AIConnectionPatch(BaseModel):
    name: Optional[str] = None
    provider: Optional[Literal["litellm", "azure", "fake", "off"]] = None
    endpoint: Optional[str] = None
    model: Optional[str] = None
    embedding_model: Optional[str] = None
    api_version: Optional[str] = None
    api_key_env: Optional[str] = None
    cleared_for: Optional[list[str]] = None
    cleared_for_all: Optional[bool] = None
    enabled: Optional[bool] = None
    notes: Optional[str] = None


class MemberIn(BaseModel):
    role: Literal["member", "admin"] = "member"


class ApiKeyOut(BaseModel):
    id: int
    name: str
    prefix: str
    scopes: list[str]
    created_by: str
    created_at: Optional[str]
    last_used_at: Optional[str]
    revoked: bool
    key: Optional[str] = Field(None, description="Only returned once, at creation")


class GroupImport(BaseModel):
    group: str = Field(..., description="GitLab group path; every project in it gets an AI-drafted card")
    include_subgroups: bool = True

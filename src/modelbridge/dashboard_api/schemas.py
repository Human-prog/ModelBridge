"""Pydantic v2 schemas for the versioned dashboard API.

The schemas in this module are the stable contract between the dashboard
frontend and the backend.  Input models reject unknown fields
(``extra="forbid"``) so a typo in a payload fails loudly instead of being
silently ignored.  Output models allow additional fields so the backend can
add metadata without breaking older clients.

Every list response is wrapped in :class:`ListEnvelope` and every single
resource response in :class:`DataEnvelope`.  Errors use
:class:`ErrorEnvelope`; see :mod:`modelbridge.dashboard_api.errors`.
"""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class StrictModel(BaseModel):
    """Base for request models: unknown fields are rejected."""

    model_config = ConfigDict(extra="forbid")


class ResourceModel(BaseModel):
    """Base for response models: unknown fields are preserved."""

    model_config = ConfigDict(extra="allow")


class PaginationMeta(BaseModel):
    """Pagination metadata returned with every list response."""

    limit: int = Field(ge=1, le=200)
    offset: int = Field(ge=0)
    total: int = Field(ge=0)
    has_more: bool
    next_cursor: str | None = None


class ListEnvelope(BaseModel, Generic[T]):
    """Envelope for list responses."""

    data: list[T]
    pagination: PaginationMeta
    request_id: str | None = None


class DataEnvelope(BaseModel, Generic[T]):
    """Envelope for single-resource responses."""

    data: T
    request_id: str | None = None


class DeletedEnvelope(BaseModel):
    """Envelope for successful deletions."""

    data: dict[str, Any]
    request_id: str | None = None


class ErrorDetail(BaseModel):
    """Machine-readable error payload."""

    code: str
    message: str
    request_id: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorEnvelope(BaseModel):
    """Uniform error envelope."""

    error: ErrorDetail


class HealthOut(ResourceModel):
    """Liveness/readiness payload."""

    status: str
    api_version: str
    server_time: str
    storage: str = "unknown"


# ---------------------------------------------------------------------------
# Business management
# ---------------------------------------------------------------------------


class BusinessOut(ResourceModel):
    id: str
    tenant_id: str
    name: str
    slug: str | None = None
    description: str = ""
    instructions: str = ""
    status: str = "active"
    owner_id: str | None = None
    created_at: str
    updated_at: str


class BusinessCreate(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str | None = Field(default=None, max_length=100)
    description: str = Field(default="", max_length=2000)
    instructions: str = Field(default="", max_length=20000)
    owner_id: str | None = None


class BusinessUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    instructions: str | None = Field(default=None, max_length=20000)
    status: str | None = Field(default=None, pattern="^(active|archived)$")


# ---------------------------------------------------------------------------
# Workspaces and members
# ---------------------------------------------------------------------------


class WorkspaceOut(ResourceModel):
    id: str
    tenant_id: str
    name: str
    description: str = ""
    status: str = "active"
    owner_id: str | None = None
    created_at: str
    updated_at: str


class WorkspaceCreate(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    owner_id: str | None = None


class WorkspaceUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    status: str | None = Field(default=None, pattern="^(active|archived)$")


class MemberOut(ResourceModel):
    id: str
    tenant_id: str
    workspace_id: str | None = None
    user_id: str
    role: str = "member"
    status: str = "active"
    email: str | None = None
    display_name: str | None = None
    created_at: str
    updated_at: str


class MemberCreate(StrictModel):
    user_id: str = Field(min_length=1, max_length=200)
    role: str = Field(default="member", pattern="^(owner|admin|member|viewer)$")
    email: str | None = Field(default=None, max_length=320)
    display_name: str | None = Field(default=None, max_length=200)


class MemberUpdate(StrictModel):
    role: str | None = Field(default=None, pattern="^(owner|admin|member|viewer)$")
    status: str | None = Field(default=None, pattern="^(active|suspended)$")
    email: str | None = Field(default=None, max_length=320)
    display_name: str | None = Field(default=None, max_length=200)


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------


class ProjectOut(ResourceModel):
    id: str
    tenant_id: str | None = None
    business_id: str | None = None
    workspace_id: str | None = None
    name: str
    description: str = ""
    stage: str = "plan"
    status: str = "active"
    created_at: str
    updated_at: str


class ProjectCreate(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    business_id: str | None = None
    workspace_id: str | None = None
    stage: str = Field(
        default="plan", pattern="^(plan|design|develop|validate|deploy|operate|grow)$"
    )


class ProjectUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    business_id: str | None = None
    workspace_id: str | None = None
    stage: str | None = Field(
        default=None, pattern="^(plan|design|develop|validate|deploy|operate|grow)$"
    )
    status: str | None = Field(default=None, pattern="^(active|archived)$")


# ---------------------------------------------------------------------------
# Integrations, providers and models
# ---------------------------------------------------------------------------


class IntegrationOut(ResourceModel):
    integration_id: str
    name: str
    version: str = "1.0.0"
    integration_type: str = "custom"
    capabilities: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)
    auth_scheme: str = "none"
    supported_operations: list[str] = Field(default_factory=list)
    enabled: bool = False
    tenant_id: str | None = None
    health: str = "unknown"


class IntegrationCreate(StrictModel):
    integration_id: str | None = Field(default=None, max_length=120)
    name: str = Field(min_length=1, max_length=200)
    version: str = Field(default="1.0.0", max_length=40)
    integration_type: str = Field(default="custom", max_length=80)
    capabilities: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)
    auth_scheme: str = Field(default="none", max_length=80)
    supported_operations: list[str] = Field(default_factory=list)


class IntegrationUpdate(StrictModel):
    enabled: bool | None = None
    capabilities: list[str] | None = None


class ProviderOut(ResourceModel):
    provider_id: str
    name: str = ""
    status: str = "unknown"
    models: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)


class ModelOut(ResourceModel):
    id: str
    provider: str = "unknown"
    name: str = ""
    context_window: int | None = None
    capabilities: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Agents and workforce
# ---------------------------------------------------------------------------


class AgentOut(ResourceModel):
    id: str
    tenant_id: str | None = None
    project_id: str | None = None
    name: str
    type: str = "generic"
    status: str = "created"
    health_status: str = "unknown"
    last_heartbeat: str | None = None
    owner_id: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    created_at: str
    updated_at: str


class AgentCreate(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    type: str = Field(default="generic", max_length=80)
    project_id: str | None = None
    owner_id: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class AgentUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    type: str | None = Field(default=None, max_length=80)
    status: str | None = Field(default=None, max_length=40)
    project_id: str | None = None
    config: dict[str, Any] | None = None


class HeartbeatIn(StrictModel):
    status: str = Field(default="healthy", pattern="^(healthy|degraded|unhealthy|offline)$")


class WorkforceOut(ResourceModel):
    total: int
    healthy: int
    degraded: int
    offline: int
    agents: list[AgentOut] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Context
# ---------------------------------------------------------------------------


class ContextPackageOut(ResourceModel):
    id: str
    tenant_id: str
    name: str
    source: str = "manual"
    format: str = "text"
    content_hash: str = ""
    size_bytes: int = 0
    provenance: dict[str, Any] = Field(default_factory=dict)
    created_at: str
    updated_at: str


class ContextPackageCreate(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    content: str = Field(default="", max_length=1_000_000)
    source: str = Field(default="manual", max_length=120)
    format: str = Field(default="text", pattern="^(text|json|markdown|yaml|xml)$")
    provenance: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Workflows and executions
# ---------------------------------------------------------------------------


class WorkflowOut(ResourceModel):
    id: str
    tenant_id: str | None = None
    project_id: str | None = None
    name: str
    status: str = "draft"
    steps: list[dict[str, Any]] = Field(default_factory=list)
    created_at: str
    updated_at: str


class WorkflowCreate(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    steps: list[dict[str, Any]] = Field(min_length=1)
    project_id: str | None = None


class WorkflowUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    steps: list[dict[str, Any]] | None = Field(default=None, min_length=1)
    status: str | None = Field(default=None, pattern="^(draft|active|paused|archived)$")


class ExecutionOut(ResourceModel):
    id: str
    tenant_id: str | None = None
    workflow_id: str
    status: str = "queued"
    input: dict[str, Any] = Field(default_factory=dict)
    output: dict[str, Any] | None = None
    error: str | None = None
    created_at: str
    updated_at: str


class ExecutionCreate(StrictModel):
    workflow_id: str = Field(min_length=1, max_length=120)
    input: dict[str, Any] = Field(default_factory=dict)


class ExecutionTransition(StrictModel):
    status: str = Field(pattern="^(running|completed|failed|paused|cancelled)$")
    output: dict[str, Any] | None = None
    error: str | None = Field(default=None, max_length=4000)


# ---------------------------------------------------------------------------
# Approvals and permissions
# ---------------------------------------------------------------------------


class ApprovalOut(ResourceModel):
    id: str
    tenant_id: str
    action: str
    resource_type: str | None = None
    resource_id: str | None = None
    requested_by: str
    status: str = "pending"
    reason: str = ""
    decided_by: str | None = None
    decided_at: str | None = None
    expires_at: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str
    updated_at: str


class ApprovalCreate(StrictModel):
    action: str = Field(min_length=1, max_length=120)
    resource_type: str | None = Field(default=None, max_length=120)
    resource_id: str | None = Field(default=None, max_length=200)
    reason: str = Field(default="", max_length=4000)
    expires_at: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ApprovalDecision(StrictModel):
    reason: str = Field(default="", max_length=4000)


class PermissionPolicyOut(ResourceModel):
    action: str
    decision: str
    scopes: list[str] = Field(default_factory=list)
    mutable: bool = True


class PermissionPolicyUpdate(StrictModel):
    decision: str = Field(pattern="^(allow|ask|deny)$")
    scopes: list[str] = Field(default_factory=list)


class EffectivePermissionOut(ResourceModel):
    principal_id: str
    tenant_id: str
    role: str
    permissions: list[PermissionPolicyOut] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Business connections
# ---------------------------------------------------------------------------


class ConnectionOut(ResourceModel):
    id: str
    tenant_id: str
    name: str
    provider: str
    category: str = "custom"
    status: str = "configured"
    credential_ref: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    last_checked_at: str | None = None
    created_at: str
    updated_at: str


class ConnectionCreate(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    provider: str = Field(min_length=1, max_length=120)
    category: str = Field(default="custom", max_length=80)
    credential_ref: str | None = Field(default=None, max_length=200)
    config: dict[str, Any] = Field(default_factory=dict)


class ConnectionUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    category: str | None = Field(default=None, max_length=80)
    status: str | None = Field(default=None, pattern="^(configured|connected|error|disabled)$")
    credential_ref: str | None = Field(default=None, max_length=200)
    config: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# Audit, observability, usage and settings
# ---------------------------------------------------------------------------


class AuditOut(ResourceModel):
    id: str
    tenant_id: str | None = None
    action: str
    actor: str | None = None
    target_type: str | None = None
    target_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class AuditCreate(StrictModel):
    action: str = Field(min_length=1, max_length=200)
    target_type: str | None = Field(default=None, max_length=120)
    target_id: str | None = Field(default=None, max_length=200)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ObservabilityOut(ResourceModel):
    status: str
    server_time: str
    metrics: dict[str, Any] = Field(default_factory=dict)
    storage: dict[str, Any] = Field(default_factory=dict)
    integrations: dict[str, Any] = Field(default_factory=dict)
    events: dict[str, Any] = Field(default_factory=dict)


class UsageRecordOut(ResourceModel):
    id: str
    tenant_id: str
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0
    recorded_at: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class UsageRecordCreate(StrictModel):
    provider: str = Field(min_length=1, max_length=120)
    model: str = Field(min_length=1, max_length=200)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0.0, ge=0)
    recorded_at: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class UsageSummaryOut(ResourceModel):
    total_requests: int = 0
    total_tokens: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_cost_usd: float = 0.0
    by_provider: list[dict[str, Any]] = Field(default_factory=list)
    by_model: list[dict[str, Any]] = Field(default_factory=list)


class SettingsOut(ResourceModel):
    tenant_id: str
    display_name: str = ""
    default_workspace_id: str | None = None
    approval_mode: str = "ask"
    audit_retention_days: int = 90
    notifications: dict[str, Any] = Field(default_factory=dict)
    feature_flags: dict[str, Any] = Field(default_factory=dict)
    updated_at: str


class SettingsUpdate(StrictModel):
    display_name: str | None = Field(default=None, max_length=200)
    default_workspace_id: str | None = None
    approval_mode: str | None = Field(default=None, pattern="^(allow|ask|deny)$")
    audit_retention_days: int | None = Field(default=None, ge=1, le=3650)
    notifications: dict[str, Any] | None = None
    feature_flags: dict[str, Any] | None = None


class EventOut(ResourceModel):
    id: str
    tenant_id: str
    type: str
    resource_type: str | None = None
    resource_id: str | None = None
    actor: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class OverviewOut(ResourceModel):
    tenant_id: str
    generated_at: str
    counts: dict[str, int] = Field(default_factory=dict)
    execution_status: dict[str, int] = Field(default_factory=dict)
    agent_health: dict[str, int] = Field(default_factory=dict)
    pending_approvals: int = 0
    enabled_integrations: int = 0
    recent_activity: list[AuditOut] = Field(default_factory=list)
    health: dict[str, Any] = Field(default_factory=dict)

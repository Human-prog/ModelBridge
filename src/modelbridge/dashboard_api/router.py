"""HTTP request routing for the versioned dashboard API (``/api/v1``).

The router is framework-agnostic: :meth:`DashboardRouter.dispatch` accepts a
plain :class:`ApiRequest` and returns an :class:`ApiResponse`.  This keeps the
versioned layer testable without sockets and lets the existing local API
server mount it with a few lines of glue.

Conventions implemented here:

* path parameters in braces (``/businesses/{id}``),
* list endpoints share pagination (``limit``, ``offset``, ``cursor``),
  sorting (``sort``, ``order``), filtering (``filter[field]=value``) and
  search (``q``),
* write endpoints accept an ``Idempotency-Key`` header; a successful
  response is stored per tenant/principal and replayed on retry,
* unknown request fields are rejected with ``422 VALIDATION_FAILED``,
* all errors use the uniform error envelope with a correlation ID,
* authorization is default-deny based on the caller's tenant role.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, ValidationError

from modelbridge.api.middleware.tenant_context import TenantContext
from modelbridge.auth import Principal
from modelbridge.dashboard_api.auth import (
    ROLE_RANK,
    PrincipalContext,
    resolve_principal_context,
)
from modelbridge.dashboard_api.errors import (
    BadRequest,
    DashboardAPIError,
    NotFound,
    ValidationFailed,
)
from modelbridge.dashboard_api.schemas import (
    AgentCreate,
    AgentOut,
    AgentUpdate,
    ApprovalCreate,
    ApprovalDecision,
    ApprovalOut,
    AuditCreate,
    AuditOut,
    BusinessCreate,
    BusinessOut,
    BusinessUpdate,
    ConnectionCreate,
    ConnectionOut,
    ConnectionUpdate,
    ContextPackageCreate,
    ContextPackageOut,
    EventOut,
    ExecutionCreate,
    ExecutionOut,
    ExecutionTransition,
    HeartbeatIn,
    IntegrationCreate,
    IntegrationOut,
    IntegrationUpdate,
    MemberCreate,
    MemberOut,
    MemberUpdate,
    ModelOut,
    ObservabilityOut,
    PermissionPolicyOut,
    PermissionPolicyUpdate,
    ProjectCreate,
    ProjectOut,
    ProjectUpdate,
    ProviderOut,
    SettingsOut,
    SettingsUpdate,
    UsageRecordCreate,
    UsageRecordOut,
    UsageSummaryOut,
    WorkflowCreate,
    WorkflowOut,
    WorkflowUpdate,
    WorkspaceCreate,
    WorkspaceOut,
    WorkspaceUpdate,
)
from modelbridge.dashboard_api.service import DashboardService
from modelbridge.dashboard_api.store import DashboardStore, make_id

LOGGER = logging.getLogger(__name__)

API_VERSION = "v1"
API_PREFIX = "/api/v1"
_MAX_LIMIT = 200
_DEFAULT_LIMIT = 50
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_IDEMPOTENCY_MAX = 200

Handler = Callable[
    [PrincipalContext, dict[str, str], BaseModel | None, dict[str, list[str]]],
    Any,
]


@dataclass(frozen=True)
class Route:
    """A single versioned API endpoint."""

    name: str
    method: str
    pattern: re.Pattern[str]
    handler: str
    role: str = "viewer"
    body_model: type[BaseModel] | None = None
    item_model: type[BaseModel] | None = None
    paginated: bool = False
    search_fields: tuple[str, ...] = ()
    sort_fields: tuple[str, ...] = ("created_at", "updated_at", "id")
    status_code: int = 200
    public: bool = False
    envelope: bool = True


@dataclass
class ApiRequest:
    """Framework-neutral request passed to the router."""

    method: str
    path: str
    principal: Principal
    headers: dict[str, str] = field(default_factory=dict)
    query: dict[str, list[str]] = field(default_factory=dict)
    body: Any = None
    account: Any | None = None
    request_id: str | None = None
    tenant_id: str | None = None


@dataclass
class ApiResponse:
    """Framework-neutral response returned by the router."""

    status_code: int
    body: dict[str, Any]
    headers: dict[str, str] = field(default_factory=dict)


def _route(
    name: str,
    method: str,
    path: str,
    handler: str,
    **kwargs: Any,
) -> Route:
    compiled_path = API_PREFIX + path
    pattern = re.compile(
        "^" + re.sub(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}", r"(?P<\1>[^/]+)", compiled_path) + "$"
    )
    return Route(name=name, method=method, pattern=pattern, handler=handler, **kwargs)


ROUTES: tuple[Route, ...] = (
    # -- Public ---------------------------------------------------------
    _route("health", "GET", "/health", "h_health", public=True, envelope=False),
    _route("openapi", "GET", "/openapi.json", "h_openapi", public=True, envelope=False),
    _route("meta", "GET", "/meta", "h_meta"),
    # -- Overview -------------------------------------------------------
    _route("overview", "GET", "/overview", "h_overview"),
    # -- Businesses -----------------------------------------------------
    _route(
        "businesses.list",
        "GET",
        "/businesses",
        "h_businesses_list",
        paginated=True,
        item_model=BusinessOut,
        search_fields=("name", "slug", "description"),
        sort_fields=("created_at", "updated_at", "name"),
    ),
    _route(
        "businesses.create",
        "POST",
        "/businesses",
        "h_businesses_create",
        role="member",
        body_model=BusinessCreate,
        item_model=BusinessOut,
        status_code=201,
    ),
    _route(
        "businesses.get",
        "GET",
        "/businesses/{id}",
        "h_businesses_get",
        item_model=BusinessOut,
    ),
    _route(
        "businesses.update",
        "PATCH",
        "/businesses/{id}",
        "h_businesses_update",
        role="member",
        body_model=BusinessUpdate,
        item_model=BusinessOut,
    ),
    _route("businesses.delete", "DELETE", "/businesses/{id}", "h_businesses_delete", role="admin"),
    # -- Workspaces and members -----------------------------------------
    _route(
        "workspaces.list",
        "GET",
        "/workspaces",
        "h_workspaces_list",
        paginated=True,
        item_model=WorkspaceOut,
        search_fields=("name", "description", "owner_id"),
        sort_fields=("created_at", "updated_at", "name"),
    ),
    _route(
        "workspaces.create",
        "POST",
        "/workspaces",
        "h_workspaces_create",
        role="member",
        body_model=WorkspaceCreate,
        item_model=WorkspaceOut,
        status_code=201,
    ),
    _route(
        "workspaces.get",
        "GET",
        "/workspaces/{id}",
        "h_workspaces_get",
        item_model=WorkspaceOut,
    ),
    _route(
        "workspaces.update",
        "PATCH",
        "/workspaces/{id}",
        "h_workspaces_update",
        role="member",
        body_model=WorkspaceUpdate,
        item_model=WorkspaceOut,
    ),
    _route("workspaces.delete", "DELETE", "/workspaces/{id}", "h_workspaces_delete", role="admin"),
    _route(
        "workspaces.members.list",
        "GET",
        "/workspaces/{id}/members",
        "h_workspace_members_list",
        paginated=True,
        item_model=MemberOut,
        search_fields=("user_id", "email", "display_name"),
    ),
    _route(
        "workspaces.members.create",
        "POST",
        "/workspaces/{id}/members",
        "h_workspace_members_create",
        role="admin",
        body_model=MemberCreate,
        item_model=MemberOut,
        status_code=201,
    ),
    _route(
        "workspaces.members.update",
        "PATCH",
        "/workspaces/{id}/members/{member_id}",
        "h_workspace_members_update",
        role="admin",
        body_model=MemberUpdate,
        item_model=MemberOut,
    ),
    _route(
        "workspaces.members.delete",
        "DELETE",
        "/workspaces/{id}/members/{member_id}",
        "h_workspace_members_delete",
        role="admin",
    ),
    # -- Tenant members -------------------------------------------------
    _route(
        "members.list",
        "GET",
        "/members",
        "h_members_list",
        paginated=True,
        item_model=MemberOut,
        search_fields=("user_id", "email", "display_name"),
    ),
    _route(
        "members.create",
        "POST",
        "/members",
        "h_members_create",
        role="owner",
        body_model=MemberCreate,
        item_model=MemberOut,
        status_code=201,
    ),
    _route(
        "members.update",
        "PATCH",
        "/members/{id}",
        "h_members_update",
        role="owner",
        body_model=MemberUpdate,
        item_model=MemberOut,
    ),
    _route("members.delete", "DELETE", "/members/{id}", "h_members_delete", role="owner"),
    # -- Projects -------------------------------------------------------
    _route(
        "projects.list",
        "GET",
        "/projects",
        "h_projects_list",
        paginated=True,
        item_model=ProjectOut,
        search_fields=("name", "description"),
        sort_fields=("created_at", "updated_at", "name", "stage"),
    ),
    _route(
        "projects.create",
        "POST",
        "/projects",
        "h_projects_create",
        role="member",
        body_model=ProjectCreate,
        item_model=ProjectOut,
        status_code=201,
    ),
    _route("projects.get", "GET", "/projects/{id}", "h_projects_get", item_model=ProjectOut),
    _route(
        "projects.update",
        "PATCH",
        "/projects/{id}",
        "h_projects_update",
        role="member",
        body_model=ProjectUpdate,
        item_model=ProjectOut,
    ),
    _route("projects.delete", "DELETE", "/projects/{id}", "h_projects_delete", role="admin"),
    # -- Integrations, providers, models --------------------------------
    _route(
        "integrations.list",
        "GET",
        "/integrations",
        "h_integrations_list",
        paginated=True,
        item_model=IntegrationOut,
        search_fields=("name", "integration_id", "integration_type"),
        sort_fields=("name", "integration_id", "created_at"),
    ),
    _route(
        "integrations.create",
        "POST",
        "/integrations",
        "h_integrations_create",
        role="admin",
        body_model=IntegrationCreate,
        item_model=IntegrationOut,
        status_code=201,
    ),
    _route(
        "integrations.get",
        "GET",
        "/integrations/{id}",
        "h_integrations_get",
        item_model=IntegrationOut,
    ),
    _route(
        "integrations.update",
        "PATCH",
        "/integrations/{id}",
        "h_integrations_update",
        role="admin",
        body_model=IntegrationUpdate,
        item_model=IntegrationOut,
    ),
    _route(
        "integrations.delete",
        "DELETE",
        "/integrations/{id}",
        "h_integrations_delete",
        role="admin",
    ),
    _route(
        "providers.list",
        "GET",
        "/providers",
        "h_providers_list",
        paginated=True,
        item_model=ProviderOut,
        search_fields=("provider_id", "name"),
        sort_fields=("provider_id", "name"),
    ),
    _route(
        "models.list",
        "GET",
        "/models",
        "h_models_list",
        paginated=True,
        item_model=ModelOut,
        search_fields=("id", "name", "provider"),
        sort_fields=("id", "name", "provider"),
    ),
    # -- Agents and workforce -------------------------------------------
    _route(
        "agents.list",
        "GET",
        "/agents",
        "h_agents_list",
        paginated=True,
        item_model=AgentOut,
        search_fields=("name", "type", "status", "owner_id"),
        sort_fields=("created_at", "updated_at", "name", "status"),
    ),
    _route(
        "agents.create",
        "POST",
        "/agents",
        "h_agents_create",
        role="member",
        body_model=AgentCreate,
        item_model=AgentOut,
        status_code=201,
    ),
    _route("agents.get", "GET", "/agents/{id}", "h_agents_get", item_model=AgentOut),
    _route(
        "agents.update",
        "PATCH",
        "/agents/{id}",
        "h_agents_update",
        role="member",
        body_model=AgentUpdate,
        item_model=AgentOut,
    ),
    _route("agents.delete", "DELETE", "/agents/{id}", "h_agents_delete", role="admin"),
    _route(
        "agents.heartbeat",
        "POST",
        "/agents/{id}/heartbeat",
        "h_agents_heartbeat",
        role="member",
        body_model=HeartbeatIn,
        item_model=AgentOut,
    ),
    _route("workforce.get", "GET", "/workforce", "h_workforce", role="viewer"),
    # -- Context --------------------------------------------------------
    _route(
        "context.list",
        "GET",
        "/context/packages",
        "h_context_list",
        paginated=True,
        item_model=ContextPackageOut,
        search_fields=("name", "source", "format"),
        sort_fields=("created_at", "updated_at", "name"),
    ),
    _route(
        "context.create",
        "POST",
        "/context/packages",
        "h_context_create",
        role="member",
        body_model=ContextPackageCreate,
        item_model=ContextPackageOut,
        status_code=201,
    ),
    _route(
        "context.get",
        "GET",
        "/context/packages/{id}",
        "h_context_get",
        item_model=ContextPackageOut,
    ),
    _route("context.delete", "DELETE", "/context/packages/{id}", "h_context_delete", role="admin"),
    # -- Workflows ------------------------------------------------------
    _route(
        "workflows.list",
        "GET",
        "/workflows",
        "h_workflows_list",
        paginated=True,
        item_model=WorkflowOut,
        search_fields=("name", "status"),
        sort_fields=("created_at", "updated_at", "name", "status"),
    ),
    _route(
        "workflows.create",
        "POST",
        "/workflows",
        "h_workflows_create",
        role="member",
        body_model=WorkflowCreate,
        item_model=WorkflowOut,
        status_code=201,
    ),
    _route("workflows.get", "GET", "/workflows/{id}", "h_workflows_get", item_model=WorkflowOut),
    _route(
        "workflows.update",
        "PATCH",
        "/workflows/{id}",
        "h_workflows_update",
        role="member",
        body_model=WorkflowUpdate,
        item_model=WorkflowOut,
    ),
    _route("workflows.delete", "DELETE", "/workflows/{id}", "h_workflows_delete", role="admin"),
    # -- Executions -----------------------------------------------------
    _route(
        "executions.list",
        "GET",
        "/executions",
        "h_executions_list",
        paginated=True,
        item_model=ExecutionOut,
        search_fields=("workflow_id", "status"),
        sort_fields=("created_at", "updated_at", "status"),
    ),
    _route(
        "executions.create",
        "POST",
        "/executions",
        "h_executions_create",
        role="member",
        body_model=ExecutionCreate,
        item_model=ExecutionOut,
        status_code=201,
    ),
    _route(
        "executions.get",
        "GET",
        "/executions/{id}",
        "h_executions_get",
        item_model=ExecutionOut,
    ),
    _route(
        "executions.transition",
        "POST",
        "/executions/{id}/transition",
        "h_executions_transition",
        role="member",
        body_model=ExecutionTransition,
        item_model=ExecutionOut,
    ),
    # -- Approvals ------------------------------------------------------
    _route(
        "approvals.list",
        "GET",
        "/approvals",
        "h_approvals_list",
        paginated=True,
        item_model=ApprovalOut,
        search_fields=("action", "resource_type", "resource_id", "requested_by", "status"),
        sort_fields=("created_at", "updated_at", "action", "status"),
    ),
    _route(
        "approvals.create",
        "POST",
        "/approvals",
        "h_approvals_create",
        role="member",
        body_model=ApprovalCreate,
        item_model=ApprovalOut,
        status_code=201,
    ),
    _route("approvals.get", "GET", "/approvals/{id}", "h_approvals_get", item_model=ApprovalOut),
    _route(
        "approvals.approve",
        "POST",
        "/approvals/{id}/approve",
        "h_approvals_approve",
        role="admin",
        body_model=ApprovalDecision,
        item_model=ApprovalOut,
    ),
    _route(
        "approvals.deny",
        "POST",
        "/approvals/{id}/deny",
        "h_approvals_deny",
        role="admin",
        body_model=ApprovalDecision,
        item_model=ApprovalOut,
    ),
    _route(
        "approvals.revoke",
        "POST",
        "/approvals/{id}/revoke",
        "h_approvals_revoke",
        role="admin",
        body_model=ApprovalDecision,
        item_model=ApprovalOut,
    ),
    # -- Permissions ----------------------------------------------------
    _route(
        "permissions.list",
        "GET",
        "/permissions/policies",
        "h_permissions_list",
        paginated=True,
        item_model=PermissionPolicyOut,
        search_fields=("action", "decision"),
        sort_fields=("action", "decision"),
    ),
    _route(
        "permissions.update",
        "PUT",
        "/permissions/policies/{action}",
        "h_permissions_update",
        role="owner",
        body_model=PermissionPolicyUpdate,
        item_model=PermissionPolicyOut,
    ),
    _route(
        "permissions.effective",
        "GET",
        "/permissions/effective",
        "h_permissions_effective",
        role="viewer",
    ),
    # -- Business connections -------------------------------------------
    _route(
        "connections.list",
        "GET",
        "/connections",
        "h_connections_list",
        paginated=True,
        item_model=ConnectionOut,
        search_fields=("name", "provider", "category", "status"),
        sort_fields=("created_at", "updated_at", "name", "status"),
    ),
    _route(
        "connections.create",
        "POST",
        "/connections",
        "h_connections_create",
        role="admin",
        body_model=ConnectionCreate,
        item_model=ConnectionOut,
        status_code=201,
    ),
    _route(
        "connections.get",
        "GET",
        "/connections/{id}",
        "h_connections_get",
        item_model=ConnectionOut,
    ),
    _route(
        "connections.update",
        "PATCH",
        "/connections/{id}",
        "h_connections_update",
        role="admin",
        body_model=ConnectionUpdate,
        item_model=ConnectionOut,
    ),
    _route(
        "connections.delete",
        "DELETE",
        "/connections/{id}",
        "h_connections_delete",
        role="admin",
    ),
    _route(
        "connections.test",
        "POST",
        "/connections/{id}/test",
        "h_connections_test",
        role="admin",
    ),
    # -- Audit ----------------------------------------------------------
    _route(
        "audit.list",
        "GET",
        "/audit",
        "h_audit_list",
        paginated=True,
        item_model=AuditOut,
        search_fields=("action", "actor", "target_type", "target_id"),
        sort_fields=("created_at", "action"),
    ),
    _route(
        "audit.create",
        "POST",
        "/audit",
        "h_audit_create",
        role="admin",
        body_model=AuditCreate,
        item_model=AuditOut,
        status_code=201,
    ),
    _route("audit.get", "GET", "/audit/{id}", "h_audit_get", item_model=AuditOut, role="viewer"),
    # -- Observability, usage, settings, events -------------------------
    _route(
        "observability.get",
        "GET",
        "/observability",
        "h_observability",
        item_model=ObservabilityOut,
    ),
    _route(
        "usage.summary",
        "GET",
        "/usage/summary",
        "h_usage_summary",
        item_model=UsageSummaryOut,
    ),
    _route(
        "usage.get", "GET", "/usage", "h_usage_summary", item_model=UsageSummaryOut, role="viewer"
    ),
    _route(
        "usage.records.list",
        "GET",
        "/usage/records",
        "h_usage_list",
        paginated=True,
        item_model=UsageRecordOut,
        search_fields=("provider", "model"),
        sort_fields=("recorded_at", "created_at", "provider", "model"),
    ),
    _route(
        "usage.records.create",
        "POST",
        "/usage/records",
        "h_usage_create",
        role="member",
        body_model=UsageRecordCreate,
        item_model=UsageRecordOut,
        status_code=201,
    ),
    _route(
        "settings.get",
        "GET",
        "/settings",
        "h_settings_get",
        item_model=SettingsOut,
    ),
    _route(
        "settings.update",
        "PATCH",
        "/settings",
        "h_settings_update",
        role="admin",
        body_model=SettingsUpdate,
        item_model=SettingsOut,
    ),
    _route(
        "events.list",
        "GET",
        "/events",
        "h_events_list",
        paginated=True,
        item_model=EventOut,
        search_fields=("type", "resource_type", "resource_id", "actor"),
        sort_fields=("created_at", "type"),
    ),
    _route("events.get", "GET", "/events/{id}", "h_events_get", item_model=EventOut, role="viewer"),
)


def _first(query: dict[str, list[str]], name: str) -> str | None:
    values = query.get(name)
    if not values:
        return None
    return values[0]


def _encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(str(offset).encode()).decode().rstrip("=")


def _decode_cursor(cursor: str) -> int:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        decoded = base64.urlsafe_b64decode(padded.encode()).decode()
        offset = int(decoded)
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise ValidationFailed("Invalid pagination cursor", details={"cursor": cursor}) from exc
    if offset < 0:
        raise ValidationFailed("Invalid pagination cursor", details={"cursor": cursor})
    return offset


def _searchable_text(item: dict[str, Any], fields: tuple[str, ...]) -> str:
    return " ".join(str(item.get(name, "")) for name in fields).lower()


def _sort_value(item: dict[str, Any], field_name: str) -> Any:
    value = item.get(field_name)
    return "" if value is None else value


def paginate(
    items: list[dict[str, Any]],
    query: dict[str, list[str]],
    *,
    search_fields: tuple[str, ...],
    sort_fields: tuple[str, ...],
    default_sort: str = "-created_at",
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Apply filtering, search, sorting and cursor pagination."""

    result = list(items)

    # Filtering: filter[field]=value (repeatable per field, OR within field)
    for raw_name, wanted in query.items():
        match = re.fullmatch(r"filter\[([A-Za-z0-9_]+)\]", raw_name)
        if not match or not wanted:
            continue
        field_name = match.group(1)
        allowed_values = set(wanted)
        result = [item for item in result if str(item.get(field_name, "")) in allowed_values]

    search = _first(query, "q")
    if search and search.strip():
        needle = search.strip().lower()
        result = [item for item in result if needle in _searchable_text(item, search_fields)]

    # Sorting
    raw_sort = _first(query, "sort") or default_sort
    descending = raw_sort.startswith("-")
    sort_field = raw_sort[1:] if descending else raw_sort
    if sort_field not in sort_fields:
        raise ValidationFailed(
            "Unsupported sort field",
            details={"sort": raw_sort, "allowed": list(sort_fields)},
        )
    order = _first(query, "order")
    if order is not None:
        if order.lower() not in {"asc", "desc"}:
            raise ValidationFailed("order must be 'asc' or 'desc'")
        descending = order.lower() == "desc"
    result.sort(key=lambda item: str(_sort_value(item, sort_field)), reverse=descending)

    total = len(result)
    limit_raw = _first(query, "limit")
    if limit_raw is None:
        limit = _DEFAULT_LIMIT
    else:
        try:
            limit = int(limit_raw)
        except ValueError as exc:
            raise ValidationFailed("limit must be an integer") from exc
        if limit < 1 or limit > _MAX_LIMIT:
            raise ValidationFailed(
                f"limit must be between 1 and {_MAX_LIMIT}",
                details={"limit": limit},
            )

    cursor = _first(query, "cursor")
    offset_raw = _first(query, "offset")
    if cursor is not None:
        offset = _decode_cursor(cursor)
    elif offset_raw is not None:
        try:
            offset = int(offset_raw)
        except ValueError as exc:
            raise ValidationFailed("offset must be an integer") from exc
        if offset < 0:
            raise ValidationFailed("offset must be >= 0")
    else:
        offset = 0

    page = result[offset : offset + limit]
    next_offset = offset + limit
    has_more = next_offset < total
    pagination: dict[str, Any] = {
        "limit": limit,
        "offset": offset,
        "total": total,
        "has_more": has_more,
        "next_cursor": _encode_cursor(next_offset) if has_more else None,
    }
    return page, pagination


class DashboardRouter:
    """Dispatches versioned dashboard API requests to service methods."""

    def __init__(self, api: Any, store: DashboardStore, service: DashboardService) -> None:
        self._api = api
        self._store = store
        self._service = service
        self.routes: tuple[Route, ...] = ROUTES

    # -- Dispatch -------------------------------------------------------

    def dispatch(self, request: ApiRequest) -> ApiResponse:
        """Route a request, enforce auth/validation and build the response."""

        request_id = self._request_id(request)
        try:
            response = self._dispatch(request, request_id)
        except DashboardAPIError as exc:
            response = self._error(
                exc.status_code,
                exc.code,
                exc.message,
                request_id,
                exc.details,
            )
        except ValidationError as exc:
            details = {
                "errors": [
                    {
                        "loc": [str(part) for part in error.get("loc", ())],
                        "msg": str(error.get("msg", "")),
                        "type": str(error.get("type", "")),
                    }
                    for error in exc.errors(include_url=False, include_input=False)
                ]
            }
            response = self._error(
                422,
                "VALIDATION_FAILED",
                "Request validation failed",
                request_id,
                details,
            )
        except Exception:
            LOGGER.exception(
                "Unhandled dashboard API error for %s %s", request.method, request.path
            )
            response = self._error(
                500,
                "INTERNAL_ERROR",
                "An unexpected error occurred",
                request_id,
                {},
            )
        response.headers.setdefault("X-Request-ID", request_id)
        return response

    def _dispatch(self, request: ApiRequest, request_id: str) -> ApiResponse:
        path = urlsplit(request.path).path
        route = next(
            (
                item
                for item in self.routes
                if item.method == request.method and item.pattern.match(path)
            ),
            None,
        )
        if route is None:
            if any(item.pattern.match(path) for item in self.routes):
                return ApiResponse(
                    status_code=405,
                    body=self._error_body(
                        "METHOD_NOT_ALLOWED",
                        f"Method {request.method} is not allowed for this endpoint",
                        request_id,
                        {},
                    ),
                    headers={
                        "Allow": ", ".join(
                            sorted(
                                {item.method for item in self.routes if item.pattern.match(path)}
                            )
                        )
                    },
                )
            raise NotFound("Endpoint not found", details={"path": path})
        if route.method != request.method:
            return ApiResponse(
                status_code=405,
                body=self._error_body(
                    "METHOD_NOT_ALLOWED",
                    f"Method {request.method} is not allowed for this endpoint",
                    request_id,
                    {"allowed": [route.method]},
                ),
                headers={"Allow": route.method},
            )

        match = route.pattern.match(path)
        params = match.groupdict() if match else {}

        ctx: PrincipalContext | None = None
        if not route.public:
            tenant_id = self._resolve_tenant_id(request)
            ctx = resolve_principal_context(
                request.principal,
                tenant_id,
                self._store,
                account=request.account,
            )
            ctx.require(route.role, action=route.name)

        body_model: BaseModel | None = None
        if route.body_model is not None:
            raw_body = request.body if request.body is not None else {}
            if not isinstance(raw_body, dict):
                raise ValidationFailed("Request body must be a JSON object")
            body_model = route.body_model.model_validate(raw_body)

        # Idempotency for write methods
        idem_key = self._idempotency_key(request)
        idem_fingerprint: str | None = None
        if idem_key is not None and ctx is not None:
            idem_fingerprint = hashlib.sha256(
                f"{request.method}|{path}|{request.body!r}".encode()
            ).hexdigest()
            stored = self._store.get_idempotent_response(ctx.tenant_id, ctx.principal_id, idem_key)
            if stored is not None and stored.get("request_fingerprint") == idem_fingerprint:
                response_payload = stored.get("response")
                if isinstance(response_payload, dict):
                    return ApiResponse(
                        status_code=int(stored.get("status_code", route.status_code)),
                        body=response_payload,
                        headers={"Idempotency-Replayed": "true"},
                    )

        handler: Any = getattr(self, route.handler)
        result = handler(ctx, params, body_model, request.query)

        body: dict[str, Any]
        if route.paginated:
            if ctx is None:
                raise BadRequest("Authenticated context required for list endpoints")
            items = list(result)
            page, pagination = paginate(
                items,
                request.query,
                search_fields=route.search_fields,
                sort_fields=route.sort_fields,
                default_sort="-" + route.sort_fields[0],
            )
            body = {
                "data": page,
                "pagination": pagination,
                "request_id": request_id,
            }
        elif route.envelope:
            body = {"data": result, "request_id": request_id}
        else:
            body = result if isinstance(result, dict) else {"data": result}

        if (
            not route.envelope and "request_id" not in body and route.name != "openapi"
        ) or route.name == "health":
            body["request_id"] = request_id

        if (
            idem_key is not None
            and ctx is not None
            and idem_fingerprint is not None
            and 200 <= route.status_code < 300
        ):
            self._store.store_idempotent_response(
                ctx.tenant_id,
                ctx.principal_id,
                idem_key,
                idem_fingerprint,
                route.status_code,
                body,
            )

        return ApiResponse(status_code=route.status_code, body=body)

    # -- Request helpers ------------------------------------------------

    @staticmethod
    def _request_id(request: ApiRequest) -> str:
        if request.request_id and _SAFE_REQUEST_ID.match(request.request_id):
            return request.request_id
        header = next(
            (value for key, value in request.headers.items() if key.lower() == "x-request-id"),
            None,
        )
        if header and _SAFE_REQUEST_ID.match(header):
            return header
        return f"req_{make_id()}"

    def _resolve_tenant_id(self, request: ApiRequest) -> str:
        if request.tenant_id:
            return request.tenant_id
        tenant_id = TenantContext.get_tenant_id()
        if tenant_id:
            return tenant_id
        default = self._api.ensure_default_tenant()
        if default is None:
            raise BadRequest("No tenant context is available for this request")
        return str(default.id)

    @staticmethod
    def _idempotency_key(request: ApiRequest) -> str | None:
        if request.method not in {"POST", "PATCH", "PUT", "DELETE"}:
            return None
        key = next(
            (
                value
                for header, value in request.headers.items()
                if header.lower() == "idempotency-key"
            ),
            None,
        )
        if key is None:
            return None
        key = key.strip()
        if not key or len(key) > _IDEMPOTENCY_MAX:
            raise ValidationFailed(f"Idempotency-Key must be 1-{_IDEMPOTENCY_MAX} characters")
        return key

    @staticmethod
    def _error_body(
        code: str,
        message: str,
        request_id: str,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {
            "error": {
                "code": code,
                "message": message,
                "request_id": request_id,
                "details": details or {},
            }
        }

    def _error(
        self,
        status_code: int,
        code: str,
        message: str,
        request_id: str,
        details: dict[str, Any] | None = None,
    ) -> ApiResponse:
        return ApiResponse(
            status_code=status_code,
            body=self._error_body(code, message, request_id, details),
        )

    # -- Handlers: meta / overview -------------------------------------

    def h_health(
        self,
        ctx: PrincipalContext | None,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        storage_status = "ok"
        try:
            self._api.services.verify_integrity()
        except Exception:  # pragma: no cover - health reflects storage state
            storage_status = "error"
        return {
            "status": "ok" if storage_status == "ok" else "degraded",
            "api_version": API_VERSION,
            "server_time": self._now(),
            "storage": storage_status,
        }

    def h_openapi(
        self,
        ctx: PrincipalContext | None,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        from modelbridge.dashboard_api.openapi import build_openapi_schema

        return build_openapi_schema(self)

    def h_meta(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return {
            "api_version": API_VERSION,
            "base_path": API_PREFIX,
            "openapi_url": f"{API_PREFIX}/openapi.json",
            "authentication": {
                "loopback": "trusted local principal",
                "remote": "Bearer session token",
            },
            "capabilities": {
                "pagination": True,
                "filtering": True,
                "sorting": True,
                "search": True,
                "idempotency": True,
                "events": "polling",
                "streaming": False,
            },
        }

    def h_overview(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.overview(ctx)

    # -- Handlers: businesses -------------------------------------------

    def h_businesses_list(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        return self._service.list_businesses(ctx)

    def h_businesses_create(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.create_business(ctx, model.model_dump() if model else {})

    def h_businesses_get(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.get_business(ctx, params["id"])

    def h_businesses_update(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.update_business(
            ctx, params["id"], model.model_dump(exclude_none=True) if model else {}
        )

    def h_businesses_delete(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        self._service.delete_business(ctx, params["id"])
        return {"deleted": True, "id": params["id"]}

    # -- Handlers: workspaces and members -------------------------------

    def h_workspaces_list(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        return self._service.list_workspaces(ctx)

    def h_workspaces_create(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.create_workspace(ctx, model.model_dump() if model else {})

    def h_workspaces_get(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.get_workspace(ctx, params["id"])

    def h_workspaces_update(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.update_workspace(
            ctx, params["id"], model.model_dump(exclude_none=True) if model else {}
        )

    def h_workspaces_delete(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        self._service.delete_workspace(ctx, params["id"])
        return {"deleted": True, "id": params["id"]}

    def h_workspace_members_list(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        return self._service.list_members(ctx, params["id"])

    def h_workspace_members_create(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.create_member(
            ctx, model.model_dump() if model else {}, workspace_id=params["id"]
        )

    def h_workspace_members_update(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        member = self._service._require("dashboard_memberships", ctx, params["member_id"], "Member")
        if member.get("workspace_id") != params["id"]:
            raise NotFound(f"Member {params['member_id']!r} not found")
        return self._service.update_member(
            ctx, params["member_id"], model.model_dump(exclude_none=True) if model else {}
        )

    def h_workspace_members_delete(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        member = self._service._require("dashboard_memberships", ctx, params["member_id"], "Member")
        if member.get("workspace_id") != params["id"]:
            raise NotFound(f"Member {params['member_id']!r} not found")
        self._service.delete_member(ctx, params["member_id"])
        return {"deleted": True, "id": params["member_id"]}

    def h_members_list(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        return self._service.list_members(ctx)

    def h_members_create(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.create_member(ctx, model.model_dump() if model else {})

    def h_members_update(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.update_member(
            ctx, params["id"], model.model_dump(exclude_none=True) if model else {}
        )

    def h_members_delete(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        self._service.delete_member(ctx, params["id"])
        return {"deleted": True, "id": params["id"]}

    # -- Handlers: projects ---------------------------------------------

    def h_projects_list(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        return self._service.list_projects(ctx)

    def h_projects_create(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.create_project(ctx, model.model_dump() if model else {})

    def h_projects_get(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.get_project(ctx, params["id"])

    def h_projects_update(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.update_project(
            ctx, params["id"], model.model_dump(exclude_none=True) if model else {}
        )

    def h_projects_delete(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        self._service.delete_project(ctx, params["id"])
        return {"deleted": True, "id": params["id"]}

    # -- Handlers: integrations, providers, models ----------------------

    def h_integrations_list(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        return self._service.list_integrations(ctx)

    def h_integrations_create(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.register_integration(ctx, model.model_dump() if model else {})

    def h_integrations_get(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.get_integration(ctx, params["id"])

    def h_integrations_update(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.update_integration(
            ctx, params["id"], model.model_dump(exclude_none=True) if model else {}
        )

    def h_integrations_delete(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        self._service.delete_integration(ctx, params["id"])
        return {"deleted": True, "id": params["id"]}

    def h_providers_list(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        return self._service.list_providers(ctx)

    def h_models_list(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        return self._service.list_models(ctx)

    # -- Handlers: agents and workforce ---------------------------------

    def h_agents_list(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        return self._service.list_agents(ctx)

    def h_agents_create(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.create_agent(ctx, model.model_dump() if model else {})

    def h_agents_get(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.get_agent(ctx, params["id"])

    def h_agents_update(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.update_agent(
            ctx, params["id"], model.model_dump(exclude_none=True) if model else {}
        )

    def h_agents_delete(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        self._service.delete_agent(ctx, params["id"])
        return {"deleted": True, "id": params["id"]}

    def h_agents_heartbeat(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        status = str(model.status) if model is not None and hasattr(model, "status") else "healthy"
        return self._service.heartbeat(ctx, params["id"], status)

    def h_workforce(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.workforce(ctx)

    # -- Handlers: context ----------------------------------------------

    def h_context_list(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        return self._service.list_context(ctx)

    def h_context_create(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.create_context(ctx, model.model_dump() if model else {})

    def h_context_get(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.get_context(ctx, params["id"])

    def h_context_delete(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        self._service.delete_context(ctx, params["id"])
        return {"deleted": True, "id": params["id"]}

    # -- Handlers: workflows --------------------------------------------

    def h_workflows_list(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        return self._service.list_workflows(ctx)

    def h_workflows_create(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.create_workflow(ctx, model.model_dump() if model else {})

    def h_workflows_get(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.get_workflow(ctx, params["id"])

    def h_workflows_update(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.update_workflow(
            ctx, params["id"], model.model_dump(exclude_none=True) if model else {}
        )

    def h_workflows_delete(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        self._service.delete_workflow(ctx, params["id"])
        return {"deleted": True, "id": params["id"]}

    # -- Handlers: executions -------------------------------------------

    def h_executions_list(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        return self._service.list_executions(ctx)

    def h_executions_create(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.create_execution(ctx, model.model_dump() if model else {})

    def h_executions_get(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.get_execution(ctx, params["id"])

    def h_executions_transition(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.transition_execution(
            ctx, params["id"], model.model_dump(exclude_none=True) if model else {}
        )

    # -- Handlers: approvals --------------------------------------------

    def h_approvals_list(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        return self._service.list_approvals(ctx)

    def h_approvals_create(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.create_approval(ctx, model.model_dump() if model else {})

    def h_approvals_get(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.get_approval(ctx, params["id"])

    @staticmethod
    def _reason(model: BaseModel | None) -> str:
        if model is None:
            return ""
        return str(getattr(model, "reason", "") or "")

    def h_approvals_approve(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.approve(ctx, params["id"], self._reason(model))

    def h_approvals_deny(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.deny(ctx, params["id"], self._reason(model))

    def h_approvals_revoke(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.revoke(ctx, params["id"], self._reason(model))

    # -- Handlers: permissions ------------------------------------------

    def h_permissions_list(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        return self._service.list_policies(ctx)

    def h_permissions_update(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.update_policy(
            ctx, params["action"], model.model_dump() if model else {}
        )

    def h_permissions_effective(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.effective_permissions(ctx)

    # -- Handlers: connections ------------------------------------------

    def h_connections_list(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        return self._service.list_connections(ctx)

    def h_connections_create(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.create_connection(ctx, model.model_dump() if model else {})

    def h_connections_get(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.get_connection(ctx, params["id"])

    def h_connections_update(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.update_connection(
            ctx, params["id"], model.model_dump(exclude_none=True) if model else {}
        )

    def h_connections_delete(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        self._service.delete_connection(ctx, params["id"])
        return {"deleted": True, "id": params["id"]}

    def h_connections_test(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.test_connection(ctx, params["id"])

    # -- Handlers: audit ------------------------------------------------

    def h_audit_list(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        return self._service.list_audit(ctx)

    def h_audit_create(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.create_audit(ctx, model.model_dump() if model else {})

    def h_audit_get(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.get_audit(ctx, params["id"])

    # -- Handlers: observability, usage, settings, events ---------------

    def h_observability(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.observability(ctx)

    def h_usage_summary(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.usage_summary(ctx)

    def h_usage_list(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        return self._service.list_usage(ctx)

    def h_usage_create(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.record_usage(ctx, model.model_dump() if model else {})

    def h_settings_get(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.get_settings(ctx)

    def h_settings_update(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.update_settings(
            ctx, model.model_dump(exclude_none=True) if model else {}
        )

    def h_events_list(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> list[dict[str, Any]]:
        return self._service.list_events(ctx)

    def h_events_get(
        self,
        ctx: PrincipalContext,
        params: dict[str, str],
        model: BaseModel | None,
        query: dict[str, list[str]],
    ) -> dict[str, Any]:
        return self._service.get_event(ctx, params["id"])

    # -- Misc -----------------------------------------------------------

    @staticmethod
    def _now() -> str:
        from modelbridge.dashboard_api.store import now_iso

        return now_iso()


def role_rank(role: str) -> int:
    """Expose role ranking for tests and documentation."""

    return ROLE_RANK.get(role, 0)

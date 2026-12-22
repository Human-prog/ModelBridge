"""Business logic for the versioned dashboard API.

This service layer reuses the existing durable repositories and services for
projects, agents, workflows, executions, audits, tenants, providers,
integrations and permissions.  It adds the tenant-scoped resources the
dashboard needs (businesses, dashboard memberships, approvals, connections,
usage records, settings and an event log) without duplicating existing
entities.

Every mutating method writes an audit record and a dashboard event.  Audit
metadata is content-free: identifiers, actions and outcomes only.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any

from modelbridge.dashboard_api.auth import MEMBERSHIP_COLLECTION, PrincipalContext
from modelbridge.dashboard_api.errors import (
    ApprovalInvalid,
    BadRequest,
    Conflict,
    Forbidden,
    NotFound,
    ValidationFailed,
)
from modelbridge.dashboard_api.store import DashboardStore, make_id
from modelbridge.permissions import Permission, Scope
from modelbridge.persistence.services import Services

BUSINESSES = "dashboard_businesses"
WORKSPACES = "workspaces"
PROJECTS = "projects"
AGENTS = "agents"
WORKFLOWS = "workflows"
EXECUTIONS = "executions"
AUDITS = "audits"
CONTEXT = "dashboard_context_packages"
APPROVALS = "dashboard_approvals"
CONNECTIONS = "dashboard_connections"
USAGE = "dashboard_usage"
SETTINGS = "dashboard_settings"
EVENTS = "dashboard_events"
INTEGRATION_STATES = "dashboard_integration_states"

_SECRET_MARKERS = (
    "secret",
    "password",
    "passwd",
    "token",
    "api_key",
    "apikey",
    "private_key",
    "client_secret",
)

_MUTABLE_POLICY_EXCEPTIONS = frozenset({"api.credential"})


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _reject_secrets(config: dict[str, Any], *, field: str = "config") -> None:
    """Refuse secret-looking configuration keys.

    The dashboard must never persist credential values.  Connections carry a
    non-secret ``credential_ref`` that points at the credential vault.
    """

    for key in config:
        lowered = key.lower()
        if any(marker in lowered for marker in _SECRET_MARKERS):
            raise ValidationFailed(
                f"{field}.{key} looks like a secret; use credential_ref instead",
                details={"field": f"{field}.{key}"},
            )


class DashboardService:
    """Tenant-scoped dashboard resources and aggregations."""

    def __init__(self, api: Any, store: DashboardStore, services: Services) -> None:
        self._api = api
        self._store = store
        self._services = services

    # -- Shared helpers -------------------------------------------------

    def _audit(
        self,
        ctx: PrincipalContext,
        action: str,
        *,
        target_type: str | None = None,
        target_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        record = self._store.create(
            AUDITS,
            ctx.tenant_id,
            {
                "action": action,
                "actor": ctx.principal_id,
                "target_type": target_type,
                "target_id": target_id,
                "metadata": metadata or {},
            },
            id_prefix="audit_",
        )
        return record

    def _event(
        self,
        ctx: PrincipalContext,
        event_type: str,
        *,
        resource_type: str | None = None,
        resource_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return self._store.append_event(
            ctx.tenant_id,
            event_type,
            resource_type=resource_type,
            resource_id=resource_id,
            actor=ctx.principal_id,
            payload=payload,
        )

    def _mutated(
        self,
        ctx: PrincipalContext,
        action: str,
        resource_type: str,
        resource_id: str,
        *,
        event_type: str,
        metadata: dict[str, Any] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        self._audit(
            ctx,
            action,
            target_type=resource_type,
            target_id=resource_id,
            metadata=metadata,
        )
        self._event(
            ctx,
            event_type,
            resource_type=resource_type,
            resource_id=resource_id,
            payload=payload,
        )

    def _require(
        self, collection: str, ctx: PrincipalContext, record_id: str, resource: str
    ) -> dict[str, Any]:
        record = self._store.get(collection, ctx.tenant_id, record_id)
        if record is None:
            raise NotFound(f"{resource} {record_id!r} not found", details={"id": record_id})
        return record

    def _ensure_business(self, ctx: PrincipalContext, business_id: str) -> dict[str, Any]:
        return self._require(BUSINESSES, ctx, business_id, "Business")

    def _ensure_workspace(self, ctx: PrincipalContext, workspace_id: str) -> dict[str, Any]:
        return self._require(WORKSPACES, ctx, workspace_id, "Workspace")

    def _ensure_project(self, ctx: PrincipalContext, project_id: str) -> dict[str, Any]:
        project = self._store.get(PROJECTS, ctx.tenant_id, project_id)
        if project is None:
            raise NotFound(f"Project {project_id!r} not found", details={"id": project_id})
        return project

    def _tenant_agents(self, tenant_id: str) -> list[dict[str, Any]]:
        records = self._services.repos.agents.list_agents()
        project_cache: dict[str, dict[str, Any] | None] = {}
        out: list[dict[str, Any]] = []
        for record in records:
            if record.get("tenant_id") == tenant_id:
                out.append(record)
                continue
            project_id = record.get("project_id")
            if not project_id:
                continue
            if project_id not in project_cache:
                project_cache[project_id] = self._services.repos.projects.get_project(project_id)
            project = project_cache[project_id]
            if project is not None and project.get("tenant_id") == tenant_id:
                out.append(record)
        return out

    def _tenant_workflows(self, tenant_id: str) -> list[dict[str, Any]]:
        records = self._services.repos.workflows.list_workflows()
        out: list[dict[str, Any]] = []
        for record in records:
            if record.get("tenant_id") == tenant_id:
                out.append(record)
                continue
            project_id = record.get("project_id")
            if not project_id:
                continue
            project = self._services.repos.projects.get_project(project_id)
            if project is not None and project.get("tenant_id") == tenant_id:
                out.append(record)
        return out

    def _tenant_executions(self, tenant_id: str) -> list[dict[str, Any]]:
        records = self._services.repos.executions.list_executions()
        workflows = {record["id"]: record for record in self._tenant_workflows(tenant_id)}
        out: list[dict[str, Any]] = []
        for record in records:
            if record.get("tenant_id") == tenant_id or record.get("workflow_id") in workflows:
                out.append(record)
        return out

    # -- Overview -------------------------------------------------------

    def overview(self, ctx: PrincipalContext) -> dict[str, Any]:
        tenant_id = ctx.tenant_id
        businesses = self._store.list(BUSINESSES, tenant_id)
        workspaces = self._store.list(WORKSPACES, tenant_id)
        projects = self._store.list(PROJECTS, tenant_id)
        agents = self._tenant_agents(tenant_id)
        workflows = self._tenant_workflows(tenant_id)
        executions = self._tenant_executions(tenant_id)
        approvals = self._store.list(APPROVALS, tenant_id)
        connections = self._store.list(CONNECTIONS, tenant_id)
        integrations = self.list_integrations(ctx)
        enabled_integrations = sum(1 for item in integrations if item.get("enabled"))

        execution_status: dict[str, int] = {}
        for execution in executions:
            status = str(execution.get("status", "unknown"))
            execution_status[status] = execution_status.get(status, 0) + 1

        agent_health: dict[str, int] = {}
        for agent in agents:
            status = str(agent.get("health_status", "unknown"))
            agent_health[status] = agent_health.get(status, 0) + 1

        recent = sorted(
            self._store.list(AUDITS, tenant_id),
            key=lambda record: str(record.get("created_at", "")),
            reverse=True,
        )[:10]

        return {
            "tenant_id": tenant_id,
            "generated_at": _now(),
            "counts": {
                "businesses": len(businesses),
                "workspaces": len(workspaces),
                "projects": len(projects),
                "agents": len(agents),
                "workflows": len(workflows),
                "executions": len(executions),
                "connections": len(connections),
                "integrations": len(integrations),
            },
            "execution_status": execution_status,
            "agent_health": agent_health,
            "pending_approvals": sum(1 for item in approvals if item.get("status") == "pending"),
            "enabled_integrations": enabled_integrations,
            "recent_activity": recent,
            "health": {"status": "ok", "server_time": _now()},
        }

    # -- Businesses -----------------------------------------------------

    def list_businesses(self, ctx: PrincipalContext) -> list[dict[str, Any]]:
        return self._store.list(BUSINESSES, ctx.tenant_id)

    def create_business(self, ctx: PrincipalContext, data: dict[str, Any]) -> dict[str, Any]:
        name = str(data["name"]).strip()
        if not name:
            raise ValidationFailed("Business name must not be blank")
        record = self._store.create(
            BUSINESSES,
            ctx.tenant_id,
            {
                "name": name,
                "slug": data.get("slug"),
                "description": data.get("description", ""),
                "instructions": data.get("instructions", ""),
                "status": "active",
                "owner_id": data.get("owner_id") or ctx.principal_id,
            },
            id_prefix="biz_",
        )
        self._mutated(
            ctx,
            "business.created",
            "business",
            record["id"],
            event_type="business.created",
        )
        return record

    def get_business(self, ctx: PrincipalContext, business_id: str) -> dict[str, Any]:
        return self._ensure_business(ctx, business_id)

    def update_business(
        self, ctx: PrincipalContext, business_id: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        self._ensure_business(ctx, business_id)
        fields = {key: value for key, value in data.items() if value is not None}
        if "name" in fields and not str(fields["name"]).strip():
            raise ValidationFailed("Business name must not be blank")
        record = self._store.update(BUSINESSES, ctx.tenant_id, business_id, fields)
        if record is None:
            raise NotFound(f"Business {business_id!r} not found")
        self._mutated(
            ctx,
            "business.updated",
            "business",
            business_id,
            event_type="business.updated",
        )
        return record

    def delete_business(self, ctx: PrincipalContext, business_id: str) -> None:
        self._ensure_business(ctx, business_id)
        projects = [
            project
            for project in self._store.list(PROJECTS, ctx.tenant_id)
            if project.get("business_id") == business_id
        ]
        if projects:
            raise Conflict(
                f"Cannot delete business {business_id!r}: {len(projects)} project(s) reference it"
            )
        if not self._store.delete(BUSINESSES, ctx.tenant_id, business_id):
            raise NotFound(f"Business {business_id!r} not found")
        self._mutated(
            ctx,
            "business.deleted",
            "business",
            business_id,
            event_type="business.deleted",
        )

    # -- Workspaces and members ----------------------------------------

    def list_workspaces(self, ctx: PrincipalContext) -> list[dict[str, Any]]:
        return self._store.list(WORKSPACES, ctx.tenant_id)

    def create_workspace(self, ctx: PrincipalContext, data: dict[str, Any]) -> dict[str, Any]:
        name = str(data["name"]).strip()
        if not name:
            raise ValidationFailed("Workspace name must not be blank")
        record = self._store.create(
            WORKSPACES,
            ctx.tenant_id,
            {
                "name": name,
                "description": data.get("description", ""),
                "status": "active",
                "owner_id": data.get("owner_id") or ctx.principal_id,
            },
            id_prefix="ws_",
        )
        self._mutated(
            ctx,
            "workspace.created",
            "workspace",
            record["id"],
            event_type="workspace.created",
        )
        return record

    def get_workspace(self, ctx: PrincipalContext, workspace_id: str) -> dict[str, Any]:
        return self._ensure_workspace(ctx, workspace_id)

    def update_workspace(
        self, ctx: PrincipalContext, workspace_id: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        self._ensure_workspace(ctx, workspace_id)
        fields = {key: value for key, value in data.items() if value is not None}
        if "name" in fields and not str(fields["name"]).strip():
            raise ValidationFailed("Workspace name must not be blank")
        record = self._store.update(WORKSPACES, ctx.tenant_id, workspace_id, fields)
        if record is None:
            raise NotFound(f"Workspace {workspace_id!r} not found")
        self._mutated(
            ctx,
            "workspace.updated",
            "workspace",
            workspace_id,
            event_type="workspace.updated",
        )
        return record

    def delete_workspace(self, ctx: PrincipalContext, workspace_id: str) -> None:
        self._ensure_workspace(ctx, workspace_id)
        projects = [
            project
            for project in self._store.list(PROJECTS, ctx.tenant_id)
            if project.get("workspace_id") == workspace_id
        ]
        if projects:
            raise Conflict(
                f"Cannot delete workspace {workspace_id!r}: {len(projects)} project(s) reference it"
            )
        if not self._store.delete(WORKSPACES, ctx.tenant_id, workspace_id):
            raise NotFound(f"Workspace {workspace_id!r} not found")
        self._mutated(
            ctx,
            "workspace.deleted",
            "workspace",
            workspace_id,
            event_type="workspace.deleted",
        )

    def list_members(
        self, ctx: PrincipalContext, workspace_id: str | None = None
    ) -> list[dict[str, Any]]:
        if workspace_id is not None:
            self._ensure_workspace(ctx, workspace_id)
        members = self._store.list(MEMBERSHIP_COLLECTION, ctx.tenant_id)
        if workspace_id is not None:
            members = [member for member in members if member.get("workspace_id") == workspace_id]
        return members

    def create_member(
        self,
        ctx: PrincipalContext,
        data: dict[str, Any],
        workspace_id: str | None = None,
    ) -> dict[str, Any]:
        if workspace_id is not None:
            self._ensure_workspace(ctx, workspace_id)
        user_id = str(data["user_id"]).strip()
        if not user_id:
            raise ValidationFailed("user_id must not be blank")
        existing = [
            member
            for member in self._store.list(MEMBERSHIP_COLLECTION, ctx.tenant_id)
            if member.get("user_id") == user_id and member.get("workspace_id") == workspace_id
        ]
        if existing:
            raise Conflict(
                "Membership already exists",
                details={"user_id": user_id, "workspace_id": workspace_id},
            )
        record = self._store.create(
            MEMBERSHIP_COLLECTION,
            ctx.tenant_id,
            {
                "workspace_id": workspace_id,
                "user_id": user_id,
                "role": data.get("role", "member"),
                "status": "active",
                "email": data.get("email"),
                "display_name": data.get("display_name"),
            },
            id_prefix="mem_",
        )
        self._mutated(
            ctx,
            "member.created",
            "member",
            record["id"],
            event_type="member.created",
        )
        return record

    def update_member(
        self, ctx: PrincipalContext, member_id: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        member = self._require(MEMBERSHIP_COLLECTION, ctx, member_id, "Member")
        if member.get("role") == "owner" and data.get("role") not in (None, "owner"):
            owners = [
                item
                for item in self._store.list(MEMBERSHIP_COLLECTION, ctx.tenant_id)
                if item.get("role") == "owner" and item.get("status", "active") == "active"
            ]
            if len(owners) <= 1:
                raise Conflict("Cannot demote the last owner of a tenant")
        fields = {key: value for key, value in data.items() if value is not None}
        record = self._store.update(MEMBERSHIP_COLLECTION, ctx.tenant_id, member_id, fields)
        if record is None:
            raise NotFound(f"Member {member_id!r} not found")
        self._mutated(
            ctx,
            "member.updated",
            "member",
            member_id,
            event_type="member.updated",
        )
        return record

    def delete_member(self, ctx: PrincipalContext, member_id: str) -> None:
        member = self._require(MEMBERSHIP_COLLECTION, ctx, member_id, "Member")
        if member.get("role") == "owner":
            owners = [
                item
                for item in self._store.list(MEMBERSHIP_COLLECTION, ctx.tenant_id)
                if item.get("role") == "owner" and item.get("status", "active") == "active"
            ]
            if len(owners) <= 1:
                raise Conflict("Cannot remove the last owner of a tenant")
        if not self._store.delete(MEMBERSHIP_COLLECTION, ctx.tenant_id, member_id):
            raise NotFound(f"Member {member_id!r} not found")
        self._mutated(
            ctx,
            "member.deleted",
            "member",
            member_id,
            event_type="member.deleted",
        )

    # -- Projects -------------------------------------------------------

    def list_projects(self, ctx: PrincipalContext) -> list[dict[str, Any]]:
        return self._store.list(PROJECTS, ctx.tenant_id)

    def create_project(self, ctx: PrincipalContext, data: dict[str, Any]) -> dict[str, Any]:
        name = str(data["name"]).strip()
        if not name:
            raise ValidationFailed("Project name must not be blank")
        business_id = data.get("business_id")
        workspace_id = data.get("workspace_id")
        if business_id:
            self._ensure_business(ctx, str(business_id))
        if workspace_id:
            self._ensure_workspace(ctx, str(workspace_id))
        record = self._store.create(
            PROJECTS,
            ctx.tenant_id,
            {
                "name": name,
                "description": data.get("description", ""),
                "business_id": business_id,
                "workspace_id": workspace_id,
                "stage": data.get("stage", "plan"),
                "status": "active",
            },
            id_prefix="proj_",
        )
        self._mutated(
            ctx,
            "project.created",
            "project",
            record["id"],
            event_type="project.created",
        )
        return record

    def get_project(self, ctx: PrincipalContext, project_id: str) -> dict[str, Any]:
        return self._ensure_project(ctx, project_id)

    def update_project(
        self, ctx: PrincipalContext, project_id: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        self._ensure_project(ctx, project_id)
        fields = {key: value for key, value in data.items() if value is not None}
        if "business_id" in fields:
            self._ensure_business(ctx, str(fields["business_id"]))
        if "workspace_id" in fields:
            self._ensure_workspace(ctx, str(fields["workspace_id"]))
        record = self._store.update(PROJECTS, ctx.tenant_id, project_id, fields)
        if record is None:
            raise NotFound(f"Project {project_id!r} not found")
        self._mutated(
            ctx,
            "project.updated",
            "project",
            project_id,
            event_type="project.updated",
        )
        return record

    def delete_project(self, ctx: PrincipalContext, project_id: str) -> None:
        self._ensure_project(ctx, project_id)
        agents = self._services.repos.agents.list_agents(project_id)
        if agents:
            raise Conflict(
                f"Cannot delete project {project_id!r}: {len(agents)} agent(s) reference it"
            )
        workflows = self._services.repos.workflows.list_workflows(project_id)
        if workflows:
            raise Conflict(
                f"Cannot delete project {project_id!r}: {len(workflows)} workflow(s) reference it"
            )
        if not self._store.delete(PROJECTS, ctx.tenant_id, project_id):
            raise NotFound(f"Project {project_id!r} not found")
        self._mutated(
            ctx,
            "project.deleted",
            "project",
            project_id,
            event_type="project.deleted",
        )

    # -- Integrations ---------------------------------------------------

    def _catalog_descriptors(self) -> list[dict[str, Any]]:
        try:
            from modelbridge.integrations import (
                build_tier1_registry,
                build_tier2_registry,
                build_tier3_registry,
                build_tier4_registry,
            )

            catalog: dict[str, dict[str, Any]] = {}
            for builder in (
                build_tier1_registry,
                build_tier2_registry,
                build_tier3_registry,
                build_tier4_registry,
            ):
                registry = builder()
                for descriptor in registry.list_all():
                    data = {
                        "integration_id": descriptor.integration_id,
                        "name": descriptor.name,
                        "version": descriptor.version,
                        "integration_type": descriptor.integration_type,
                        "capabilities": list(descriptor.capabilities),
                        "permissions": list(descriptor.permissions),
                        "auth_scheme": descriptor.auth_scheme,
                        "supported_operations": list(descriptor.supported_operations),
                    }
                    catalog[descriptor.integration_id] = data
            return list(catalog.values())
        except Exception:  # pragma: no cover - catalog is optional metadata
            return []

    def _integration_health(self, integration_id: str) -> str:
        try:
            health = self._api._connector_registry.health(integration_id)
        except Exception:  # pragma: no cover - defensive, registry is optional
            return "unknown"
        if health is None:
            return "unknown"
        status = getattr(health, "status", "unknown")
        return str(getattr(status, "value", status))

    def list_integrations(self, ctx: PrincipalContext) -> list[dict[str, Any]]:
        states = {
            record["integration_id"]: record
            for record in self._store.list(INTEGRATION_STATES, ctx.tenant_id)
            if record.get("integration_id")
        }
        merged: dict[str, dict[str, Any]] = {}
        for descriptor in self._catalog_descriptors():
            merged[str(descriptor["integration_id"])] = dict(descriptor)
        for descriptor in self._api.list_integrations():
            merged[str(descriptor["integration_id"])] = dict(descriptor)
        for integration_id, state in states.items():
            entry = merged.setdefault(
                integration_id,
                {
                    "integration_id": integration_id,
                    "name": state.get("name", integration_id),
                    "version": "1.0.0",
                    "integration_type": "custom",
                    "capabilities": [],
                    "permissions": [],
                    "auth_scheme": "none",
                    "supported_operations": [],
                },
            )
            entry["enabled"] = bool(state.get("enabled", False))
        for entry in merged.values():
            entry["tenant_id"] = ctx.tenant_id
            entry.setdefault("enabled", False)
            entry["health"] = self._integration_health(str(entry["integration_id"]))
        return sorted(merged.values(), key=lambda item: str(item.get("name", "")))

    def register_integration(self, ctx: PrincipalContext, data: dict[str, Any]) -> dict[str, Any]:
        payload = dict(data)
        payload.setdefault("integration_id", make_id("int_"))
        try:
            descriptor = self._api.register_integration(payload)
        except Exception as exc:
            raise BadRequest(f"Integration registration failed: {exc}") from exc
        integration_id = str(descriptor.get("integration_id", payload["integration_id"]))
        self._store.upsert(
            INTEGRATION_STATES,
            ctx.tenant_id,
            f"integration_{ctx.tenant_id}_{integration_id}",
            {
                "integration_id": integration_id,
                "name": descriptor.get("name", integration_id),
                "enabled": True,
            },
        )
        self._mutated(
            ctx,
            "integration.registered",
            "integration",
            integration_id,
            event_type="integration.registered",
        )
        return self.get_integration(ctx, integration_id)

    def get_integration(self, ctx: PrincipalContext, integration_id: str) -> dict[str, Any]:
        for item in self.list_integrations(ctx):
            if item.get("integration_id") == integration_id:
                return item
        raise NotFound(
            f"Integration {integration_id!r} not found",
            details={"integration_id": integration_id},
        )

    def update_integration(
        self, ctx: PrincipalContext, integration_id: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        current = self.get_integration(ctx, integration_id)
        enabled = data.get("enabled")
        if enabled is True:
            self._api.enable_integration(integration_id)
        elif enabled is False:
            self._api.disable_integration(integration_id)
        self._store.upsert(
            INTEGRATION_STATES,
            ctx.tenant_id,
            f"integration_{ctx.tenant_id}_{integration_id}",
            {
                "integration_id": integration_id,
                "name": current.get("name", integration_id),
                "enabled": bool(enabled) if enabled is not None else current.get("enabled", False),
            },
        )
        self._mutated(
            ctx,
            "integration.updated",
            "integration",
            integration_id,
            event_type="integration.updated",
        )
        return self.get_integration(ctx, integration_id)

    def delete_integration(self, ctx: PrincipalContext, integration_id: str) -> None:
        self.get_integration(ctx, integration_id)
        record_id = f"integration_{ctx.tenant_id}_{integration_id}"
        self._store.delete(INTEGRATION_STATES, ctx.tenant_id, record_id)
        self._mutated(
            ctx,
            "integration.deleted",
            "integration",
            integration_id,
            event_type="integration.deleted",
        )

    # -- Providers and models ------------------------------------------

    def list_providers(self, ctx: PrincipalContext) -> list[dict[str, Any]]:
        models = self._model_records()
        counts: dict[str, int] = {}
        for model in models:
            provider = str(model.get("provider_id") or model.get("owned_by") or "unknown")
            counts[provider] = counts.get(provider, 0) + 1
        out: list[dict[str, Any]] = []
        for card in self._api.provider_cards():
            provider_id = str(card.get("provider_id", "unknown"))
            out.append(
                {
                    "provider_id": provider_id,
                    "name": card.get("display_name", provider_id),
                    "status": "available",
                    "models": counts.get(provider_id, 0),
                    "metadata": {
                        "provider_type": card.get("provider_type"),
                        "credential_required": card.get("credential_required"),
                    },
                }
            )
        return out

    def _model_records(self) -> list[dict[str, Any]]:
        payload = self._api.stored_models()
        data = payload.get("data") if isinstance(payload, dict) else None
        return list(data) if isinstance(data, list) else []

    def list_models(self, ctx: PrincipalContext) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for model in self._model_records():
            provider = str(model.get("provider_id") or model.get("owned_by") or "unknown")
            out.append(
                {
                    "id": str(model.get("id", "")),
                    "provider": provider,
                    "name": model.get("display_name") or model.get("id", ""),
                    "context_window": model.get("context_window"),
                    "capabilities": list(model.get("capabilities", [])),
                    "metadata": {
                        "stale": model.get("stale"),
                        "stale_reason": model.get("stale_reason"),
                        "last_seen_at": model.get("last_seen_at"),
                    },
                }
            )
        return out

    # -- Agents and workforce ------------------------------------------

    def list_agents(self, ctx: PrincipalContext) -> list[dict[str, Any]]:
        return self._tenant_agents(ctx.tenant_id)

    def create_agent(self, ctx: PrincipalContext, data: dict[str, Any]) -> dict[str, Any]:
        name = str(data["name"]).strip()
        if not name:
            raise ValidationFailed("Agent name must not be blank")
        project_id = data.get("project_id")
        if project_id:
            self._ensure_project(ctx, str(project_id))
        try:
            record = self._services.agents.create_agent(
                name=name,
                agent_type=str(data.get("type", "generic")),
                config=data.get("config") or {},
                project_id=project_id,
                owner_id=data.get("owner_id") or ctx.principal_id,
            )
        except Exception as exc:
            raise BadRequest(f"Agent creation failed: {exc}") from exc
        record = (
            self._services.repos.agents.update(record["id"], {"tenant_id": ctx.tenant_id}) or record
        )
        self._mutated(
            ctx,
            "agent.created",
            "agent",
            str(record["id"]),
            event_type="agent.created",
        )
        return record

    def get_agent(self, ctx: PrincipalContext, agent_id: str) -> dict[str, Any]:
        for record in self._tenant_agents(ctx.tenant_id):
            if record.get("id") == agent_id:
                return record
        raise NotFound(f"Agent {agent_id!r} not found", details={"id": agent_id})

    def update_agent(
        self, ctx: PrincipalContext, agent_id: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        self.get_agent(ctx, agent_id)
        if data.get("project_id"):
            self._ensure_project(ctx, str(data["project_id"]))
        fields = {key: value for key, value in data.items() if value is not None}
        record = self._services.repos.agents.update(agent_id, fields)
        if record is None:
            raise NotFound(f"Agent {agent_id!r} not found")
        self._mutated(
            ctx,
            "agent.updated",
            "agent",
            agent_id,
            event_type="agent.updated",
        )
        return record

    def delete_agent(self, ctx: PrincipalContext, agent_id: str) -> None:
        self.get_agent(ctx, agent_id)
        if not self._services.repos.agents.delete(agent_id):
            raise NotFound(f"Agent {agent_id!r} not found")
        self._mutated(
            ctx,
            "agent.deleted",
            "agent",
            agent_id,
            event_type="agent.deleted",
        )

    def heartbeat(self, ctx: PrincipalContext, agent_id: str, status: str) -> dict[str, Any]:
        self.get_agent(ctx, agent_id)
        record = self._services.repos.agents.update(
            agent_id,
            {"last_heartbeat": _now(), "health_status": status, "status": "running"},
        )
        if record is None:
            raise NotFound(f"Agent {agent_id!r} not found")
        self._mutated(
            ctx,
            "agent.heartbeat",
            "agent",
            agent_id,
            event_type="agent.heartbeat",
        )
        return record

    def workforce(self, ctx: PrincipalContext) -> dict[str, Any]:
        agents = self._tenant_agents(ctx.tenant_id)
        counts = {"healthy": 0, "degraded": 0, "offline": 0}
        for agent in agents:
            status = str(agent.get("health_status", "unknown"))
            if status in counts:
                counts[status] += 1
            elif status == "unhealthy":
                counts["degraded"] += 1
            else:
                counts["offline"] += 1
        return {
            "total": len(agents),
            "healthy": counts["healthy"],
            "degraded": counts["degraded"],
            "offline": counts["offline"],
            "agents": agents,
        }

    # -- Context --------------------------------------------------------

    @staticmethod
    def _public_context(record: dict[str, Any], *, include_content: bool = False) -> dict[str, Any]:
        output = {key: value for key, value in record.items() if key != "content"}
        if include_content:
            output["content"] = record.get("content", "")
        return output

    def list_context(self, ctx: PrincipalContext) -> list[dict[str, Any]]:
        return [self._public_context(record) for record in self._store.list(CONTEXT, ctx.tenant_id)]

    def create_context(self, ctx: PrincipalContext, data: dict[str, Any]) -> dict[str, Any]:
        content = str(data.get("content", ""))
        record = self._store.create(
            CONTEXT,
            ctx.tenant_id,
            {
                "name": str(data["name"]).strip(),
                "source": data.get("source", "manual"),
                "format": data.get("format", "text"),
                "content": content,
                "content_hash": hashlib.sha256(content.encode()).hexdigest(),
                "size_bytes": len(content.encode()),
                "provenance": data.get("provenance") or {},
            },
            id_prefix="ctx_",
        )
        self._mutated(
            ctx,
            "context.created",
            "context",
            record["id"],
            event_type="context.created",
        )
        return self._public_context(record, include_content=True)

    def get_context(self, ctx: PrincipalContext, context_id: str) -> dict[str, Any]:
        record = self._require(CONTEXT, ctx, context_id, "Context package")
        return self._public_context(record, include_content=True)

    def delete_context(self, ctx: PrincipalContext, context_id: str) -> None:
        self._require(CONTEXT, ctx, context_id, "Context package")
        if not self._store.delete(CONTEXT, ctx.tenant_id, context_id):
            raise NotFound(f"Context package {context_id!r} not found")
        self._mutated(
            ctx,
            "context.deleted",
            "context",
            context_id,
            event_type="context.deleted",
        )

    # -- Workflows ------------------------------------------------------

    def list_workflows(self, ctx: PrincipalContext) -> list[dict[str, Any]]:
        return self._tenant_workflows(ctx.tenant_id)

    def create_workflow(self, ctx: PrincipalContext, data: dict[str, Any]) -> dict[str, Any]:
        project_id = data.get("project_id")
        if project_id:
            self._ensure_project(ctx, str(project_id))
        try:
            record = self._services.workflows.create_workflow(
                name=str(data["name"]).strip(),
                steps=list(data["steps"]),
                project_id=project_id,
            )
        except Exception as exc:
            raise BadRequest(f"Workflow creation failed: {exc}") from exc
        record = (
            self._services.repos.workflows.update(record["id"], {"tenant_id": ctx.tenant_id})
            or record
        )
        self._mutated(
            ctx,
            "workflow.created",
            "workflow",
            str(record["id"]),
            event_type="workflow.created",
        )
        return record

    def get_workflow(self, ctx: PrincipalContext, workflow_id: str) -> dict[str, Any]:
        for record in self._tenant_workflows(ctx.tenant_id):
            if record.get("id") == workflow_id:
                return record
        raise NotFound(f"Workflow {workflow_id!r} not found", details={"id": workflow_id})

    def update_workflow(
        self, ctx: PrincipalContext, workflow_id: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        self.get_workflow(ctx, workflow_id)
        fields = {key: value for key, value in data.items() if value is not None}
        record = self._services.repos.workflows.update(workflow_id, fields)
        if record is None:
            raise NotFound(f"Workflow {workflow_id!r} not found")
        self._mutated(
            ctx,
            "workflow.updated",
            "workflow",
            workflow_id,
            event_type="workflow.updated",
        )
        return record

    def delete_workflow(self, ctx: PrincipalContext, workflow_id: str) -> None:
        self.get_workflow(ctx, workflow_id)
        executions = [
            execution
            for execution in self._services.repos.executions.list_executions(workflow_id)
            if execution.get("status") in {"queued", "running", "paused"}
        ]
        if executions:
            raise Conflict(
                f"Cannot delete workflow {workflow_id!r}: active executions reference it"
            )
        if not self._services.repos.workflows.delete(workflow_id):
            raise NotFound(f"Workflow {workflow_id!r} not found")
        self._mutated(
            ctx,
            "workflow.deleted",
            "workflow",
            workflow_id,
            event_type="workflow.deleted",
        )

    # -- Executions -----------------------------------------------------

    def list_executions(self, ctx: PrincipalContext) -> list[dict[str, Any]]:
        return self._tenant_executions(ctx.tenant_id)

    def create_execution(self, ctx: PrincipalContext, data: dict[str, Any]) -> dict[str, Any]:
        workflow_id = str(data["workflow_id"])
        self.get_workflow(ctx, workflow_id)
        record = self._services.repos.executions.create_execution(
            workflow_id, status="queued", input_data=data.get("input") or {}
        )
        record = (
            self._services.repos.executions.update(record["id"], {"tenant_id": ctx.tenant_id})
            or record
        )
        self._mutated(
            ctx,
            "execution.created",
            "execution",
            str(record["id"]),
            event_type="execution.created",
        )
        return record

    def get_execution(self, ctx: PrincipalContext, execution_id: str) -> dict[str, Any]:
        for record in self._tenant_executions(ctx.tenant_id):
            if record.get("id") == execution_id:
                return record
        raise NotFound(f"Execution {execution_id!r} not found", details={"id": execution_id})

    def transition_execution(
        self, ctx: PrincipalContext, execution_id: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        self.get_execution(ctx, execution_id)
        try:
            record = self._services.executions.transition_execution(
                execution_id,
                str(data["status"]),
                output=data.get("output"),
                error=data.get("error"),
            )
        except Exception as exc:
            raise Conflict(f"Execution transition failed: {exc}") from exc
        self._mutated(
            ctx,
            f"execution.{data['status']}",
            "execution",
            execution_id,
            event_type=f"execution.{data['status']}",
        )
        return record

    # -- Approvals ------------------------------------------------------

    def list_approvals(self, ctx: PrincipalContext) -> list[dict[str, Any]]:
        return self._store.list(APPROVALS, ctx.tenant_id)

    def create_approval(self, ctx: PrincipalContext, data: dict[str, Any]) -> dict[str, Any]:
        record = self._store.create(
            APPROVALS,
            ctx.tenant_id,
            {
                "action": str(data["action"]),
                "resource_type": data.get("resource_type"),
                "resource_id": data.get("resource_id"),
                "requested_by": ctx.principal_id,
                "status": "pending",
                "reason": data.get("reason", ""),
                "decided_by": None,
                "decided_at": None,
                "expires_at": data.get("expires_at"),
                "metadata": data.get("metadata") or {},
            },
            id_prefix="apr_",
        )
        self._mutated(
            ctx,
            "approval.requested",
            "approval",
            record["id"],
            event_type="approval.requested",
        )
        return record

    def get_approval(self, ctx: PrincipalContext, approval_id: str) -> dict[str, Any]:
        return self._require(APPROVALS, ctx, approval_id, "Approval")

    def _decide(
        self,
        ctx: PrincipalContext,
        approval_id: str,
        decision: str,
        reason: str,
    ) -> dict[str, Any]:
        approval = self.get_approval(ctx, approval_id)
        if approval.get("status") != "pending":
            raise ApprovalInvalid(
                f"Approval {approval_id!r} is {approval.get('status')!r}, not pending"
            )
        if ctx.principal_id == approval.get("requested_by") and ctx.role != "owner":
            raise Forbidden("Requesters cannot approve their own requests")
        record = self._store.update(
            APPROVALS,
            ctx.tenant_id,
            approval_id,
            {
                "status": decision,
                "decided_by": ctx.principal_id,
                "decided_at": _now(),
                "reason": reason or approval.get("reason", ""),
            },
        )
        if record is None:
            raise NotFound(f"Approval {approval_id!r} not found")
        self._mutated(
            ctx,
            f"approval.{decision}",
            "approval",
            approval_id,
            event_type=f"approval.{decision}",
        )
        return record

    def approve(self, ctx: PrincipalContext, approval_id: str, reason: str = "") -> dict[str, Any]:
        return self._decide(ctx, approval_id, "approved", reason)

    def deny(self, ctx: PrincipalContext, approval_id: str, reason: str = "") -> dict[str, Any]:
        return self._decide(ctx, approval_id, "denied", reason)

    def revoke(self, ctx: PrincipalContext, approval_id: str, reason: str = "") -> dict[str, Any]:
        approval = self.get_approval(ctx, approval_id)
        if approval.get("status") != "approved":
            raise ApprovalInvalid(
                f"Approval {approval_id!r} is {approval.get('status')!r}, not approved"
            )
        record = self._store.update(
            APPROVALS,
            ctx.tenant_id,
            approval_id,
            {
                "status": "revoked",
                "decided_by": ctx.principal_id,
                "decided_at": _now(),
                "reason": reason or approval.get("reason", ""),
            },
        )
        if record is None:
            raise NotFound(f"Approval {approval_id!r} not found")
        self._mutated(
            ctx,
            "approval.revoked",
            "approval",
            approval_id,
            event_type="approval.revoked",
        )
        return record

    # -- Permissions ----------------------------------------------------

    def list_policies(self, ctx: PrincipalContext) -> list[dict[str, Any]]:
        engine = self._api._authorization_engine
        out: list[dict[str, Any]] = []
        for action, (decision, scopes) in engine._policy.items():
            out.append(
                {
                    "action": action,
                    "decision": decision.value,
                    "scopes": sorted(scope.value for scope in scopes),
                    "mutable": action not in _MUTABLE_POLICY_EXCEPTIONS,
                }
            )
        return sorted(out, key=lambda item: str(item["action"]))

    def update_policy(
        self, ctx: PrincipalContext, action: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        if action in _MUTABLE_POLICY_EXCEPTIONS:
            raise Forbidden(
                f"Policy {action!r} is immutable through the dashboard API",
                details={"action": action},
            )
        engine = self._api._authorization_engine
        if action not in engine._policy:
            raise NotFound(f"Policy {action!r} not found", details={"action": action})
        try:
            scopes = {Scope(scope) for scope in data.get("scopes", [])}
            decision = Permission(str(data["decision"]))
        except ValueError as exc:
            raise ValidationFailed(f"Invalid policy value: {exc}") from exc
        engine.register_policy(action, decision, scopes)
        self._mutated(
            ctx,
            "permission.policy_updated",
            "permission",
            action,
            event_type="permission.policy_updated",
        )
        return {
            "action": action,
            "decision": decision.value,
            "scopes": sorted(scope.value for scope in scopes),
            "mutable": True,
        }

    def effective_permissions(self, ctx: PrincipalContext) -> dict[str, Any]:
        return {
            "principal_id": ctx.principal_id,
            "tenant_id": ctx.tenant_id,
            "role": ctx.role,
            "permissions": self.list_policies(ctx),
        }

    # -- Connections ----------------------------------------------------

    def list_connections(self, ctx: PrincipalContext) -> list[dict[str, Any]]:
        return self._store.list(CONNECTIONS, ctx.tenant_id)

    def create_connection(self, ctx: PrincipalContext, data: dict[str, Any]) -> dict[str, Any]:
        config = data.get("config") or {}
        _reject_secrets(config)
        credential_ref = data.get("credential_ref")
        if credential_ref and not str(credential_ref).startswith(("vault:", "keyring:")):
            raise ValidationFailed(
                "credential_ref must reference the vault or keyring",
                details={"credential_ref": credential_ref},
            )
        record = self._store.create(
            CONNECTIONS,
            ctx.tenant_id,
            {
                "name": str(data["name"]).strip(),
                "provider": str(data["provider"]).strip(),
                "category": data.get("category", "custom"),
                "status": "configured",
                "credential_ref": credential_ref,
                "config": config,
                "last_checked_at": None,
            },
            id_prefix="conn_",
        )
        self._mutated(
            ctx,
            "connection.created",
            "connection",
            record["id"],
            event_type="connection.created",
        )
        return record

    def get_connection(self, ctx: PrincipalContext, connection_id: str) -> dict[str, Any]:
        return self._require(CONNECTIONS, ctx, connection_id, "Connection")

    def update_connection(
        self, ctx: PrincipalContext, connection_id: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        self.get_connection(ctx, connection_id)
        fields = {key: value for key, value in data.items() if value is not None}
        if "config" in fields:
            _reject_secrets(fields["config"])
        credential_ref = fields.get("credential_ref")
        if credential_ref and not str(credential_ref).startswith(("vault:", "keyring:")):
            raise ValidationFailed("credential_ref must reference the vault or keyring")
        record = self._store.update(CONNECTIONS, ctx.tenant_id, connection_id, fields)
        if record is None:
            raise NotFound(f"Connection {connection_id!r} not found")
        self._mutated(
            ctx,
            "connection.updated",
            "connection",
            connection_id,
            event_type="connection.updated",
        )
        return record

    def delete_connection(self, ctx: PrincipalContext, connection_id: str) -> None:
        self.get_connection(ctx, connection_id)
        if not self._store.delete(CONNECTIONS, ctx.tenant_id, connection_id):
            raise NotFound(f"Connection {connection_id!r} not found")
        self._mutated(
            ctx,
            "connection.deleted",
            "connection",
            connection_id,
            event_type="connection.deleted",
        )

    def test_connection(self, ctx: PrincipalContext, connection_id: str) -> dict[str, Any]:
        connection = self.get_connection(ctx, connection_id)
        provider = str(connection.get("provider", ""))
        status = "unverified"
        detail = "No registered connector exposes a health check for this provider"
        try:
            health = self._api._connector_registry.health(provider)
        except Exception:  # pragma: no cover - defensive
            health = None
        if health is not None:
            raw_status = getattr(health, "status", "unknown")
            status = str(getattr(raw_status, "value", raw_status))
            detail = str(getattr(health, "message", "") or "Connector health check completed")
        updated = self._store.update(
            CONNECTIONS,
            ctx.tenant_id,
            connection_id,
            {"last_checked_at": _now(), "status": status},
        )
        self._mutated(
            ctx,
            "connection.tested",
            "connection",
            connection_id,
            event_type="connection.tested",
        )
        return {
            "connection_id": connection_id,
            "provider": provider,
            "status": status,
            "detail": detail,
            "checked_at": _now(),
            "connection": updated,
        }

    # -- Audit ----------------------------------------------------------

    def list_audit(self, ctx: PrincipalContext) -> list[dict[str, Any]]:
        return self._store.list(AUDITS, ctx.tenant_id)

    def get_audit(self, ctx: PrincipalContext, audit_id: str) -> dict[str, Any]:
        return self._require(AUDITS, ctx, audit_id, "Audit record")

    def create_audit(self, ctx: PrincipalContext, data: dict[str, Any]) -> dict[str, Any]:
        record = self._audit(
            ctx,
            str(data["action"]),
            target_type=data.get("target_type"),
            target_id=data.get("target_id"),
            metadata=data.get("metadata") or {},
        )
        self._event(
            ctx,
            "audit.recorded",
            resource_type="audit",
            resource_id=str(record["id"]),
        )
        return record

    # -- Observability --------------------------------------------------

    def observability(self, ctx: PrincipalContext) -> dict[str, Any]:
        try:
            metrics = self._api._metrics.snapshot()
        except Exception:  # pragma: no cover - metrics are best effort
            metrics = {}
        try:
            storage = self._services.verify_integrity()
        except Exception as exc:  # pragma: no cover - defensive
            storage = {"status": "error", "error": str(exc)}
        connectors = self._api.list_connectors()
        healthy = sum(
            1
            for connector in connectors
            if (connector.get("health") or {}).get("status") in {"healthy", "ok", "connected"}
        )
        events = self._store.list(EVENTS, ctx.tenant_id)
        return {
            "status": "ok",
            "server_time": _now(),
            "metrics": metrics,
            "storage": storage,
            "integrations": {
                "connectors": len(connectors),
                "healthy": healthy,
            },
            "events": {"total": len(events)},
        }

    # -- Usage ----------------------------------------------------------

    def list_usage(self, ctx: PrincipalContext) -> list[dict[str, Any]]:
        return self._store.list(USAGE, ctx.tenant_id)

    def record_usage(self, ctx: PrincipalContext, data: dict[str, Any]) -> dict[str, Any]:
        prompt = int(data.get("prompt_tokens", 0))
        completion = int(data.get("completion_tokens", 0))
        record = self._store.create(
            USAGE,
            ctx.tenant_id,
            {
                "provider": str(data["provider"]),
                "model": str(data["model"]),
                "prompt_tokens": prompt,
                "completion_tokens": completion,
                "total_tokens": prompt + completion,
                "cost_usd": float(data.get("cost_usd", 0.0)),
                "recorded_at": data.get("recorded_at") or _now(),
                "metadata": data.get("metadata") or {},
            },
            id_prefix="use_",
        )
        self._event(
            ctx,
            "usage.recorded",
            resource_type="usage",
            resource_id=str(record["id"]),
        )
        return record

    def usage_summary(self, ctx: PrincipalContext) -> dict[str, Any]:
        records = self._store.list(USAGE, ctx.tenant_id)
        by_provider: dict[str, dict[str, Any]] = {}
        by_model: dict[str, dict[str, Any]] = {}
        total_tokens = 0
        prompt_tokens = 0
        completion_tokens = 0
        total_cost = 0.0
        for record in records:
            tokens = int(record.get("total_tokens", 0))
            prompt = int(record.get("prompt_tokens", 0))
            completion = int(record.get("completion_tokens", 0))
            cost = float(record.get("cost_usd", 0.0))
            total_tokens += tokens
            prompt_tokens += prompt
            completion_tokens += completion
            total_cost += cost
            provider = str(record.get("provider", "unknown"))
            model = str(record.get("model", "unknown"))
            for bucket, key in ((by_provider, provider), (by_model, model)):
                entry = bucket.setdefault(
                    key,
                    {"requests": 0, "tokens": 0, "cost_usd": 0.0},
                )
                entry["requests"] += 1
                entry["tokens"] += tokens
                entry["cost_usd"] = round(float(entry["cost_usd"]) + cost, 6)
        return {
            "total_requests": len(records),
            "total_tokens": total_tokens,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_cost_usd": round(total_cost, 6),
            "by_provider": [
                {"provider": key, **value} for key, value in sorted(by_provider.items())
            ],
            "by_model": [{"model": key, **value} for key, value in sorted(by_model.items())],
        }

    # -- Settings -------------------------------------------------------

    def get_settings(self, ctx: PrincipalContext) -> dict[str, Any]:
        record = self._store.get(SETTINGS, ctx.tenant_id, ctx.tenant_id)
        if record is None:
            record = self._store.create(
                SETTINGS,
                ctx.tenant_id,
                {
                    "display_name": "",
                    "default_workspace_id": None,
                    "approval_mode": "ask",
                    "audit_retention_days": 90,
                    "notifications": {},
                    "feature_flags": {},
                },
                record_id=ctx.tenant_id,
            )
        return record

    def update_settings(self, ctx: PrincipalContext, data: dict[str, Any]) -> dict[str, Any]:
        self.get_settings(ctx)
        fields = {key: value for key, value in data.items() if value is not None}
        workspace_id = fields.get("default_workspace_id")
        if workspace_id:
            self._ensure_workspace(ctx, str(workspace_id))
        record = self._store.update(SETTINGS, ctx.tenant_id, ctx.tenant_id, fields)
        if record is None:
            raise NotFound("Settings not found")
        self._mutated(
            ctx,
            "settings.updated",
            "settings",
            ctx.tenant_id,
            event_type="settings.updated",
        )
        return record

    # -- Events ---------------------------------------------------------

    def list_events(self, ctx: PrincipalContext) -> list[dict[str, Any]]:
        return self._store.list(EVENTS, ctx.tenant_id)

    def get_event(self, ctx: PrincipalContext, event_id: str) -> dict[str, Any]:
        return self._require(EVENTS, ctx, event_id, "Event")

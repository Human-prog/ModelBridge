"""Service layer for ModelBridge durable JSON state (Milestone 2).

Services sit between repositories and the API layer.  They own:
  - Validation of business rules (e.g. a project must exist before
    creating an agent in it)
  - State transitions (e.g. execution: queued -> running -> completed)
  - Coordinating multiple repositories in a single operation

Services contain no API response formatting and no HTTP concerns.
They raise domain errors (subclasses of ModelBridgeError) when
business rules are violated.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, ClassVar

from modelbridge.core.errors import ModelBridgeError
from modelbridge.persistence.repositories import Repositories
from modelbridge.persistence.tenant import (
    TENANT_PLANS,
    IdentityProvider,
    TenantQuotas,
)
from modelbridge.workspaces.service import WorkspaceService


class ServiceError(ModelBridgeError):
    """Base class for service-layer business rule violations."""


class NotFoundError(ServiceError):
    """Raised when a referenced record does not exist."""


class InvalidTransitionError(ServiceError):
    """Raised when a state transition is not allowed."""


class ValidationError(ServiceError):
    """Raised when input fails business validation."""


class ProjectService:
    """Service for Project lifecycle."""

    def __init__(self, repos: Repositories) -> None:
        self._repos = repos

    def create_project(self, name: str, description: str = "") -> dict[str, Any]:
        if not name or not name.strip():
            raise ValidationError("Project name must not be blank")
        from modelbridge.api.middleware.tenant_context import TenantContext

        tenant_id = TenantContext.get_tenant_id()
        project = self._repos.projects.create_project(name.strip(), description, tenant_id)
        return project

    def get_project(self, project_id: str) -> dict[str, Any]:
        project = self._repos.projects.get_project(project_id)
        if project is None:
            raise NotFoundError(f"Project {project_id!r} not found")
        from modelbridge.api.middleware.tenant_context import TenantContext

        tenant_id = TenantContext.get_tenant_id()
        project_tenant_id = project.get("tenant_id")
        if project_tenant_id is not None and tenant_id and project_tenant_id != tenant_id:
            raise NotFoundError(f"Project {project_id!r} not found")
        return project

    def list_projects(self) -> list[dict[str, Any]]:
        from modelbridge.api.middleware.tenant_context import TenantContext

        tenant_id = TenantContext.get_tenant_id()
        return self._repos.projects.list_projects(tenant_id)

    def count_projects(self) -> int:
        from modelbridge.api.middleware.tenant_context import TenantContext

        tenant_id = TenantContext.require_tenant_id()
        return self._repos.projects.count_projects(tenant_id)

    def delete_project(self, project_id: str) -> None:
        from modelbridge.api.middleware.tenant_context import TenantContext

        tenant_id = TenantContext.get_tenant_id()
        project = self._repos.projects.get_project(project_id)
        if project is None:
            raise NotFoundError(f"Project {project_id!r} not found")
        project_tenant_id = project.get("tenant_id")
        if project_tenant_id is not None and tenant_id and project_tenant_id != tenant_id:
            raise NotFoundError(f"Project {project_id!r} not found")

        # Guard: refuse deletion if agents or workflows reference this project
        agents = self._repos.agents.list_agents(project_id)
        if agents:
            raise ServiceError(
                f"Cannot delete project {project_id!r}: {len(agents)} agent(s) reference it"
            )
        workflows = self._repos.workflows.list_workflows(project_id)
        if workflows:
            raise ServiceError(
                f"Cannot delete project {project_id!r}: {len(workflows)} workflow(s) reference it"
            )
        if not self._repos.projects.delete(project_id):
            raise NotFoundError(f"Project {project_id!r} not found")


class AgentService:
    """Service for Agent lifecycle."""

    def __init__(self, repos: Repositories) -> None:
        self._repos = repos

    def create_agent(
        self,
        name: str,
        agent_type: str,
        config: dict[str, Any] | None = None,
        project_id: str | None = None,
        owner_id: str | None = None,
    ) -> dict[str, Any]:
        if not name or not name.strip():
            raise ValidationError("Agent name must not be blank")
        if project_id is not None:
            project = self._repos.projects.get_project(project_id)
            if project is None:
                raise NotFoundError(f"Project {project_id!r} not found")
        return self._repos.agents.create_agent(
            name.strip(), agent_type, config, project_id, owner_id=owner_id
        )

    def get_agent(self, agent_id: str) -> dict[str, Any]:
        agent = self._repos.agents.get_agent(agent_id)
        if agent is None:
            raise NotFoundError(f"Agent {agent_id!r} not found")
        self._check_agent_tenant(agent)
        return agent

    def _check_agent_tenant(self, agent: dict[str, Any]) -> None:
        from modelbridge.api.middleware.tenant_context import TenantContext

        tenant_id = TenantContext.get_tenant_id()
        project_id = agent.get("project_id")
        if not project_id or not tenant_id:
            return
        project = self._repos.projects.get_project(project_id)
        if project is None:
            raise NotFoundError("Agent not found in current tenant")
        project_tenant_id = project.get("tenant_id")
        if project_tenant_id is not None and project_tenant_id != tenant_id:
            raise NotFoundError("Agent not found in current tenant")

    def list_agents(self, project_id: str | None = None) -> list[dict[str, Any]]:
        if project_id is not None:
            project = self._repos.projects.get_project(project_id)
            if project is None:
                raise NotFoundError(f"Project {project_id!r} not found")
        return self._repos.agents.list_agents(project_id)

    def update_agent(self, agent_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        agent = self._repos.agents.get(agent_id)
        if agent is None:
            raise NotFoundError(f"Agent {agent_id!r} not found")
        self._check_agent_tenant(agent)
        result = self._repos.agents.update(agent_id, fields)
        if result is None:
            raise NotFoundError(f"Agent {agent_id!r} not found")
        return result

    def delete_agent(self, agent_id: str) -> None:
        agent = self._repos.agents.get_agent(agent_id)
        if agent is None:
            raise NotFoundError(f"Agent {agent_id!r} not found")
        self._check_agent_tenant(agent)
        if not self._repos.agents.delete(agent_id):
            raise NotFoundError(f"Agent {agent_id!r} not found")

    def heartbeat(self, agent_id: str, status: str = "healthy") -> dict[str, Any]:
        """Record an agent heartbeat, updating last_seen and health status."""
        agent = self._repos.agents.get_agent(agent_id)
        if agent is None:
            raise NotFoundError(f"Agent {agent_id!r} not found")
        self._check_agent_tenant(agent)
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        result = self._repos.agents.update(
            agent_id,
            {
                "last_heartbeat": now,
                "health_status": status,
            },
        )
        if result is None:
            raise NotFoundError(f"Agent {agent_id!r} not found")
        return result


class WorkflowService:
    """Service for Workflow definition lifecycle."""

    def __init__(self, repos: Repositories) -> None:
        self._repos = repos

    def create_workflow(
        self,
        name: str,
        steps: list[dict[str, Any]],
        project_id: str | None = None,
    ) -> dict[str, Any]:
        if not name or not name.strip():
            raise ValidationError("Workflow name must not be blank")
        if not steps:
            raise ValidationError("Workflow must have at least one step")
        if project_id is not None:
            project = self._repos.projects.get_project(project_id)
            if project is None:
                raise NotFoundError(f"Project {project_id!r} not found")
        return self._repos.workflows.create_workflow(name.strip(), steps, project_id)

    def _check_workflow_tenant(self, workflow: dict[str, Any]) -> None:
        from modelbridge.api.middleware.tenant_context import TenantContext

        tenant_id = TenantContext.get_tenant_id()
        project_id = workflow.get("project_id")
        if not project_id or not tenant_id:
            return
        project = self._repos.projects.get_project(project_id)
        if project is None:
            raise NotFoundError("Workflow not found in current tenant")
        project_tenant_id = project.get("tenant_id")
        if project_tenant_id is not None and project_tenant_id != tenant_id:
            raise NotFoundError("Workflow not found in current tenant")

    def get_workflow(self, workflow_id: str) -> dict[str, Any]:
        workflow = self._repos.workflows.get_workflow(workflow_id)
        if workflow is None:
            raise NotFoundError(f"Workflow {workflow_id!r} not found")
        self._check_workflow_tenant(workflow)
        return workflow

    def list_workflows(self, project_id: str | None = None) -> list[dict[str, Any]]:
        if project_id is not None:
            project = self._repos.projects.get_project(project_id)
            if project is None:
                raise NotFoundError(f"Project {project_id!r} not found")
        return self._repos.workflows.list_workflows(project_id)

    def update_workflow_status(self, workflow_id: str, status: str) -> dict[str, Any]:
        workflow = self._repos.workflows.get_workflow(workflow_id)
        if workflow is None:
            raise NotFoundError(f"Workflow {workflow_id!r} not found")
        self._check_workflow_tenant(workflow)
        result = self._repos.workflows.update(workflow_id, {"status": status})
        if result is None:
            raise NotFoundError(f"Workflow {workflow_id!r} not found")
        return result

    def delete_workflow(self, workflow_id: str) -> None:
        workflow = self._repos.workflows.get_workflow(workflow_id)
        if workflow is None:
            raise NotFoundError(f"Workflow {workflow_id!r} not found")
        self._check_workflow_tenant(workflow)
        if not self._repos.workflows.delete(workflow_id):
            raise NotFoundError(f"Workflow {workflow_id!r} not found")


class ExecutionService:
    """Service for Workflow execution lifecycle with state machine.

    Allowed transitions:
      queued -> running
      queued -> cancelled
      running -> completed
      running -> failed
      running -> paused
      paused -> running
      paused -> cancelled
      completed -> (terminal)
      failed -> (terminal)
      cancelled -> (terminal)
    """

    _ALLOWED_TRANSITIONS: ClassVar[dict[str, set[str]]] = {
        "queued": {"running", "cancelled"},
        "running": {"completed", "failed", "paused", "cancelled"},
        "paused": {"running", "cancelled"},
        "completed": set(),
        "failed": set(),
        "cancelled": set(),
    }

    def __init__(self, repos: Repositories) -> None:
        self._repos = repos

    def create_execution(
        self,
        workflow_id: str,
        input_data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        workflow = self._repos.workflows.get_workflow(workflow_id)
        if workflow is None:
            raise NotFoundError(f"Workflow {workflow_id!r} not found")
        return self._repos.executions.create_execution(
            workflow_id, status="queued", input_data=input_data
        )

    def get_execution(self, execution_id: str) -> dict[str, Any]:
        execution = self._repos.executions.get_execution(execution_id)
        if execution is None:
            raise NotFoundError(f"Execution {execution_id!r} not found")
        return execution

    def list_executions(self, workflow_id: str | None = None) -> list[dict[str, Any]]:
        if workflow_id is not None:
            workflow = self._repos.workflows.get_workflow(workflow_id)
            if workflow is None:
                raise NotFoundError(f"Workflow {workflow_id!r} not found")
        return self._repos.executions.list_executions(workflow_id)

    def transition_execution(
        self,
        execution_id: str,
        new_status: str,
        output: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> dict[str, Any]:
        execution = self._repos.executions.get_execution(execution_id)
        if execution is None:
            raise NotFoundError(f"Execution {execution_id!r} not found")

        current = execution.get("status", "queued")
        allowed = self._ALLOWED_TRANSITIONS.get(current, set())
        if new_status not in allowed:
            raise InvalidTransitionError(
                f"Execution {execution_id!r}: cannot transition {current!r} -> {new_status!r}; "
                f"allowed: {sorted(allowed)}"
            )

        fields: dict[str, Any] = {"status": new_status}
        if output is not None:
            fields["output"] = output
        if error is not None:
            fields["error"] = error

        result = self._repos.executions.update(execution_id, fields)
        if result is None:
            raise NotFoundError(f"Execution {execution_id!r} not found")
        return result

    def complete_execution(self, execution_id: str, output: dict[str, Any]) -> dict[str, Any]:
        return self.transition_execution(execution_id, "completed", output=output)

    def fail_execution(self, execution_id: str, error: str) -> dict[str, Any]:
        return self.transition_execution(execution_id, "failed", error=error)

    def pause_execution(self, execution_id: str) -> dict[str, Any]:
        return self.transition_execution(execution_id, "paused")

    def resume_execution(self, execution_id: str) -> dict[str, Any]:
        return self.transition_execution(execution_id, "running")

    def cancel_execution(self, execution_id: str) -> dict[str, Any]:
        return self.transition_execution(execution_id, "cancelled")


class AuditService:
    """Service for append-only audit logging."""

    def __init__(self, repos: Repositories) -> None:
        self._repos = repos

    def log(
        self,
        action: str,
        actor: str | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not action or not action.strip():
            raise ValidationError("Audit action must not be blank")
        return self._repos.audits.log(action.strip(), actor, target_type, target_id, metadata)

    def list_audits(
        self,
        action: str | None = None,
        target_type: str | None = None,
    ) -> list[dict[str, Any]]:
        return self._repos.audits.list_audits(action, target_type)


class TenantService:
    """Service for Tenant lifecycle and multi-tenant operations."""

    def __init__(self, repos: Repositories) -> None:
        self._repos = repos

    def create_tenant(
        self,
        slug: str,
        name: str,
        plan: str = "free",
        identity_provider: IdentityProvider | None = None,
    ) -> dict[str, Any]:
        """Create a new tenant with default projects."""
        if not slug or not slug.strip():
            raise ValidationError("Tenant slug must not be blank")
        if not name or not name.strip():
            raise ValidationError("Tenant name must not be blank")
        if plan not in TENANT_PLANS:
            raise ValidationError(f"Invalid plan: {plan}. Must be one of {TENANT_PLANS}")

        # Check slug uniqueness
        existing = self._repos.tenants.get_tenant_by_slug(slug.strip())
        if existing:
            raise ValidationError(f"Tenant slug {slug!r} already exists")

        tenant = self._repos.tenants.create_tenant(
            slug=slug.strip(),
            name=name.strip(),
            plan=plan,
            identity_provider=identity_provider,
            auto_generate_projects=False,  # We handle projects here
        )

        # Auto-generate 2 default projects
        self._repos.projects.create_project(
            "Default Project",
            "Default project created automatically for this tenant",
            tenant["id"],
        )
        self._repos.projects.create_project(
            "Sandbox",
            "Sandbox environment for testing",
            tenant["id"],
        )

        return tenant

    def get_tenant(self, tenant_id: str) -> dict[str, Any]:
        """Get tenant by ID."""
        tenant = self._repos.tenants.get_tenant(tenant_id)
        if tenant is None:
            raise NotFoundError(f"Tenant {tenant_id!r} not found")
        return tenant

    def get_tenant_by_slug(self, slug: str) -> dict[str, Any]:
        """Get tenant by slug."""
        tenant = self._repos.tenants.get_tenant_by_slug(slug)
        if tenant is None:
            raise NotFoundError(f"Tenant with slug {slug!r} not found")
        return tenant

    def list_tenants(self, active_only: bool = True) -> list[dict[str, Any]]:
        """List all tenants."""
        return self._repos.tenants.list_tenants(active_only=active_only)

    def update_tenant(self, tenant_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        """Update tenant fields (validated)."""
        self.get_tenant(tenant_id)  # Validates existence

        # Prevent changing ID/slug
        fields.pop("id", None)
        fields.pop("slug", None)

        # Validate plan if changing
        if "plan" in fields and fields["plan"] not in TENANT_PLANS:
            raise ValidationError(f"Invalid plan: {fields['plan']}")

        # Validate identity_provider if changing
        if "identity_provider" in fields and fields["identity_provider"] is not None:
            idp_data = fields["identity_provider"]
            if not isinstance(idp_data, dict):
                raise ValidationError("identity_provider must be a dict")
            # Validate required fields
            for req in ("provider", "issuer", "client_id"):
                if req not in idp_data:
                    raise ValidationError(f"identity_provider missing required field: {req}")
            if idp_data["provider"] not in ("google", "microsoft"):
                raise ValidationError("identity_provider.provider must be 'google' or 'microsoft'")

        result = self._repos.tenants.update_tenant(tenant_id, fields)
        if result is None:
            raise NotFoundError(f"Tenant {tenant_id!r} not found")
        return result

    def update_plan(self, tenant_id: str, plan: str) -> dict[str, Any]:
        """Update tenant plan."""
        if plan not in TENANT_PLANS:
            raise ValidationError(f"Invalid plan: {plan}")
        result = self._repos.tenants.update_plan(tenant_id, plan)
        if result is None:
            raise NotFoundError(f"Tenant {tenant_id!r} not found")
        return result

    def update_identity_provider(
        self, tenant_id: str, idp: IdentityProvider | None
    ) -> dict[str, Any]:
        """Update tenant's OIDC identity provider."""
        self.get_tenant(tenant_id)  # Validates existence
        result = self._repos.tenants.update_identity_provider(tenant_id, idp)
        if result is None:
            raise NotFoundError(f"Tenant {tenant_id!r} not found")
        return result

    def suspend_tenant(self, tenant_id: str) -> dict[str, Any]:
        """Suspend a tenant."""
        result = self._repos.tenants.suspend_tenant(tenant_id)
        if result is None:
            raise NotFoundError(f"Tenant {tenant_id!r} not found")
        return result

    def delete_tenant(self, tenant_id: str) -> dict[str, Any]:
        """Soft-delete a tenant."""
        result = self._repos.tenants.delete_tenant(tenant_id)
        if result is None:
            raise NotFoundError(f"Tenant {tenant_id!r} not found")
        return result

    def get_quotas(self, tenant_id: str) -> TenantQuotas:
        """Get quotas for a tenant."""
        tenant = self.get_tenant(tenant_id)
        return TenantQuotas.from_plan(tenant.get("plan", "free"))

    def check_quota(self, tenant_id: str, resource: str, current: int, requested: int = 1) -> bool:
        """Check if requested amount fits within tenant quota."""
        quotas = self.get_quotas(tenant_id)
        return quotas.check_quota(resource, current, requested)


class Services:
    """Container for all services sharing a single Repositories instance."""

    def __init__(self, repos: Repositories) -> None:
        self._repos = repos
        self.tenants = TenantService(repos)
        self.projects = ProjectService(repos)
        self.agents = AgentService(repos)
        self.workflows = WorkflowService(repos)
        self.executions = ExecutionService(repos)
        self.audits = AuditService(repos)
        self.workspaces = WorkspaceService()

    @property
    def repos(self) -> Repositories:
        return self._repos

    def verify_integrity(self) -> dict[str, Any]:
        return self._repos.verify_integrity()

    def doctor_check(self) -> dict[str, Any]:
        return self._repos.doctor_check()


__all__ = [
    "AgentService",
    "AuditService",
    "ExecutionService",
    "NotFoundError",
    "ProjectService",
    "ServiceError",
    "Services",
    "TenantService",
    "ValidationError",
    "WorkflowService",
]

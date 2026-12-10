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

from typing import Any, ClassVar

from modelbridge.core.errors import ModelBridgeError
from modelbridge.persistence.repositories import Repositories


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

    def create_project(
        self, name: str, description: str = "", workspace_id: str | None = None
    ) -> dict[str, Any]:
        if not name or not name.strip():
            raise ValidationError("Project name must not be blank")
        return self._repos.projects.create_project(name.strip(), description, workspace_id)

    def get_project(self, project_id: str) -> dict[str, Any]:
        project = self._repos.projects.get_project(project_id)
        if project is None:
            raise NotFoundError(f"Project {project_id!r} not found")
        return project

    def list_projects(self, workspace_id: str | None = None) -> list[dict[str, Any]]:
        return self._repos.projects.list_projects(workspace_id)

    def delete_project(self, project_id: str) -> None:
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
        return agent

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
        result = self._repos.agents.update(agent_id, fields)
        if result is None:
            raise NotFoundError(f"Agent {agent_id!r} not found")
        return result

    def delete_agent(self, agent_id: str) -> None:
        if not self._repos.agents.delete(agent_id):
            raise NotFoundError(f"Agent {agent_id!r} not found")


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

    def get_workflow(self, workflow_id: str) -> dict[str, Any]:
        workflow = self._repos.workflows.get_workflow(workflow_id)
        if workflow is None:
            raise NotFoundError(f"Workflow {workflow_id!r} not found")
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
        result = self._repos.workflows.update(workflow_id, {"status": status})
        if result is None:
            raise NotFoundError(f"Workflow {workflow_id!r} not found")
        return result

    def delete_workflow(self, workflow_id: str) -> None:
        if not self._repos.workflows.delete(workflow_id):
            raise NotFoundError(f"Workflow {workflow_id!r} not found")


class ExecutionService:
    """Service for Workflow execution lifecycle with state machine.

    Allowed transitions:
      queued -> running
      running -> completed
      running -> failed
      completed -> (terminal)
      failed -> (terminal)
    """

    _ALLOWED_TRANSITIONS: ClassVar[dict[str, set[str]]] = {
        "queued": {"running"},
        "running": {"completed", "failed"},
        "completed": set(),
        "failed": set(),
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


class Services:
    """Container for all services sharing a single Repositories instance."""

    def __init__(self, repos: Repositories) -> None:
        self._repos = repos
        self.projects = ProjectService(repos)
        self.agents = AgentService(repos)
        self.workflows = WorkflowService(repos)
        self.executions = ExecutionService(repos)
        self.audits = AuditService(repos)

    @property
    def repos(self) -> Repositories:
        return self._repos

    def verify_integrity(self) -> dict[str, Any]:
        return self._repos.verify_integrity()

    def doctor_check(self) -> dict[str, Any]:
        return self._repos.doctor_check()

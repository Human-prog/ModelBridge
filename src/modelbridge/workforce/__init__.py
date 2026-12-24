"""Workforce management module (M4.6).

Implements team, delegation, and task assignment entities for collaborative
model interaction and workflow management.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any


class TeamStatus(Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    ARCHIVED = "archived"
    DRAFT = "draft"


class TeamRole(Enum):
    OWNER = "owner"
    MEMBER = "member"
    ADMIN = "admin"
    VIEWER = "viewer"


class DelegationStatus(Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    COMPLETED = "completed"


class TaskPriority(Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class TaskStatus(Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"


class TaskType(Enum):
    MODEL_INVOCATION = "model_invocation"
    DELEGATION = "delegation"
    REVIEW = "review"
    AUDIT = "audit"
    UPDATE = "update"
    DELETE = "delete"


@dataclass(frozen=True, slots=True)
class Team:
    """A team of users with shared workspace access."""

    team_id: str
    name: str
    description: str | None = None
    status: TeamStatus = TeamStatus.ACTIVE
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    members: dict[str, str] = field(default_factory=dict)  # user_id -> role

    def add_member(self, user_id: str, role: TeamRole) -> None:
        """Add a member to the team."""
        self.members[user_id] = role.value

    def remove_member(self, user_id: str) -> None:
        """Remove a member from the team."""
        self.members.pop(user_id, None)

    def get_member_role(self, user_id: str) -> str | None:
        """Get the role of a member."""
        return self.members.get(user_id)


@dataclass(slots=True)
class Delegation:
    """A task delegation from one team/user to another."""

    delegation_id: str
    source_team_id: str
    target_team_id: str
    task_type: TaskType
    source_user_id: str
    target_user_id: str
    priority: TaskPriority = TaskPriority.MEDIUM
    description: str | None = None
    status: DelegationStatus = DelegationStatus.PENDING
    assigned_at: datetime | None = None
    completed_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def approve(self) -> None:
        """Approve the delegation."""
        self.status = DelegationStatus.APPROVED
        self.assigned_at = datetime.now(UTC)

    def reject(self) -> None:
        """Reject the delegation."""
        self.status = DelegationStatus.REJECTED
        self.completed_at = datetime.now(UTC)

    def complete(self) -> None:
        """Complete the delegation."""
        self.status = DelegationStatus.COMPLETED
        self.completed_at = datetime.now(UTC)

    def is_valid(self) -> bool:
        """Check if delegation is valid for current status."""
        if self.status == DelegationStatus.PENDING:
            return self.source_team_id != self.target_team_id
        if self.status == DelegationStatus.APPROVED:
            return self.assigned_at is not None
        if self.status == DelegationStatus.COMPLETED:
            return self.completed_at is not None
        return False


@dataclass(slots=True)
class TaskAssignment:
    """Assignment of a task to a user or team."""

    task_id: str
    team_id: str | None = None
    assignee_user_id: str | None = None
    assignee_team_id: str | None = None
    task_type: TaskType = TaskType.MODEL_INVOCATION
    model_id: str | None = None
    model_version: str | None = None
    description: str | None = None
    priority: TaskPriority = TaskPriority.MEDIUM
    status: TaskStatus = TaskStatus.PENDING
    completed_at: datetime | None = None
    assigned_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    due_at: datetime | None = None
    status_notes: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def assign_to_user(self, user_id: str) -> None:
        """Assign task to a user."""
        self.assignee_user_id = user_id
        self.assignee_team_id = None
        self.team_id = None

    def assign_to_team(self, team_id: str) -> None:
        """Assign task to a team."""
        self.assignee_user_id = None
        self.assignee_team_id = team_id
        self.team_id = team_id

    def assign_to_user_in_team(self, user_id: str, team_id: str) -> None:
        """Assign task to a user within a team."""
        self.assignee_user_id = user_id
        self.assignee_team_id = team_id
        self.team_id = team_id

    def complete(self) -> None:
        """Mark task as completed."""
        self.status = TaskStatus.COMPLETED
        self.completed_at = datetime.now(UTC)

    def fail(self, reason: str) -> None:
        """Mark task as failed."""
        self.status = TaskStatus.FAILED
        self.status_notes = f"Failed: {reason}"


@dataclass
class Workflow:
    """A workflow consisting of tasks and delegations."""

    workflow_id: str
    name: str
    description: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    status: TaskStatus = TaskStatus.PENDING
    tasks: dict[str, TaskAssignment] = field(default_factory=dict)
    delegations: dict[str, Delegation] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def add_task(self, task: TaskAssignment) -> None:
        """Add a task to the workflow."""
        self.tasks[task.task_id] = task

    def add_delegation(self, delegation: Delegation) -> None:
        """Add a delegation to the workflow."""
        self.delegations[delegation.delegation_id] = delegation

    def get_task(self, task_id: str) -> TaskAssignment | None:
        """Get a task by ID."""
        return self.tasks.get(task_id)

    def get_delegation(self, delegation_id: str) -> Delegation | None:
        """Get a delegation by ID."""
        return self.delegations.get(delegation_id)


# -- Workforce Registry -----------------------------------------------------


class WorkforceRegistry:
    """Central registry for workforce entities."""

    def __init__(self) -> None:
        self._teams: dict[str, Team] = {}
        self._delegations: dict[str, Delegation] = {}
        self._tasks: dict[str, TaskAssignment] = {}
        self._workflows: dict[str, Workflow] = {}
        self._next_id: int = 1

    def create_team(self, name: str, description: str | None = None) -> str:
        """Create a new team."""
        team_id = f"team-{self._next_id}"
        self._next_id += 1
        team = Team(
            team_id=team_id,
            name=name,
            description=description,
            status=TeamStatus.ACTIVE,
        )
        self._teams[team_id] = team
        return team_id

    def get_team(self, team_id: str) -> Team | None:
        """Get a team by ID."""
        return self._teams.get(team_id)

    def list_teams(self) -> list[Team]:
        """List all teams."""
        return list(self._teams.values())

    def create_delegation(
        self,
        source_team_id: str,
        target_team_id: str,
        task_type: TaskType,
        source_user_id: str,
        target_user_id: str,
        priority: TaskPriority = TaskPriority.MEDIUM,
        description: str | None = None,
    ) -> str:
        """Create a delegation."""
        delegation_id = f"deleg-{self._next_id}"
        self._next_id += 1
        delegation = Delegation(
            delegation_id=delegation_id,
            source_team_id=source_team_id,
            target_team_id=target_team_id,
            task_type=task_type,
            source_user_id=source_user_id,
            target_user_id=target_user_id,
            priority=priority,
            description=description,
        )
        self._delegations[delegation_id] = delegation
        return delegation_id

    def get_delegation(self, delegation_id: str) -> Delegation | None:
        """Get a delegation by ID."""
        return self._delegations.get(delegation_id)

    def list_delegations(self) -> list[Delegation]:
        """List all delegations."""
        return list(self._delegations.values())

    def create_task(
        self,
        team_id: str | None = None,
        assignee_user_id: str | None = None,
        task_type: TaskType = TaskType.MODEL_INVOCATION,
        model_id: str | None = None,
        priority: TaskPriority = TaskPriority.MEDIUM,
        description: str | None = None,
    ) -> str:
        """Create a task."""
        task_id = f"task-{self._next_id}"
        self._next_id += 1
        task = TaskAssignment(
            task_id=task_id,
            team_id=team_id,
            assignee_user_id=assignee_user_id,
            task_type=task_type,
            model_id=model_id,
            priority=priority,
            description=description,
        )
        self._tasks[task_id] = task
        return task_id

    def get_task(self, task_id: str) -> TaskAssignment | None:
        """Get a task by ID."""
        return self._tasks.get(task_id)

    def list_tasks(self) -> list[TaskAssignment]:
        """List all tasks."""
        return list(self._tasks.values())

    def create_workflow(self, name: str, description: str | None = None) -> str:
        """Create a workflow."""
        workflow_id = f"wf-{self._next_id}"
        self._next_id += 1
        workflow = Workflow(
            workflow_id=workflow_id,
            name=name,
            description=description,
        )
        self._workflows[workflow_id] = workflow
        return workflow_id

    def get_workflow(self, workflow_id: str) -> Workflow | None:
        """Get a workflow by ID."""
        return self._workflows.get(workflow_id)

    def list_workflows(self) -> list[Workflow]:
        """List all workflows."""
        return list(self._workflows.values())


__all__ = [
    "Delegation",
    "DelegationStatus",
    "TaskAssignment",
    "TaskPriority",
    "TaskStatus",
    "TaskType",
    "Team",
    "TeamRole",
    "TeamStatus",
    "Workflow",
    "WorkforceRegistry",
]

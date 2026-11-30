"""Workflow orchestration contract, schema version 1.

A *workflow* is a coordinated sequence of tasks executed by agents and models,
with dependencies, checkpoints, approvals, and recovery.  Workflows are the
top-level orchestration unit in ModelBridge.

Design rules:

* Workflow and task identifiers are opaque strings.
* Dependencies are explicit; execution order is derived, never assumed.
* Every state transition is recorded and auditable.
* Approval checkpoints are required for sensitive or consequential actions.

Versioning policy: see ``contracts/README.md``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION: Literal[1] = 1


class _ContractModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class WorkflowStatus(StrEnum):
    DRAFT = "draft"
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RECOVERING = "recovering"


class TaskStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    BLOCKED = "blocked"


class ExecutionMode(StrEnum):
    SEQUENTIAL = "sequential"
    PARALLEL = "parallel"
    CONDITIONAL = "conditional"


class TaskDefinition(_ContractModel):
    """A single task within a workflow."""

    task_id: str = Field(default_factory=lambda: f"task-{uuid4().hex[:12]}")
    schema_version: Literal[1] = SCHEMA_VERSION
    name: str = Field(min_length=1, max_length=256)
    description: str = Field(default="", max_length=1024)
    agent_id: str = Field(default="", max_length=128, description="Assigned agent.")
    model_id: str = Field(default="", max_length=256, description="Assigned model (verbatim).")
    dependencies: list[str] = Field(default_factory=list, description="Task IDs this depends on.")
    context_requirements: list[str] = Field(
        default_factory=list, description="Required context formats."
    )
    approval_required: bool = Field(default=False)
    retry_policy: dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: int = Field(default=300, ge=1)
    metadata: dict[str, Any] = Field(default_factory=dict)


class WorkflowDefinition(_ContractModel):
    """A workflow definition."""

    workflow_id: str = Field(default_factory=lambda: f"wf-{uuid4().hex[:12]}")
    schema_version: Literal[1] = SCHEMA_VERSION
    name: str = Field(min_length=1, max_length=256)
    description: str = Field(default="", max_length=1024)
    tasks: list[TaskDefinition] = Field(default_factory=list)
    execution_mode: ExecutionMode = Field(default=ExecutionMode.SEQUENTIAL)
    status: WorkflowStatus = Field(default=WorkflowStatus.DRAFT)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    metadata: dict[str, Any] = Field(default_factory=dict)

    def get_task(self, task_id: str) -> TaskDefinition | None:
        return next((t for t in self.tasks if t.task_id == task_id), None)

    def ready_tasks(self, completed: set[str]) -> list[TaskDefinition]:
        """Return tasks whose dependencies are all completed."""
        return [
            t
            for t in self.tasks
            if t.task_id not in completed and all(dep in completed for dep in t.dependencies)
        ]


class Checkpoint(_ContractModel):
    """A checkpoint in workflow execution."""

    checkpoint_id: str = Field(default_factory=lambda: f"cp-{uuid4().hex[:12]}")
    schema_version: Literal[1] = SCHEMA_VERSION
    workflow_id: str = Field(min_length=1, max_length=128)
    task_id: str = Field(min_length=1, max_length=128)
    state: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class WorkflowExecutionRecord(BaseModel):
    """Record of a workflow execution.

    Mutable (not frozen) because it tracks execution progress.
    """

    model_config = ConfigDict(extra="forbid")

    execution_id: str = Field(default_factory=lambda: f"exec-{uuid4().hex[:12]}")
    schema_version: Literal[1] = SCHEMA_VERSION
    workflow_id: str = Field(min_length=1, max_length=128)
    status: WorkflowStatus = Field(default=WorkflowStatus.PENDING)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    completed_tasks: list[str] = Field(default_factory=list)
    failed_tasks: list[str] = Field(default_factory=list)
    error: str | None = None


__all__ = [
    "SCHEMA_VERSION",
    "Checkpoint",
    "ExecutionMode",
    "TaskDefinition",
    "TaskStatus",
    "WorkflowDefinition",
    "WorkflowExecutionRecord",
    "WorkflowStatus",
]

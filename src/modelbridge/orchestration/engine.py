"""Workflow execution engine."""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from typing import Any

from modelbridge.contracts.workflow_v1 import (
    Checkpoint,
    ExecutionMode,
    TaskDefinition,
    TaskStatus,
    WorkflowDefinition,
    WorkflowExecutionRecord,
    WorkflowStatus,
)

logger = logging.getLogger(__name__)


class WorkflowEngine:
    """Executes workflows with dependency resolution and failure handling."""

    def __init__(self) -> None:
        self._executions: dict[str, WorkflowExecutionRecord] = {}
        self._task_status: dict[str, dict[str, TaskStatus]] = {}
        self._checkpoints: list[Checkpoint] = []

    def execute(
        self,
        workflow: WorkflowDefinition,
        task_executor: Callable[[TaskDefinition], bool] | None = None,
    ) -> WorkflowExecutionRecord:
        """Execute a workflow. Returns an execution record."""
        exec_record = WorkflowExecutionRecord(
            workflow_id=workflow.workflow_id,
            status=WorkflowStatus.RUNNING,
            started_at=datetime.now(UTC),
        )
        self._executions[exec_record.execution_id] = exec_record
        self._task_status[exec_record.execution_id] = {
            t.task_id: TaskStatus.PENDING for t in workflow.tasks
        }

        executor = task_executor or (lambda t: True)

        try:
            completed: set[str] = set()
            failed: set[str] = set()

            if workflow.execution_mode == ExecutionMode.SEQUENTIAL:
                self._execute_sequential(workflow, executor, completed, failed, exec_record)
            elif workflow.execution_mode == ExecutionMode.PARALLEL:
                self._execute_parallel(workflow, executor, completed, failed, exec_record)
            elif workflow.execution_mode == ExecutionMode.CONDITIONAL:
                self._execute_sequential(workflow, executor, completed, failed, exec_record)

            if failed:
                exec_record.status = WorkflowStatus.FAILED
                exec_record.failed_tasks = sorted(failed)
            else:
                exec_record.status = WorkflowStatus.COMPLETED

            exec_record.completed_tasks = sorted(completed)
            exec_record.completed_at = datetime.now(UTC)
            return exec_record

        except Exception as exc:  # broad: execution must not crash the engine
            logger.exception("Workflow execution failed: %s", exc)
            exec_record.status = WorkflowStatus.FAILED
            exec_record.error = str(exc)
            exec_record.completed_at = datetime.now(UTC)
            return exec_record

    def _execute_sequential(
        self,
        workflow: WorkflowDefinition,
        executor: Callable[[TaskDefinition], bool],
        completed: set[str],
        failed: set[str],
        exec_record: WorkflowExecutionRecord,
    ) -> None:
        # Topological order
        remaining = list(workflow.tasks)
        progress = True
        while remaining and progress:
            progress = False
            ready = [
                t for t in remaining if all(d in completed or d in failed for d in t.dependencies)
            ]
            for task in ready:
                if task.task_id in completed or task.task_id in failed:
                    continue
                # Check if any dependency failed
                if any(d in failed for d in task.dependencies):
                    self._task_status[exec_record.execution_id][task.task_id] = TaskStatus.BLOCKED
                    failed.add(task.task_id)
                    remaining.remove(task)
                    progress = True
                    continue
                self._task_status[exec_record.execution_id][task.task_id] = TaskStatus.RUNNING
                try:
                    ok = executor(task)
                    if ok:
                        completed.add(task.task_id)
                        self._task_status[exec_record.execution_id][task.task_id] = (
                            TaskStatus.COMPLETED
                        )
                        self._checkpoint(
                            workflow.workflow_id, task.task_id, {"status": "completed"}
                        )
                    else:
                        failed.add(task.task_id)
                        self._task_status[exec_record.execution_id][task.task_id] = (
                            TaskStatus.FAILED
                        )
                except Exception as exc:  # broad: task failure must not crash the engine
                    logger.warning("Task %s failed: %s", task.task_id, exc)
                    failed.add(task.task_id)
                    self._task_status[exec_record.execution_id][task.task_id] = TaskStatus.FAILED
                remaining.remove(task)
                progress = True

    def _execute_parallel(
        self,
        workflow: WorkflowDefinition,
        executor: Callable[[TaskDefinition], bool],
        completed: set[str],
        failed: set[str],
        exec_record: WorkflowExecutionRecord,
    ) -> None:
        # Execute in waves: all ready tasks in parallel
        remaining = list(workflow.tasks)
        while remaining:
            ready = [
                t for t in remaining if all(d in completed or d in failed for d in t.dependencies)
            ]
            if not ready:
                # Deadlock or all blocked
                for t in remaining:
                    if any(d in failed for d in t.dependencies):
                        failed.add(t.task_id)
                        self._task_status[exec_record.execution_id][t.task_id] = TaskStatus.BLOCKED
                break
            with ThreadPoolExecutor(max_workers=len(ready)) as pool:
                futures = {pool.submit(executor, t): t for t in ready}
                for future in as_completed(futures):
                    task = futures[future]
                    try:
                        ok = future.result()
                        if ok:
                            completed.add(task.task_id)
                            self._task_status[exec_record.execution_id][task.task_id] = (
                                TaskStatus.COMPLETED
                            )
                        else:
                            failed.add(task.task_id)
                            self._task_status[exec_record.execution_id][task.task_id] = (
                                TaskStatus.FAILED
                            )
                    except Exception as exc:
                        logger.warning("Task %s failed: %s", task.task_id, exc)
                        failed.add(task.task_id)
                        self._task_status[exec_record.execution_id][task.task_id] = (
                            TaskStatus.FAILED
                        )
                    remaining.remove(task)

    def _checkpoint(self, workflow_id: str, task_id: str, state: dict[str, Any]) -> None:
        cp = Checkpoint(workflow_id=workflow_id, task_id=task_id, state=state)
        self._checkpoints.append(cp)

    def get_execution(self, execution_id: str) -> WorkflowExecutionRecord | None:
        return self._executions.get(execution_id)

    def get_task_status(self, execution_id: str) -> dict[str, TaskStatus]:
        return self._task_status.get(execution_id, {})

    def list_checkpoints(self, workflow_id: str) -> list[Checkpoint]:
        return [cp for cp in self._checkpoints if cp.workflow_id == workflow_id]

    def cancel(self, execution_id: str) -> bool:
        record = self._executions.get(execution_id)
        if record is None or record.status not in (WorkflowStatus.RUNNING, WorkflowStatus.PAUSED):
            return False
        record.status = WorkflowStatus.CANCELLED
        record.completed_at = datetime.now(UTC)
        return True

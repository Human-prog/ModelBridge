"""Regression tests: TaskAssignment must be mutable and its assign_* methods
must not raise (previously NameError on undefined `task_id` and FrozenInstanceError
on a frozen dataclass; complete() also lacked a completed_at field).
"""

from __future__ import annotations

from modelbridge.workforce import (
    TaskAssignment,
    TaskPriority,
    TaskStatus,
    TaskType,
)


def _task(**kw: object) -> TaskAssignment:
    base = dict(task_id="t1", task_type=TaskType.MODEL_INVOCATION, priority=TaskPriority.MEDIUM)
    base.update(kw)
    return TaskAssignment(**base)  # type: ignore[arg-type]


def test_assign_to_user() -> None:
    t = _task()
    t.assign_to_user("u1")
    assert t.assignee_user_id == "u1"
    assert t.team_id is None


def test_assign_to_team() -> None:
    t = _task()
    t.assign_to_team("team1")
    assert t.assignee_team_id == "team1"
    assert t.team_id == "team1"


def test_assign_to_user_in_team() -> None:
    t = _task()
    t.assign_to_user_in_team("u1", "team1")
    assert t.assignee_user_id == "u1"
    assert t.assignee_team_id == "team1"
    assert t.team_id == "team1"


def test_complete_sets_status_and_completed_at() -> None:
    t = _task()
    t.complete()
    assert t.status == TaskStatus.COMPLETED
    assert t.completed_at is not None

"""Smoke tests for Milestone 2/3 new features: pause/resume/cancel execution, agent heartbeat."""

from __future__ import annotations

import tempfile

import pytest

from modelbridge.persistence.services import InvalidTransitionError


def _imports():
    from modelbridge.persistence.repositories import Repositories
    from modelbridge.persistence.services import (
        InvalidTransitionError,
        NotFoundError,
        Services,
    )
    from modelbridge.persistence.storage import StorageEngine

    return Repositories, Services, NotFoundError, InvalidTransitionError, StorageEngine


@pytest.fixture
def services():
    Repositories, Services, NotFoundError, InvalidTransitionError, StorageEngine = _imports()
    state_dir = tempfile.mkdtemp()
    engine = StorageEngine(state_dir)
    repos = Repositories(engine)
    return Services(repos), NotFoundError, InvalidTransitionError


def test_agent_heartbeat(services):
    svc, NotFoundError, _InvalidTransitionError = services
    agent = svc.agents.create_agent("test-agent", "worker")
    agent_id = agent["id"]

    hb = svc.agents.heartbeat(agent_id, "healthy")
    assert hb["health_status"] == "healthy"
    assert hb["last_heartbeat"] is not None

    hb2 = svc.agents.heartbeat(agent_id, "degraded")
    assert hb2["health_status"] == "degraded"

    with pytest.raises(NotFoundError):
        svc.agents.heartbeat("nonexistent", "healthy")


def test_execution_pause_resume_cancel(services):
    svc, NotFoundError, _InvalidTransitionError = services
    svc.agents.create_agent("exec-agent", "worker")
    workflow = svc.workflows.create_workflow("test-wf", steps=[{"id": "s1", "type": "noop"}])
    wf_id = workflow["id"]

    execution = svc.executions.create_execution(wf_id)
    exec_id = execution["id"]
    assert execution["status"] == "queued"

    # transition to running
    execution = svc.executions.transition_execution(exec_id, "running")
    assert execution["status"] == "running"

    # pause
    execution = svc.executions.pause_execution(exec_id)
    assert execution["status"] == "paused"

    # resume
    execution = svc.executions.resume_execution(exec_id)
    assert execution["status"] == "running"

    # cancel from running
    execution = svc.executions.cancel_execution(exec_id)
    assert execution["status"] == "cancelled"

    # cancel from terminal state fails
    with pytest.raises(InvalidTransitionError):
        svc.executions.cancel_execution(exec_id)

    # missing execution
    with pytest.raises(NotFoundError):
        svc.executions.cancel_execution("nonexistent")

    # pause on terminal state fails
    with pytest.raises(InvalidTransitionError):
        svc.executions.pause_execution(exec_id)


def test_execution_state_survives_restart(services):
    """State stored in SQLite survives a new Services/Store instance (restart simulation)."""
    svc, _NotFoundError, _InvalidTransitionError = services
    svc.agents.create_agent("restart-agent", "worker")
    workflow = svc.workflows.create_workflow("restart-wf", steps=[{"id": "s1", "type": "noop"}])
    wf_id = workflow["id"]
    execution = svc.executions.create_execution(wf_id)
    exec_id = execution["id"]
    svc.executions.transition_execution(exec_id, "running")
    svc.executions.pause_execution(exec_id)

    # Simulate restart: new engine on same state dir
    state_dir = svc.repos.engine.state_dir
    Repositories, Services, _NotFoundError, _InvalidTransitionError, StorageEngine = _imports()
    engine2 = StorageEngine(state_dir)
    repos2 = Repositories(engine2)
    services2 = Services(repos2)
    exec2 = services2.executions.get_execution(exec_id)
    assert exec2["status"] == "paused"
    assert exec2["workflow_id"] == wf_id

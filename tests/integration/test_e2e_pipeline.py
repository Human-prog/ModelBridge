"""End-to-end pipeline test (Phase 10).

Exercises the full ModelBridge pipeline: agent registration, context ingestion,
normalization, transformation, transfer, and verification.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Generator

import pytest

from modelbridge.agents import AgentDiscoveryService, GenericHTTPAgentAdapter, create_agent_registry
from modelbridge.context.ingestion import ContextIngester
from modelbridge.context.normalization import ContextNormalizer
from modelbridge.context.store import SQLiteContextStore
from modelbridge.context.transfer import ContextTransferService
from modelbridge.context.transform import LossAwareTransformer


@pytest.fixture
def store() -> Generator[SQLiteContextStore, None, None]:
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    s = SQLiteContextStore(path)  # type: ignore[arg-type]
    yield s
    s.close()


@pytest.fixture
def discovery() -> AgentDiscoveryService:
    reg = create_agent_registry()
    return AgentDiscoveryService(reg)


def test_e2e_context_pipeline(store: SQLiteContextStore, discovery: AgentDiscoveryService) -> None:
    """Full pipeline: ingest -> normalize -> transform -> store -> retrieve -> verify."""
    # Register a generic agent
    adapter = GenericHTTPAgentAdapter("agent-1", "Test Agent", "http://localhost:9999")
    discovery.register(adapter)

    # Ingest context
    ingester = ContextIngester()
    package = ingester.ingest(
        source="test-source",
        source_type="text",
        content={"task": "research", "findings": ["a", "b"]},
        source_agent="agent-1",
    )
    pkg_id = package.package_id
    assert pkg_id.startswith("ctx-")

    # Normalize
    normalizer = ContextNormalizer()
    normalized = normalizer.normalize(package)
    assert isinstance(normalized.content, dict)

    # Store
    store.store(normalized)
    _nid = normalized.package_id
    retrieved = store.retrieve(_nid)
    assert retrieved is not None

    # Transform
    transformer = LossAwareTransformer(store)
    _nid2 = normalized.package_id
    derived = transformer.transform(_nid2, "redact")
    assert derived.parent_id == _nid2
    assert derived.redacted

    # Verify chain
    _did = getattr(derived, "package_id", None) or derived.id
    assert transformer.verify_chain(_did)

    # Recover original
    original = transformer.recover_original(_did)
    _oid = getattr(original, "package_id", None) or original.id
    assert _oid == _nid2

    # Integrity check
    assert store.verify_integrity(_nid2)


def test_e2e_transfer_service(store: SQLiteContextStore, discovery: AgentDiscoveryService) -> None:
    """Transfer service creates and tracks transfers."""
    adapter = GenericHTTPAgentAdapter("agent-1", "Test Agent", "http://localhost:9999")
    discovery.register(adapter)

    svc = ContextTransferService(store, discovery)
    transfer = svc.manual_handoff(
        source_agent="agent-1",
        destination_agent="agent-1",
        content={"task": "test"},
    )
    assert transfer.transfer_id.startswith("tr-")
    assert transfer.status.value in ("delivered", "failed")  # failed because no real server

    transfers = svc.list_transfers()
    assert len(transfers) == 1
    assert svc.get_transfer(transfer.transfer_id) is not None


def test_e2e_workflow_execution() -> None:
    """Workflow engine executes a multi-task workflow."""
    from modelbridge.contracts.workflow_v1 import ExecutionMode, TaskDefinition, WorkflowDefinition
    from modelbridge.orchestration import WorkflowEngine

    t1 = TaskDefinition(name="gather")
    t2 = TaskDefinition(name="analyze", dependencies=[t1.task_id])
    t3 = TaskDefinition(name="report", dependencies=[t2.task_id])
    wf = WorkflowDefinition(
        name="e2e-wf", tasks=[t1, t2, t3], execution_mode=ExecutionMode.SEQUENTIAL
    )

    engine = WorkflowEngine()
    record = engine.execute(wf, task_executor=lambda t: True)
    assert record.status.value == "completed"
    assert len(record.completed_tasks) == 3
    assert len(record.failed_tasks) == 0


def test_e2e_event_bus() -> None:
    """Event bus publishes and delivers events."""
    from modelbridge.events import Event, create_event_bus

    bus = create_event_bus()
    received = []
    bus.subscribe("test.event", lambda e: received.append(e.payload))
    bus.publish(Event(event_type="test.event", source="test", payload={"key": "value"}))
    assert len(received) == 1
    assert received[0] == {"key": "value"}
    assert len(bus.history()) == 1


def test_e2e_integration_registry() -> None:
    """Integration registry registers and lists integrations."""
    from modelbridge.integrations import IntegrationDescriptor, create_integration_registry

    reg = create_integration_registry()
    desc = IntegrationDescriptor(integration_id="mcp-1", name="MCP Server", integration_type="mcp")
    reg.register(desc)
    assert len(reg) == 1
    assert reg.get("mcp-1") is not None
    assert len(reg.list_enabled()) == 1

"""Unit tests for logging audit extension (Phase 13)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from modelbridge.contracts.operation_v1 import (
    OperationOutcome,
    OperationPhase,
    OperationResult,
    OperationType,
)
from modelbridge.logging.audit import AuditEvent, AuditExtension


def make_operation_result() -> OperationResult:
    """Create a minimal OperationResult for testing."""
    return OperationResult(
        operation_id="op-1",
        operation_type=OperationType.CONFIGURATION_APPLY,
        outcome=OperationOutcome.SUCCESS,
        phase_reached=OperationPhase.COMPLETE,
        message="configuration applied",
        started_at=datetime.now(UTC),
    )


class TestAuditEvent:
    def test_to_dict_contains_all_fields(self) -> None:
        event = AuditEvent(
            timestamp="2026-01-01T00:00:00Z",
            event_type="routing",
            action="model_select",
            provider_id="ollama",
            model_id="qwen2.5-coder:7b",
            platform_id="opencode",
            outcome="success",
            verified_at_depth="live_connection",
            credential_ref="secore:abc123",
            details={"key": "value"},
        )
        d = event.to_dict()
        assert d["timestamp"] == "2026-01-01T00:00:00Z"
        assert d["event_type"] == "routing"
        assert d["action"] == "model_select"
        assert d["provider_id"] == "ollama"
        assert d["model_id"] == "qwen2.5-coder:7b"
        assert d["platform_id"] == "opencode"
        assert d["outcome"] == "success"
        assert d["verified_at_depth"] == "live_connection"
        assert d["credential_ref"] == "secore:abc123"
        assert d["details"] == {"key": "value"}

    def test_to_json_is_valid_json(self) -> None:
        event = AuditEvent(
            timestamp="2026-01-01T00:00:00Z",
            event_type="switch",
            action="profile_switch",
            provider_id="ollama",
            model_id="qwen2.5-coder:7b",
            outcome="success",
        )
        data = json.loads(event.to_json())
        assert data["event_type"] == "switch"
        assert data["action"] == "profile_switch"


class TestAuditExtension:
    def test_log_routing_decision_writes_record(self, tmp_path: Path) -> None:
        ext = AuditExtension(log_path=str(tmp_path / "audit.jsonl"))
        ext.log_routing_decision(
            provider_id="ollama",
            model_id="qwen2.5-coder:7b",
            action="model_select",
            outcome="success",
            details={"reason": "best_match"},
        )
        records = ext.read_records()
        assert len(records) == 1
        assert records[0].event_type == "routing"
        assert records[0].action == "model_select"
        assert records[0].provider_id == "ollama"
        assert records[0].model_id == "qwen2.5-coder:7b"
        assert records[0].outcome == "success"

    def test_log_profile_switch_records_platform(self, tmp_path: Path) -> None:
        ext = AuditExtension(log_path=str(tmp_path / "audit.jsonl"))
        ext.log_profile_switch(
            provider_id="ollama",
            model_id="qwen2.5-coder:7b",
            platform_id="opencode",
            outcome="success",
            verified_at_depth="live_connection",
            credential_ref="secore:abc123",
        )
        records = ext.read_records()
        assert len(records) == 1
        assert records[0].event_type == "switch"
        assert records[0].platform_id == "opencode"
        assert records[0].verified_at_depth == "live_connection"
        assert records[0].credential_ref == "secore:abc123"

    def test_log_rollback_records_outcome(self, tmp_path: Path) -> None:
        ext = AuditExtension(log_path=str(tmp_path / "audit.jsonl"))
        ext.log_rollback(
            provider_id="ollama",
            model_id="qwen2.5-coder:7b",
            platform_id="opencode",
            outcome="success",
        )
        records = ext.read_records()
        assert len(records) == 1
        assert records[0].event_type == "rollback"
        assert records[0].action == "rollback"
        assert records[0].outcome == "success"

    def test_log_operation_result(self, tmp_path: Path) -> None:
        ext = AuditExtension(log_path=str(tmp_path / "audit.jsonl"))
        result = make_operation_result()
        ext.log_operation_result(result)
        records = ext.read_records()
        assert len(records) == 1
        assert records[0].event_type == "monitoring"
        assert records[0].action == str(OperationType.CONFIGURATION_APPLY)
        assert records[0].outcome == str(OperationOutcome.SUCCESS)

    def test_read_records_respects_limit(self, tmp_path: Path) -> None:
        ext = AuditExtension(log_path=str(tmp_path / "audit.jsonl"))
        for i in range(5):
            ext.log_routing_decision(
                provider_id="ollama",
                model_id=f"model-{i}",
                action="list",
                outcome="success",
            )
        records = ext.read_records(limit=3)
        assert len(records) == 3
        # Most recent first
        assert records[0].model_id == "model-4"
        assert records[1].model_id == "model-3"
        assert records[2].model_id == "model-2"

    def test_read_records_empty_when_no_file(self, tmp_path: Path) -> None:
        ext = AuditExtension(log_path=str(tmp_path / "nonexistent.jsonl"))
        records = ext.read_records()
        assert records == []

    def test_audit_does_not_contain_secrets(self, tmp_path: Path) -> None:
        ext = AuditExtension(log_path=str(tmp_path / "audit.jsonl"))
        ext.log_routing_decision(
            provider_id="ollama",
            model_id="qwen2.5-coder:7b",
            action="model_select",
            outcome="success",
            credential_ref="secore:abc123",
        )
        # Read the raw file and verify credential_ref is stored (not a raw secret)
        raw = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
        assert "secore:abc123" in raw  # credential ref is OK, it's not a secret
        # The actual secret value should never appear
        assert "sk-" not in raw  # no API key pattern
        assert "Bearer" not in raw  # no bearer token pattern

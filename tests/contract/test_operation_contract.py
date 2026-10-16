"""Contract tests for ``modelbridge.contracts.operation_v1``."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from modelbridge.contracts.operation_v1 import (
    BackupReference,
    ConfigurationPlan,
    OperationOutcome,
    OperationPhase,
    OperationResult,
    OperationType,
)

_NOW = datetime(2026, 1, 1, tzinfo=UTC)
_SHA256 = "a" * 64


def make_backup(**overrides: object) -> BackupReference:
    defaults: dict[str, object] = {
        "backup_id": "b1",
        "source_path": "C:/config/opencode.json",
        "backup_path": "C:/data/backups/opencode.json.20260101",
        "sha256": _SHA256,
        "size_bytes": 1024,
        "created_at": _NOW,
    }
    return BackupReference.model_validate({**defaults, **overrides})


def make_result(**overrides: object) -> OperationResult:
    defaults: dict[str, object] = {
        "operation_type": OperationType.CONFIGURATION_APPLY,
        "outcome": OperationOutcome.SUCCESS,
        "phase_reached": OperationPhase.COMPLETE,
        "message": "applied provider/model change",
        "started_at": _NOW,
    }
    return OperationResult.model_validate({**defaults, **overrides})


class TestBackupReference:
    def test_accepts_valid_hex_digest(self) -> None:
        backup = make_backup()
        assert backup.sha256 == _SHA256

    @pytest.mark.parametrize("digest", ["ZZ" * 32, "abc", "a" * 63, "a" * 65])
    def test_rejects_invalid_digest_shapes(self, digest: str) -> None:
        with pytest.raises(ValidationError):
            make_backup(sha256=digest)

    def test_round_trip(self) -> None:
        backup = make_backup()
        restored = BackupReference.model_validate_json(backup.model_dump_json())
        assert restored == backup


class TestOperationResult:
    def test_minimal_result(self) -> None:
        result = make_result()
        assert result.outcome is OperationOutcome.SUCCESS
        assert result.rollback_attempted is False
        assert result.user_action_required is False

    def test_rollback_succeeded_requires_attempted(self) -> None:
        with pytest.raises(ValidationError, match="rollback_succeeded"):
            make_result(rollback_succeeded=False)

    def test_rollback_flags_are_coherent(self) -> None:
        result = make_result(
            outcome=OperationOutcome.FAILURE,
            phase_reached=OperationPhase.VERIFY,
            message="verification failed; rolled back",
            rollback_attempted=True,
            rollback_succeeded=True,
        )
        assert result.rollback_succeeded is True

    def test_rejects_finished_before_started(self) -> None:
        with pytest.raises(ValidationError, match="finished_at"):
            make_result(finished_at=_NOW - timedelta(seconds=1))

    def test_rejects_empty_message(self) -> None:
        with pytest.raises(ValidationError):
            make_result(message="")

    def test_rejects_oversized_diagnostics(self) -> None:
        with pytest.raises(ValidationError, match="diagnostics"):
            make_result(diagnostics=tuple(f"line {index}" for index in range(101)))

    @pytest.mark.parametrize(
        ("outcome", "phase"),
        [
            (OperationOutcome.DRY_RUN, OperationPhase.PREVIEW),
            (OperationOutcome.CANCELLED, OperationPhase.APPROVAL),
            (OperationOutcome.REFUSED, OperationPhase.APPROVAL),
            (OperationOutcome.FAILURE, OperationPhase.APPLY),
        ],
    )
    def test_terminal_states_serialize(
        self, outcome: OperationOutcome, phase: OperationPhase
    ) -> None:
        result = make_result(outcome=outcome.value, phase_reached=phase.value)
        restored = OperationResult.model_validate_json(result.model_dump_json())
        assert restored.outcome is outcome
        assert restored.phase_reached is phase


class TestConfigurationPlan:
    def test_plan_carries_blast_radius(self) -> None:
        plan = ConfigurationPlan(
            platform_id="test-platform",
            profile_id="p1",
            provider_id="test-provider",
            model_id="m1",
            modifies_files=True,
            affected_paths=("C:/config/opencode.json",),
            preview_lines=("+ provider.openai.baseURL = http://127.0.0.1:11434/v1",),
            created_at=_NOW,
        )
        assert plan.modifies_files is True
        assert plan.is_destructive is False
        assert len(plan.affected_paths) == 1

    def test_modifies_files_is_required(self) -> None:
        with pytest.raises(ValidationError):
            ConfigurationPlan.model_validate(
                {
                    "platform_id": "p",
                    "profile_id": "p1",
                    "provider_id": "pr",
                    "model_id": "m",
                    "created_at": _NOW.isoformat(),
                }
            )

    def test_round_trip(self) -> None:
        plan = ConfigurationPlan(
            platform_id="test-platform",
            profile_id="p1",
            provider_id="test-provider",
            model_id="m1",
            modifies_files=False,
            created_at=_NOW,
        )
        restored = ConfigurationPlan.model_validate_json(plan.model_dump_json())
        assert restored == plan

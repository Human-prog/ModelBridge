"""Unit tests for the backup-restore transaction (``engine.restore``).

The restore path is exercised against the fake platform double and real files
in ``tmp_path``: integrity checks, approval, safety backup of the replaced
state, validation of the restored bytes, rollback of a failed restore and the
audit record for every terminal outcome.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from modelbridge.config.paths import AppPaths
from modelbridge.contracts.operation_v1 import (
    BackupReference,
    OperationOutcome,
    OperationPhase,
    OperationResult,
    OperationType,
    VerificationDepth,
)
from modelbridge.core.errors import ModelBridgeError
from modelbridge.core.transactions import (
    ConfigurationTransactionEngine,
    RestoreApprovalCallback,
    RestoreOutcome,
    RestorePreview,
)
from modelbridge.security.audit import AuditLog
from modelbridge.utils.files import atomic_write_bytes, sha256_hex
from tests.fixtures.fake_adapters import (
    PLATFORM_ID,
    FakePlatform,
)

_CURRENT = b'{"current": true}\n'
_BACKUP = b'{"original": true}\n'
_BACKUP_ID = "20260101T000000000000Z-abc12345"


def approve_yes(preview: RestorePreview) -> bool:
    del preview
    return True


def approve_no(preview: RestorePreview) -> bool:
    del preview
    return False


@dataclass
class RestoreRig:
    paths: AppPaths
    engine: ConfigurationTransactionEngine
    audit: AuditLog
    config_path: Path
    platform: FakePlatform
    backup: BackupReference
    backup_file: Path


def make_restore_rig(
    tmp_path: Path,
    *,
    current: bytes | None = _CURRENT,
    backup: bytes = _BACKUP,
    platform_kwargs: dict[str, Any] | None = None,
) -> RestoreRig:
    paths = AppPaths(
        config_dir=tmp_path / "cfg",
        data_dir=tmp_path / "data",
        cache_dir=tmp_path / "cache",
    )
    audit_log = AuditLog(paths.audit_log_path)
    config_path = tmp_path / "fake.config.json"
    if current is not None:
        config_path.write_bytes(current)
    backup_file = paths.backup_dir / _BACKUP_ID / "00-fake.config.json"
    atomic_write_bytes(backup_file, backup)
    reference = BackupReference(
        backup_id=_BACKUP_ID,
        source_path=str(config_path),
        backup_path=str(backup_file),
        sha256=sha256_hex(backup),
        size_bytes=len(backup),
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    platform = FakePlatform(config_path, **(platform_kwargs or {}))
    engine = ConfigurationTransactionEngine(paths=paths, audit=audit_log)
    return RestoreRig(
        paths=paths,
        engine=engine,
        audit=audit_log,
        config_path=config_path,
        platform=platform,
        backup=reference,
        backup_file=backup_file,
    )


def run_restore(
    rig: RestoreRig,
    *,
    approve: RestoreApprovalCallback | None = approve_yes,
    dry_run: bool = False,
    provider_id: str | None = None,
    model_id: str | None = None,
) -> RestoreOutcome:
    return rig.engine.restore(
        platform=rig.platform,
        backup=rig.backup,
        approve=approve,
        dry_run=dry_run,
        provider_id=provider_id,
        model_id=model_id,
    )


def backup_directories(paths: AppPaths) -> set[str]:
    if not paths.backup_dir.exists():
        return set()
    return {entry.name for entry in paths.backup_dir.iterdir() if entry.is_dir()}


class TestRestoreSuccess:
    def test_restores_the_recorded_bytes_and_verifies(self, tmp_path: Path) -> None:
        rig = make_restore_rig(tmp_path)
        outcome = run_restore(rig, provider_id="ollama", model_id="qwen2.5-coder:7b")
        result = outcome.result
        assert result.outcome is OperationOutcome.SUCCESS, result.message
        assert result.phase_reached is OperationPhase.COMPLETE
        assert result.operation_type is OperationType.CONFIGURATION_ROLLBACK
        assert result.provider_id == "ollama"
        assert result.model_id == "qwen2.5-coder:7b"
        assert result.platform_id == PLATFORM_ID
        assert "matches its recorded SHA-256" in result.message
        assert rig.config_path.read_bytes() == _BACKUP
        assert "restore_backup" in rig.platform.calls

    def test_backs_up_the_replaced_state_first(self, tmp_path: Path) -> None:
        rig = make_restore_rig(tmp_path)
        outcome = run_restore(rig)
        assert len(outcome.pre_restore_backups) == 1
        pre_backup = outcome.pre_restore_backups[0]
        assert Path(pre_backup.backup_path).read_bytes() == _CURRENT
        assert pre_backup.source_path == str(rig.config_path)
        assert pre_backup.sha256 == sha256_hex(_CURRENT)
        # The result points at the recovery backup and the restored reference.
        assert outcome.result.backup == pre_backup
        assert outcome.backup == rig.backup

    def test_audit_records_the_restore(self, tmp_path: Path) -> None:
        rig = make_restore_rig(tmp_path)
        outcome = run_restore(rig, provider_id="ollama", model_id="m")
        events = rig.audit.events()
        assert len(events) == 1
        event = events[0]
        assert event.operation_type is OperationType.CONFIGURATION_ROLLBACK
        assert event.outcome is OperationOutcome.SUCCESS
        assert event.verification_depth is VerificationDepth.STATIC
        assert event.approved is True
        assert event.affected_paths == (str(rig.config_path),)
        assert event.provider_id == "ollama"
        assert event.operation_id == outcome.result.operation_id
        # The recorded backup is the safety backup taken before the restore.
        assert len(outcome.pre_restore_backups) == 1
        pre_backup = outcome.pre_restore_backups[0]
        assert event.backup_id == pre_backup.backup_id
        assert event.backup_path == pre_backup.backup_path
        assert event.backup_sha256 == sha256_hex(_CURRENT)

    def test_missing_current_file_is_recreated_without_a_pre_backup(self, tmp_path: Path) -> None:
        rig = make_restore_rig(tmp_path, current=None)
        outcome = run_restore(rig)
        assert outcome.result.outcome is OperationOutcome.SUCCESS
        assert rig.config_path.read_bytes() == _BACKUP
        assert outcome.pre_restore_backups == ()
        assert outcome.result.backup is None

    def test_already_identical_file_is_a_successful_noop(self, tmp_path: Path) -> None:
        rig = make_restore_rig(tmp_path, current=_BACKUP)
        outcome = run_restore(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.SUCCESS
        assert "already matches" in result.message
        assert "restore_backup" not in rig.platform.calls
        assert outcome.pre_restore_backups == ()
        assert rig.config_path.read_bytes() == _BACKUP


class TestRestoreRefusals:
    def test_missing_backup_file_fails_without_writes(self, tmp_path: Path) -> None:
        rig = make_restore_rig(tmp_path)
        rig.backup_file.unlink()
        before = backup_directories(rig.paths)
        outcome = run_restore(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.FAILURE
        assert result.phase_reached is OperationPhase.INSPECT
        assert "could not be read" in result.message
        assert result.user_action_required is True
        assert rig.config_path.read_bytes() == _CURRENT
        assert "restore_backup" not in rig.platform.calls
        assert backup_directories(rig.paths) == before
        assert len(rig.audit.events()) == 1

    def test_corrupted_backup_fails_its_integrity_check_without_writes(
        self, tmp_path: Path
    ) -> None:
        rig = make_restore_rig(tmp_path)
        rig.backup_file.write_bytes(_BACKUP + b"corruption")
        before = backup_directories(rig.paths)
        outcome = run_restore(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.FAILURE
        assert result.phase_reached is OperationPhase.INSPECT
        assert "integrity check" in result.message
        assert result.user_action_required is True
        assert rig.config_path.read_bytes() == _CURRENT
        assert backup_directories(rig.paths) == before

    def test_declined_approval_writes_nothing(self, tmp_path: Path) -> None:
        rig = make_restore_rig(tmp_path)
        before = backup_directories(rig.paths)
        outcome = run_restore(rig, approve=approve_no)
        result = outcome.result
        assert result.outcome is OperationOutcome.CANCELLED
        assert result.phase_reached is OperationPhase.APPROVAL
        assert "not approved" in result.message
        assert rig.config_path.read_bytes() == _CURRENT
        assert "restore_backup" not in rig.platform.calls
        assert backup_directories(rig.paths) == before
        event = rig.audit.events()[0]
        assert event.approved is False

    def test_dry_run_previews_without_writing_or_approving(self, tmp_path: Path) -> None:
        rig = make_restore_rig(tmp_path)
        approval_calls: list[RestorePreview] = []

        def approve(preview: RestorePreview) -> bool:
            approval_calls.append(preview)
            return True

        before = backup_directories(rig.paths)
        outcome = run_restore(rig, approve=approve, dry_run=True)
        result = outcome.result
        assert result.outcome is OperationOutcome.DRY_RUN
        assert result.phase_reached is OperationPhase.PREVIEW
        assert "nothing was written" in result.message
        assert approval_calls == []
        assert rig.config_path.read_bytes() == _CURRENT
        assert "restore_backup" not in rig.platform.calls
        assert backup_directories(rig.paths) == before
        assert any("sha256" in item for item in result.diagnostics)


class TestRestoreFailureRecovery:
    def test_adapter_failure_rolls_back_to_the_previous_state(self, tmp_path: Path) -> None:
        rig = make_restore_rig(
            tmp_path,
            platform_kwargs={"restore_error": ModelBridgeError("restore exploded")},
        )
        outcome = run_restore(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.FAILURE
        assert result.phase_reached is OperationPhase.APPLY
        assert "restore exploded" in result.message
        assert result.rollback_attempted is True
        assert result.rollback_succeeded is True
        assert rig.config_path.read_bytes() == _CURRENT

    def test_mismatched_restore_is_detected_and_rolled_back(self, tmp_path: Path) -> None:
        def wrong_bytes(backup: BackupReference) -> OperationResult:
            Path(backup.source_path).write_bytes(b"wrong bytes")
            now = datetime.now(UTC)
            return OperationResult(
                operation_type=OperationType.CONFIGURATION_ROLLBACK,
                outcome=OperationOutcome.SUCCESS,
                phase_reached=OperationPhase.ROLLBACK,
                message="fake restore wrote unexpected bytes",
                started_at=now,
                finished_at=now,
            )

        rig = make_restore_rig(tmp_path, platform_kwargs={"restore_behavior": wrong_bytes})
        outcome = run_restore(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.FAILURE
        assert result.phase_reached is OperationPhase.VALIDATE
        assert "does not match the backup SHA-256" in result.message
        assert result.rollback_succeeded is True
        assert rig.config_path.read_bytes() == _CURRENT

    def test_failed_rollback_is_surfaced_with_backup_location(self, tmp_path: Path) -> None:
        def sabotage(backup: BackupReference) -> OperationResult:
            path = Path(backup.source_path)
            path.unlink()
            path.mkdir()
            now = datetime.now(UTC)
            return OperationResult(
                operation_type=OperationType.CONFIGURATION_ROLLBACK,
                outcome=OperationOutcome.SUCCESS,
                phase_reached=OperationPhase.ROLLBACK,
                message="fake restore replaced the file with a directory",
                started_at=now,
                finished_at=now,
            )

        rig = make_restore_rig(tmp_path, platform_kwargs={"restore_behavior": sabotage})
        outcome = run_restore(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.FAILURE
        assert result.rollback_attempted is True
        assert result.rollback_succeeded is False
        assert result.user_action_required is True
        assert "manual repair is required" in result.message
        assert any(item.startswith("backup available:") for item in result.diagnostics)
        event = rig.audit.events()[0]
        assert event.rollback_attempted is True
        assert event.rollback_succeeded is False

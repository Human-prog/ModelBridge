"""Unit tests for the backup-restore transaction (``engine.restore``) (Phase 4).

Converted from pytest to stdlib unittest so the suite runs without
third-party packages (pytest is not installed in this environment).
"""

from __future__ import annotations

import tempfile
import unittest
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


class BaseRestoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()


class TestRestoreSuccess(BaseRestoreTest):
    def test_restores_the_recorded_bytes_and_verifies(self) -> None:
        rig = make_restore_rig(self.tmp_path)
        outcome = run_restore(rig, provider_id="ollama", model_id="qwen2.5-coder:7b")
        result = outcome.result
        self.assertIs(result.outcome, OperationOutcome.SUCCESS, result.message)
        self.assertIs(result.phase_reached, OperationPhase.COMPLETE)
        self.assertIs(result.operation_type, OperationType.CONFIGURATION_ROLLBACK)
        self.assertEqual(result.provider_id, "ollama")
        self.assertEqual(result.model_id, "qwen2.5-coder:7b")
        self.assertEqual(result.platform_id, PLATFORM_ID)
        self.assertIn("matches its recorded SHA-256", result.message)
        self.assertEqual(rig.config_path.read_bytes(), _BACKUP)
        self.assertIn("restore_backup", rig.platform.calls)

    def test_backs_up_the_replaced_state_first(self) -> None:
        rig = make_restore_rig(self.tmp_path)
        outcome = run_restore(rig)
        self.assertEqual(len(outcome.pre_restore_backups), 1)
        pre_backup = outcome.pre_restore_backups[0]
        self.assertEqual(Path(pre_backup.backup_path).read_bytes(), _CURRENT)
        self.assertEqual(pre_backup.source_path, str(rig.config_path))
        self.assertEqual(pre_backup.sha256, sha256_hex(_CURRENT))
        self.assertIs(outcome.result.backup, pre_backup)
        self.assertIs(outcome.backup, rig.backup)

    def test_audit_records_the_restore(self) -> None:
        rig = make_restore_rig(self.tmp_path)
        outcome = run_restore(rig, provider_id="ollama", model_id="m")
        events = rig.audit.events()
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertIs(event.operation_type, OperationType.CONFIGURATION_ROLLBACK)
        self.assertIs(event.outcome, OperationOutcome.SUCCESS)
        self.assertIs(event.verification_depth, VerificationDepth.STATIC)
        self.assertTrue(event.approved)
        self.assertEqual(event.affected_paths, (str(rig.config_path),))
        self.assertEqual(event.provider_id, "ollama")
        self.assertEqual(event.operation_id, outcome.result.operation_id)
        self.assertEqual(len(outcome.pre_restore_backups), 1)
        pre_backup = outcome.pre_restore_backups[0]
        self.assertEqual(event.backup_id, pre_backup.backup_id)
        self.assertEqual(event.backup_path, pre_backup.backup_path)
        self.assertEqual(event.backup_sha256, sha256_hex(_CURRENT))

    def test_missing_current_file_is_recreated_without_a_pre_backup(self) -> None:
        rig = make_restore_rig(self.tmp_path, current=None)
        outcome = run_restore(rig)
        self.assertIs(outcome.result.outcome, OperationOutcome.SUCCESS)
        self.assertEqual(rig.config_path.read_bytes(), _BACKUP)
        self.assertEqual(outcome.pre_restore_backups, ())
        self.assertIsNone(outcome.result.backup)

    def test_already_identical_file_is_a_successful_noop(self) -> None:
        rig = make_restore_rig(self.tmp_path, current=_BACKUP)
        outcome = run_restore(rig)
        result = outcome.result
        self.assertIs(result.outcome, OperationOutcome.SUCCESS)
        self.assertIn("already matches", result.message)
        self.assertNotIn("restore_backup", rig.platform.calls)
        self.assertEqual(outcome.pre_restore_backups, ())
        self.assertEqual(rig.config_path.read_bytes(), _BACKUP)


class TestRestoreRefusals(BaseRestoreTest):
    def test_missing_backup_file_fails_without_writes(self) -> None:
        rig = make_restore_rig(self.tmp_path)
        rig.backup_file.unlink()
        before = backup_directories(rig.paths)
        outcome = run_restore(rig)
        result = outcome.result
        self.assertIs(result.outcome, OperationOutcome.FAILURE)
        self.assertIs(result.phase_reached, OperationPhase.INSPECT)
        self.assertIn("could not be read", result.message)
        self.assertTrue(result.user_action_required)
        self.assertEqual(rig.config_path.read_bytes(), _CURRENT)
        self.assertNotIn("restore_backup", rig.platform.calls)
        self.assertEqual(backup_directories(rig.paths), before)
        self.assertEqual(len(rig.audit.events()), 1)

    def test_corrupted_backup_fails_its_integrity_check_without_writes(self) -> None:
        rig = make_restore_rig(self.tmp_path)
        rig.backup_file.write_bytes(_BACKUP + b"corruption")
        before = backup_directories(rig.paths)
        outcome = run_restore(rig)
        result = outcome.result
        self.assertIs(result.outcome, OperationOutcome.FAILURE)
        self.assertIs(result.phase_reached, OperationPhase.INSPECT)
        self.assertIn("integrity check", result.message)
        self.assertTrue(result.user_action_required)
        self.assertEqual(rig.config_path.read_bytes(), _CURRENT)
        self.assertEqual(backup_directories(rig.paths), before)

    def test_declined_approval_writes_nothing(self) -> None:
        rig = make_restore_rig(self.tmp_path)
        before = backup_directories(rig.paths)
        outcome = run_restore(rig, approve=approve_no)
        result = outcome.result
        self.assertIs(result.outcome, OperationOutcome.CANCELLED)
        self.assertIs(result.phase_reached, OperationPhase.APPROVAL)
        self.assertIn("not approved", result.message)
        self.assertEqual(rig.config_path.read_bytes(), _CURRENT)
        self.assertNotIn("restore_backup", rig.platform.calls)
        self.assertEqual(backup_directories(rig.paths), before)
        event = rig.audit.events()[0]
        self.assertFalse(event.approved)

    def test_dry_run_previews_without_writing_or_approving(self) -> None:
        rig = make_restore_rig(self.tmp_path)
        approval_calls: list[RestorePreview] = []

        def approve(preview: RestorePreview) -> bool:
            approval_calls.append(preview)
            return True

        before = backup_directories(rig.paths)
        outcome = run_restore(rig, approve=approve, dry_run=True)
        result = outcome.result
        self.assertIs(result.outcome, OperationOutcome.DRY_RUN)
        self.assertIs(result.phase_reached, OperationPhase.PREVIEW)
        self.assertIn("nothing was written", result.message)
        self.assertEqual(approval_calls, [])
        self.assertEqual(rig.config_path.read_bytes(), _CURRENT)
        self.assertNotIn("restore_backup", rig.platform.calls)
        self.assertEqual(backup_directories(rig.paths), before)
        self.assertTrue(any("sha256" in item for item in result.diagnostics))


class TestRestoreFailureRecovery(BaseRestoreTest):
    def test_adapter_failure_rolls_back_to_the_previous_state(self) -> None:
        rig = make_restore_rig(
            self.tmp_path,
            platform_kwargs={"restore_error": ModelBridgeError("restore exploded")},
        )
        outcome = run_restore(rig)
        result = outcome.result
        self.assertIs(result.outcome, OperationOutcome.FAILURE)
        self.assertIs(result.phase_reached, OperationPhase.APPLY)
        self.assertIn("restore exploded", result.message)
        self.assertTrue(result.rollback_attempted)
        self.assertTrue(result.rollback_succeeded)
        self.assertEqual(rig.config_path.read_bytes(), _CURRENT)

    def test_mismatched_restore_is_detected_and_rolled_back(self) -> None:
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

        rig = make_restore_rig(
            self.tmp_path, platform_kwargs={"restore_behavior": wrong_bytes}
        )
        outcome = run_restore(rig)
        result = outcome.result
        self.assertIs(result.outcome, OperationOutcome.FAILURE)
        self.assertIs(result.phase_reached, OperationPhase.VALIDATE)
        self.assertIn("does not match the backup SHA-256", result.message)
        self.assertTrue(result.rollback_succeeded)
        self.assertEqual(rig.config_path.read_bytes(), _CURRENT)

    def test_failed_rollback_is_surfaced_with_backup_location(self) -> None:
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

        rig = make_restore_rig(
            self.tmp_path, platform_kwargs={"restore_behavior": sabotage}
        )
        outcome = run_restore(rig)
        result = outcome.result
        self.assertIs(result.outcome, OperationOutcome.FAILURE)
        self.assertTrue(result.rollback_attempted)
        self.assertFalse(result.rollback_succeeded)
        self.assertTrue(result.user_action_required)
        self.assertIn("manual repair is required", result.message)
        self.assertTrue(any(item.startswith("backup available:") for item in result.diagnostics))
        event = rig.audit.events()[0]
        self.assertTrue(event.rollback_attempted)
        self.assertFalse(event.rollback_succeeded)


if __name__ == "__main__":
    unittest.main()

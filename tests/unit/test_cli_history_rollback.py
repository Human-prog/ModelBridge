"""CLI tests for ``history`` and ``rollback`` (Phase 3).

A real switch (through the injected adapter doubles) produces the audit record
and backup that ``history`` and ``rollback`` then consume, so the display and
restore paths are exercised end to end at the CLI level without touching any
real platform.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from modelbridge.cli import app
from modelbridge.contracts.operation_v1 import OperationOutcome, OperationPhase, OperationType
from modelbridge.security.audit import AuditEvent, AuditLog
from tests.fixtures.cli_harness import CliHarness, install_harness, plain, runner, switch_args
from tests.fixtures.fake_adapters import PLATFORM_ID, PROVIDER_ID

_ORIGINAL = b'{"original": true}\n'
_APPLIED = b'{"fake": "applied"}\n'


def create_args(name: str) -> list[str]:
    return [
        "profile",
        "create",
        name,
        "--provider",
        PROVIDER_ID,
        "--model",
        "fake-model",
        "--platform",
        PLATFORM_ID,
    ]


def switch_and_find_backup(harness: CliHarness) -> AuditEvent:
    """Run an approved switch and return the audit event that recorded its backup."""
    harness.config_path.write_bytes(_ORIGINAL)
    result = runner.invoke(app, switch_args("--yes"))
    assert result.exit_code == 0, plain(result.output)
    events = AuditLog(harness.paths.audit_log_path).events()
    assert events
    assert events[0].backup_id is not None
    return events[0]


def append_event(
    log: AuditLog,
    *,
    operation_id: str,
    operation_type: OperationType,
    message: str = "recorded",
    backup_id: str | None = None,
    backup_path: str | None = None,
) -> None:
    log.append(
        AuditEvent(
            operation_id=operation_id,
            operation_type=operation_type,
            outcome=OperationOutcome.SUCCESS,
            phase_reached=OperationPhase.COMPLETE,
            message=message,
            app_version="test",
            backup_id=backup_id,
            backup_path=backup_path,
        )
    )


class TestHistory:
    def test_empty_history_is_reported(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["history"])
        assert result.exit_code == 0
        assert "No operations are recorded yet" in plain(result.output)

    def test_history_shows_switch_with_profile_name(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        runner.invoke(app, create_args("work"))
        harness.config_path.write_bytes(_ORIGINAL)
        switch = runner.invoke(app, ["switch", "--profile", "work", "--yes"])
        assert switch.exit_code == 0, plain(switch.output)
        result = runner.invoke(app, ["history"])
        assert result.exit_code == 0
        output = plain(result.output)
        assert "configuration_apply" in output
        assert "success" in output
        assert "work" in output

    def test_history_is_newest_first_and_honours_the_limit(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        log = AuditLog(harness.paths.audit_log_path)
        append_event(log, operation_id="one", operation_type=OperationType.HEALTH_CHECK)
        append_event(log, operation_id="two", operation_type=OperationType.PROVIDER_DISCOVERY)
        append_event(log, operation_id="three", operation_type=OperationType.MODEL_DISCOVERY)
        result = runner.invoke(app, ["history", "--limit", "2"])
        assert result.exit_code == 0
        output = plain(result.output)
        assert "2 of 3 record(s) shown" in output
        assert "model_discovery" in output
        assert "provider_discovery" in output
        assert "health_check" not in output

    def test_history_reports_unreadable_lines_without_failing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        log = AuditLog(harness.paths.audit_log_path)
        append_event(log, operation_id="good", operation_type=OperationType.HEALTH_CHECK)
        with log.path.open("a", encoding="utf-8") as handle:
            handle.write("{this is not json}\n")
        result = runner.invoke(app, ["history"])
        assert result.exit_code == 0
        output = plain(result.output)
        assert "health_check" in output
        assert "could not be read" in output


class TestRollbackList:
    def test_empty_list_is_reported(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["rollback", "--list"])
        assert result.exit_code == 0
        assert "No recorded backups exist" in plain(result.output)

    def test_list_shows_the_recorded_backup(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        event = switch_and_find_backup(harness)
        result = runner.invoke(app, ["rollback", "--list"])
        assert result.exit_code == 0
        output = plain(result.output)
        assert str(event.backup_id) in output
        # Long paths may be wrapped by the table renderer: compare without whitespace.
        compact = "".join(output.split())
        assert "".join(str(harness.config_path).split()) in compact
        assert PROVIDER_ID in output

    def test_list_marks_records_without_integrity_metadata(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        log = AuditLog(harness.paths.audit_log_path)
        append_event(
            log,
            operation_id="old",
            operation_type=OperationType.CONFIGURATION_APPLY,
            backup_id="old-backup",
            backup_path=str(tmp_path / "old-backup.bin"),
        )
        result = runner.invoke(app, ["rollback", "--list"])
        assert result.exit_code == 0
        output = plain(result.output)
        assert "No recorded backups exist" in output
        assert "no integrity metadata" in output


class TestRollbackRestore:
    def test_restore_by_id_returns_the_original_bytes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        event = switch_and_find_backup(harness)
        assert harness.config_path.read_bytes() == _APPLIED
        result = runner.invoke(app, ["rollback", "--backup", event.backup_id or "", "--yes"])
        assert result.exit_code == 0, plain(result.output)
        output = plain(result.output)
        assert "SUCCESS" in output
        assert "matches its recorded SHA-256" in output
        assert harness.config_path.read_bytes() == _ORIGINAL
        events = AuditLog(harness.paths.audit_log_path).events()
        assert len(events) == 2
        assert events[1].operation_type is OperationType.CONFIGURATION_ROLLBACK
        assert events[1].outcome is OperationOutcome.SUCCESS

    def test_restore_by_backup_path_returns_the_original_bytes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        event = switch_and_find_backup(harness)
        result = runner.invoke(app, ["rollback", "--backup", event.backup_path or "", "--yes"])
        assert result.exit_code == 0, plain(result.output)
        assert harness.config_path.read_bytes() == _ORIGINAL

    def test_dry_run_previews_without_writing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        event = switch_and_find_backup(harness)
        result = runner.invoke(app, ["rollback", "--backup", event.backup_id or "", "--dry-run"])
        assert result.exit_code == 0, plain(result.output)
        assert "DRY_RUN" in plain(result.output)
        assert harness.config_path.read_bytes() == _APPLIED

    def test_non_interactive_without_yes_cancels(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        event = switch_and_find_backup(harness)
        result = runner.invoke(app, ["rollback", "--backup", event.backup_id or ""])
        assert result.exit_code == 1
        output = plain(result.output)
        assert "CANCELLED" in output
        assert "not interactive" in output
        assert harness.config_path.read_bytes() == _APPLIED

    def test_corrupted_backup_fails_safely(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        event = switch_and_find_backup(harness)
        Path(event.backup_path or "").write_bytes(b"corruption")
        result = runner.invoke(app, ["rollback", "--backup", event.backup_id or "", "--yes"])
        assert result.exit_code == 1
        output = plain(result.output)
        assert "integrity check" in output
        assert "User action required" in output
        assert harness.config_path.read_bytes() == _APPLIED

    def test_unknown_backup_value_fails_with_a_hint(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["rollback", "--backup", "not-a-backup", "--yes"])
        assert result.exit_code == 1
        assert "no recorded backup matches" in plain(result.output)

    def test_missing_backup_option_fails_with_a_hint(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["rollback"])
        assert result.exit_code == 1
        assert "provide --backup" in plain(result.output)

    def test_restore_records_context_and_safety_backup(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        event = switch_and_find_backup(harness)
        result = runner.invoke(app, ["rollback", "--backup", event.backup_id or "", "--yes"])
        assert result.exit_code == 0
        events = AuditLog(harness.paths.audit_log_path).events()
        rollback_event = events[-1]
        assert rollback_event.provider_id == PROVIDER_ID
        assert rollback_event.model_id == "fake-model"
        assert rollback_event.affected_paths == (str(harness.config_path),)
        assert rollback_event.backup_path is not None
        assert Path(rollback_event.backup_path).read_bytes() == _APPLIED

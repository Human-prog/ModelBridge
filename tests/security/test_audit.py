"""Security tests for the append-only, redacted JSON Lines audit log."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from modelbridge.contracts.operation_v1 import (
    BackupReference,
    OperationOutcome,
    OperationPhase,
    OperationType,
    VerificationDepth,
)
from modelbridge.security.audit import AuditEvent, AuditLog
from modelbridge.utils.files import sha256_hex
from tests.fixtures.fake_adapters import make_operation_result

_TOKEN = "abcdefghijklmnopqrstuvwx"  # noqa: S105 - fake token used to prove redaction
_BEARER = f"Bearer {_TOKEN}"


def make_event(**overrides: object) -> AuditEvent:
    defaults: dict[str, object] = {
        "operation_id": "op-1",
        "operation_type": OperationType.CONFIGURATION_APPLY,
        "outcome": OperationOutcome.SUCCESS,
        "phase_reached": OperationPhase.COMPLETE,
        "message": "configuration updated",
        "app_version": "0.2.0",
    }
    return AuditEvent.model_validate({**defaults, **overrides})


class TestAppendAndRead:
    def test_append_writes_one_json_line(self, tmp_path: Path) -> None:
        log = AuditLog(tmp_path / "audit" / "operations.jsonl")
        returned = log.append(make_event())
        lines = log.path.read_text(encoding="utf-8").splitlines()
        assert len(lines) == 1
        parsed = json.loads(lines[0])
        assert parsed == json.loads(returned.model_dump_json())
        assert parsed["operation_id"] == "op-1"
        assert parsed["outcome"] == "success"

    def test_append_creates_parent_directories(self, tmp_path: Path) -> None:
        log = AuditLog(tmp_path / "a" / "b" / "operations.jsonl")
        log.append(make_event())
        assert log.path.is_file()

    def test_round_trip_reading_events(self, tmp_path: Path) -> None:
        log = AuditLog(tmp_path / "operations.jsonl")
        log.append(make_event(operation_id="first"))
        log.append(make_event(operation_id="second", outcome=OperationOutcome.CANCELLED))
        events = log.events()
        assert [event.operation_id for event in events] == ["first", "second"]
        assert events[1].outcome is OperationOutcome.CANCELLED

    def test_missing_log_reads_as_empty(self, tmp_path: Path) -> None:
        assert AuditLog(tmp_path / "missing.jsonl").events() == []

    def test_newlines_in_messages_stay_on_one_line(self, tmp_path: Path) -> None:
        log = AuditLog(tmp_path / "operations.jsonl")
        log.append(make_event(message="first line\nsecond line"))
        assert len(log.path.read_text(encoding="utf-8").splitlines()) == 1
        assert log.events()[0].message == "first line\nsecond line"

    def test_unicode_survives_the_round_trip(self, tmp_path: Path) -> None:
        log = AuditLog(tmp_path / "operations.jsonl")
        log.append(make_event(message="caf\u00e9 \u2192 termin\u00e9"))
        assert log.events()[0].message == "caf\u00e9 \u2192 termin\u00e9"


class TestRedaction:
    def test_message_and_diagnostics_are_redacted_at_write_time(self, tmp_path: Path) -> None:
        log = AuditLog(tmp_path / "operations.jsonl")
        event = make_event(
            message=f"authentication failed: Authorization: {_BEARER}",
            diagnostics=(f"retried with {_BEARER}",),
        )
        returned = log.append(event)
        assert _TOKEN not in returned.message
        assert _TOKEN not in returned.diagnostics[0]
        assert "[REDACTED]" in returned.message
        file_text = log.path.read_text(encoding="utf-8")
        assert _TOKEN not in file_text
        assert "[REDACTED]" in file_text

    def test_redaction_survives_re_reading(self, tmp_path: Path) -> None:
        log = AuditLog(tmp_path / "operations.jsonl")
        log.append(make_event(message=f"token leak: {_BEARER}"))
        assert _TOKEN not in log.events()[0].message


class TestFailureBehaviour:
    def test_append_failure_raises_oserror(self, tmp_path: Path) -> None:
        blocker = tmp_path / "blocker"
        blocker.write_text("this file is in the way", encoding="utf-8")
        log = AuditLog(blocker / "audit" / "operations.jsonl")
        with pytest.raises((NotADirectoryError, FileNotFoundError, FileExistsError)):
            log.append(make_event())

    @pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits only")
    def test_created_log_is_owner_only(self, tmp_path: Path) -> None:
        log = AuditLog(tmp_path / "operations.jsonl")
        log.append(make_event())
        assert (log.path.stat().st_mode & 0o777) == 0o600


class TestFromOperationResult:
    def test_copies_fields_and_records_approval_context(self) -> None:
        result = make_operation_result(
            OperationType.CONFIGURATION_APPLY,
            OperationOutcome.SUCCESS,
            OperationPhase.COMPLETE,
            "done",
            provider_id="provider-x",
            platform_id="platform-y",
            model_id="model-z",
        )
        event = AuditEvent.from_operation_result(
            result,
            app_version="0.9.0",
            profile_id="profile-1",
            verification_depth=VerificationDepth.LIVE_CONNECTION,
            affected_paths=("C:/config.json",),
            approved=True,
        )
        assert event.operation_id == result.operation_id
        assert event.outcome is OperationOutcome.SUCCESS
        assert event.provider_id == "provider-x"
        assert event.platform_id == "platform-y"
        assert event.model_id == "model-z"
        assert event.profile_id == "profile-1"
        assert event.verification_depth is VerificationDepth.LIVE_CONNECTION
        assert event.affected_paths == ("C:/config.json",)
        assert event.approved is True
        assert event.backup_id is None
        assert event.backup_path is None
        assert event.app_version == "0.9.0"

    def test_backup_reference_is_copied(self) -> None:
        data = b'{"a": 1}'
        backup = BackupReference(
            backup_id="backup-1",
            source_path="C:/config.json",
            backup_path="C:/backups/01-config.json",
            sha256=sha256_hex(data),
            size_bytes=len(data),
            created_at=datetime.now(UTC),
        )
        result = make_operation_result(
            OperationType.CONFIGURATION_APPLY,
            OperationOutcome.FAILURE,
            OperationPhase.VERIFY,
            "failed after write",
        ).model_copy(update={"backup": backup})
        event = AuditEvent.from_operation_result(result, app_version="0.9.0")
        assert event.backup_id == "backup-1"
        assert event.backup_path == "C:/backups/01-config.json"
        assert event.backup_sha256 == sha256_hex(data)
        assert event.backup_size_bytes == len(data)


class TestReadEvents:
    def test_missing_log_reads_as_empty(self, tmp_path: Path) -> None:
        assert AuditLog(tmp_path / "operations.jsonl").read_events() == ([], ())

    def test_valid_records_round_trip(self, tmp_path: Path) -> None:
        log = AuditLog(tmp_path / "operations.jsonl")
        log.append(make_event())
        log.append(make_event(operation_id="op-2"))
        events, problems = log.read_events()
        assert problems == ()
        assert [event.operation_id for event in events] == ["op-1", "op-2"]

    def test_unreadable_lines_are_reported_not_raised(self, tmp_path: Path) -> None:
        log = AuditLog(tmp_path / "operations.jsonl")
        log.append(make_event())
        with log.path.open("a", encoding="utf-8") as handle:
            handle.write("{not json}\n")
        events, problems = log.read_events()
        assert [event.operation_id for event in events] == ["op-1"]
        assert len(problems) == 1
        assert "line 2" in problems[0]
        # The strict reader still fails loudly.
        with pytest.raises(ValidationError, match="validation error"):
            log.events()

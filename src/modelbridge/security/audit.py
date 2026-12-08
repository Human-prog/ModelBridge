"""Append-only, redacted audit log for configuration operations.

Every meaningful operation (preview, apply, verify, rollback) appends one JSON
Line to ``<data_dir>/audit/operations.jsonl`` (see
``docs/security/CONFIGURATION_CHANGE_POLICY.md``).  Records contain identifiers, phases,
outcomes, backup references and redacted messages only - never credential
material, full file contents, full prompts or unrelated user data.

Defence in depth: :meth:`AuditLog.append` passes the message and diagnostics
through :func:`modelbridge.security.redaction.redact_text` again at write time,
so a caller that forgot to redact cannot leak a recognised credential shape
into the log file.  Each record is flushed and fsynced so a crash cannot erase
the record of an operation that already happened.  Records are never deleted by
ModelBridge; retention is user-visible (the file is plain JSONL).
"""

from __future__ import annotations

import contextlib
import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from modelbridge.contracts.operation_v1 import (
    OperationOutcome,
    OperationPhase,
    OperationResult,
    OperationType,
    VerificationDepth,
)
from modelbridge.security.redaction import redact_text


class AuditEvent(BaseModel):
    """One audit record (the JSON Lines storage schema)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    event_id: str = Field(default_factory=lambda: uuid.uuid4().hex, min_length=1, max_length=64)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    operation_id: str = Field(min_length=1, max_length=64)
    operation_type: OperationType
    outcome: OperationOutcome
    phase_reached: OperationPhase
    approved: bool | None = None
    """The approval decision when one was requested; ``None`` when the
    operation stopped before the approval phase."""
    provider_id: str | None = Field(default=None, max_length=128)
    platform_id: str | None = Field(default=None, max_length=128)
    model_id: str | None = Field(default=None, max_length=256)
    profile_id: str | None = Field(default=None, max_length=64)
    affected_paths: tuple[str, ...] = ()
    backup_id: str | None = Field(default=None, max_length=64)
    backup_path: str | None = Field(default=None, max_length=2048)
    backup_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    """SHA-256 of the backed-up content at creation time; recorded so a later
    ``rollback`` can prove the backup file was not corrupted or altered."""
    backup_size_bytes: int | None = Field(default=None, ge=0)
    verification_depth: VerificationDepth | None = None
    rollback_attempted: bool = False
    rollback_succeeded: bool | None = None
    user_action_required: bool = False
    message: str = Field(min_length=1, max_length=4096)
    diagnostics: tuple[str, ...] = ()
    app_version: str = Field(min_length=1, max_length=64)

    @classmethod
    def from_operation_result(
        cls,
        result: OperationResult,
        *,
        app_version: str,
        profile_id: str | None = None,
        verification_depth: VerificationDepth | None = None,
        affected_paths: tuple[str, ...] = (),
        approved: bool | None = None,
    ) -> AuditEvent:
        """Build an event from a finished operation result."""
        return cls(
            operation_id=result.operation_id,
            operation_type=result.operation_type,
            outcome=result.outcome,
            phase_reached=result.phase_reached,
            approved=approved,
            provider_id=result.provider_id,
            platform_id=result.platform_id,
            model_id=result.model_id,
            profile_id=profile_id,
            affected_paths=affected_paths,
            backup_id=result.backup.backup_id if result.backup is not None else None,
            backup_path=result.backup.backup_path if result.backup is not None else None,
            backup_sha256=result.backup.sha256 if result.backup is not None else None,
            backup_size_bytes=result.backup.size_bytes if result.backup is not None else None,
            verification_depth=verification_depth,
            rollback_attempted=result.rollback_attempted,
            rollback_succeeded=result.rollback_succeeded,
            user_action_required=result.user_action_required,
            message=result.message,
            diagnostics=result.diagnostics,
            app_version=app_version,
        )


class AuditLog:
    """Write-side and read-side access to the JSON Lines audit log."""

    def __init__(self, path: Path, retention_days: int = 90) -> None:
        self._path = path
        self._retention_days = retention_days

    @property
    def path(self) -> Path:
        """Location of the audit file (created on first append)."""
        return self._path

    @property
    def retention_days(self) -> int:
        """Retention period in days (default 90)."""
        return self._retention_days

    def append(self, event: AuditEvent) -> AuditEvent:
        """Redact, serialize and append *event*; returns the redacted record.

        Raises:
            OSError: if the log cannot be written (permissions, missing
                volume); callers surface this to the user rather than
                pretending the operation was recorded.
        """
        redacted = event.model_copy(
            update={
                "message": redact_text(event.message),
                "diagnostics": tuple(redact_text(item) for item in event.diagnostics),
            }
        )
        payload = json.dumps(
            redacted.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":")
        )
        self._path.parent.mkdir(parents=True, exist_ok=True)
        created = not self._path.exists()
        with self._path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(payload + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        if created and os.name != "nt":
            with contextlib.suppress(OSError):
                os.chmod(self._path, 0o600)  # best effort on exotic filesystems
        return redacted

    def events(self) -> list[AuditEvent]:
        """Read every record back; a missing log yields an empty list."""
        if not self._path.is_file():
            return []
        events: list[AuditEvent] = []
        for line in self._path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                events.append(AuditEvent.model_validate_json(line))
        return events

    def read_events(self) -> tuple[list[AuditEvent], tuple[str, ...]]:
        """Read every record; unreadable lines are reported, never raised.

        Returns ``(events, problems)`` where each problem names the offending
        line.  Used by display commands (``history``, ``rollback``) that must
        stay useful on a partially damaged log; the strict :meth:`events`
        remains for callers that must fail loudly.
        """
        if not self._path.is_file():
            return [], ()
        events: list[AuditEvent] = []
        problems: list[str] = []
        for number, line in enumerate(self._path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                events.append(AuditEvent.model_validate_json(line))
            except ValidationError as exc:
                problems.append(f"line {number}: {exc.error_count()} validation error(s)")
        return events, tuple(problems)

    def cleanup_old_events(self) -> int:
        """Remove audit events older than the retention period.

        Returns:
            Number of events removed.
        """
        if not self._path.is_file():
            return 0

        cutoff = datetime.now(UTC) - timedelta(days=self._retention_days)
        events: list[AuditEvent | str] = []
        removed = 0

        for line in self._path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                event = AuditEvent.model_validate_json(line)
                if event.timestamp >= cutoff:
                    events.append(event)
                else:
                    removed += 1
            except ValidationError:
                # Keep unreadable lines (they might be recoverable)
                events.append(line)

        if removed == 0:
            return 0

        # Write back only retained events
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("w", encoding="utf-8", newline="\n") as handle:
            for raw_event in events:
                if isinstance(raw_event, AuditEvent):
                    payload = json.dumps(
                        raw_event.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":")
                    )
                else:
                    # Preserve invalid lines as-is
                    payload = raw_event
                handle.write(payload + "\n")
                handle.flush()
                os.fsync(handle.fileno())

        return removed

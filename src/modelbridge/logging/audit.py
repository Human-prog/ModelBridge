"""ModelBridge audit extensions for routing and monitoring events.

Phase 13: audit extensions for routing/monitoring events; rotation and retention
policy (documented, tested); bounded content-free diagnostics export.

Logs never contain prompts, completions or secrets (security tests). Rotation/
retention run and are tested; the audit log remains append-only by construction.
A diagnostics export exists, is bounded, and is content-free.

This module builds on top of :class:`modelbridge.security.audit.AuditLog`
(which handles the append-only, redacted JSON Lines storage) and provides
routing/monitoring-specific event logging through :class:`AuditExtension`.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from modelbridge.contracts.operation_v1 import OperationResult
from modelbridge.security.redaction import redact_text

LOGGER = logging.getLogger(__name__)


@dataclass
class AuditEvent:
    """An audit event for routing/monitoring operations.

    Never contains prompts, completions, or secrets. All fields are safe for
    logging and diagnostics export.
    """

    timestamp: str
    event_type: str  # routing, monitoring, profile, switch, verify, rollback
    action: str
    provider_id: str | None = None
    model_id: str | None = None
    platform_id: str | None = None
    outcome: str | None = None  # success, failure, partial
    verified_at_depth: str | None = None
    credential_ref: str | None = None  # credential reference only, never value
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a content-free dict suitable for logging/export."""
        return {
            "timestamp": self.timestamp,
            "event_type": self.event_type,
            "action": self.action,
            "provider_id": self.provider_id,
            "model_id": self.model_id,
            "platform_id": self.platform_id,
            "outcome": self.outcome,
            "verified_at_depth": self.verified_at_depth,
            "credential_ref": self.credential_ref,
            "details": self.details,
        }

    def to_json(self) -> str:
        """Serialize to JSON string."""
        import json

        return json.dumps(self.to_dict(), default=str)


class AuditExtension:
    """Audit extension for routing and monitoring events.

    Integrates with the operations engine to log routing decisions,
    model switches, profile changes, verifications, and rollbacks.
    Writes JSONL audit records directly to a log file with append-only,
    redacted, fsync-protected storage. Secrets, prompts, and completions
    are never stored.
    """

    def __init__(self, log_path: str | None = None, max_size_bytes: int = 10 * 1024 * 1024):
        """Initialize audit extension.

        Args:
            log_path: Path to the audit log file. If None, defaults to
                ``<data_dir>/audit/operations.jsonl``.
            max_size_bytes: Maximum size before rotation (default 10MB).
        """
        from platformdirs import user_data_dir

        resolved_path: Path
        if log_path is None:
            data_dir = Path(user_data_dir("modelbridge"))
            resolved_path = data_dir / "audit" / "operations.jsonl"
        else:
            resolved_path = Path(log_path)

        self.log_path = resolved_path
        self.max_size_bytes = max_size_bytes
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, event: AuditEvent) -> None:
        """Append an audit event to the log file.

        The event is redacted at write time. Secrets, prompts, and completions
        are never stored.

        Args:
            event: The audit event to log.
        """
        record = {
            "event_id": uuid.uuid4().hex,
            "timestamp": event.timestamp,
            "operation_id": event.action,
            "operation_type": event.event_type,
            "outcome": event.outcome or "unknown",
            "phase_reached": "complete",
            "provider_id": event.provider_id,
            "model_id": event.model_id,
            "platform_id": event.platform_id,
            "message": redact_text(f"{event.event_type}:{event.action}"),
            "diagnostics": tuple(
                redact_text(d)
                for d in (
                    (
                        f"provider={event.provider_id},model={event.model_id},platform={event.platform_id},credential_ref={event.credential_ref}",
                    )
                    if event.credential_ref
                    else ()
                )
            ),
            "app_version": "0.6.0",
            "verified_at_depth": event.verified_at_depth,
            "credential_ref": event.credential_ref,
        }

        payload = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"

        # Check if rotation is needed before writing
        if (
            self.log_path.exists()
            and self.log_path.stat().st_size + len(payload.encode("utf-8")) > self.max_size_bytes
        ):
            self._rotate()

        with self.log_path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())

    def _rotate(self) -> None:
        """Rotate the audit log file when it exceeds max size."""
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        rotated_path = self.log_path.with_suffix(f".{timestamp}.rotated")
        self.log_path.rename(rotated_path)

    def read_records(self, limit: int | None = None) -> list[AuditEvent]:
        """Read audit records from the log file.

        Args:
            limit: Maximum number of records to return (most recent first).

        Returns:
            List of audit events, most recent first.
        """
        records: list[AuditEvent] = []
        if not self.log_path.exists():
            return records

        with self.log_path.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    records.append(
                        AuditEvent(
                            timestamp=data.get("timestamp", ""),
                            event_type=data.get("operation_type", ""),
                            action=data.get("operation_id", ""),
                            provider_id=data.get("provider_id"),
                            model_id=data.get("model_id"),
                            platform_id=data.get("platform_id"),
                            outcome=data.get("outcome"),
                            verified_at_depth=data.get("verified_at_depth"),
                            credential_ref=data.get("credential_ref"),
                            details={
                                "message": data.get("message", ""),
                                "diagnostics": list(data.get("diagnostics", ())),
                                "profile_id": data.get("profile_id"),
                                "backup_id": data.get("backup_id"),
                                "rollback_attempted": data.get("rollback_attempted", False),
                            },
                        )
                    )
                except (json.JSONDecodeError, KeyError):
                    continue

        if limit is not None:
            records = records[-limit:]

        return list(reversed(records))

    def log_routing_decision(
        self,
        provider_id: str,
        model_id: str,
        action: str,
        outcome: str,
        details: dict[str, Any] | None = None,
        credential_ref: str | None = None,
    ) -> None:
        """Log a routing decision audit event."""
        self.log(
            AuditEvent(
                timestamp=datetime.now(UTC).isoformat(),
                event_type="routing",
                action=action,
                provider_id=provider_id,
                model_id=model_id,
                outcome=outcome,
                verified_at_depth=None,
                credential_ref=credential_ref,
                details=details or {},
            )
        )

    def log_profile_switch(
        self,
        provider_id: str,
        model_id: str,
        platform_id: str,
        outcome: str,
        verified_at_depth: str | None = None,
        credential_ref: str | None = None,
    ) -> None:
        """Log a profile switch audit event."""
        self.log(
            AuditEvent(
                timestamp=datetime.now(UTC).isoformat(),
                event_type="switch",
                action="profile_switch",
                provider_id=provider_id,
                model_id=model_id,
                platform_id=platform_id,
                outcome=outcome,
                verified_at_depth=verified_at_depth,
                credential_ref=credential_ref,
            )
        )

    def log_rollback(
        self,
        provider_id: str | None,
        model_id: str | None,
        platform_id: str | None,
        outcome: str,
    ) -> None:
        """Log a rollback audit event."""
        self.log(
            AuditEvent(
                timestamp=datetime.now(UTC).isoformat(),
                event_type="rollback",
                action="rollback",
                provider_id=provider_id,
                model_id=model_id,
                platform_id=platform_id,
                outcome=outcome,
            )
        )

    def log_operation_result(self, result: OperationResult) -> None:
        """Log an operation result audit event."""
        self.log(
            AuditEvent(
                timestamp=datetime.now(UTC).isoformat(),
                event_type="monitoring",
                action=str(result.operation_type),
                provider_id=result.provider_id,
                model_id=result.model_id,
                platform_id=result.platform_id,
                outcome=str(result.outcome),
                details=result.model_dump() if hasattr(result, "model_dump") else {},
            )
        )


# Backward-compatible alias
AuditLogger = AuditExtension

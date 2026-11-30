"""JSONL audit logging for context operations (Phase 1).

Append-only, redacted audit log for context package store, retrieve,
transform, and recovery events. Follows the same pattern as
``modelbridge.security.audit.AuditLog``: redacted at write time,
fsync-protected, append-only, never contains credential values.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from modelbridge.security.redaction import redact_text

logger = logging.getLogger(__name__)


class ContextAuditLog:
    """Write-side and read-side access to the context audit JSONL log.

    Records store, retrieve, transform, and recovery events with
    identifiers and outcomes only — never credential values, prompts,
    or response bodies.
    """

    EVENT_STORE = "context.store"
    EVENT_RETRIEVE = "context.retrieve"
    EVENT_TRANSFORM = "context.transform"
    EVENT_RECOVER = "context.recover"

    def __init__(self, path: Path) -> None:
        self._path = Path(path)

    @property
    def path(self) -> Path:
        """Location of the audit file (created on first append)."""
        return self._path

    def log_store(self, package_id: str, source: str, source_type: str) -> None:
        """Record that a context package was stored."""
        self._append(
            event_type=self.EVENT_STORE,
            package_id=package_id,
            source=source,
            source_type=source_type,
            outcome="success",
            message=f"stored context package from {source}",
        )
        logger.debug(
            "ContextAuditLog.log_store: package_id=%s source=%s source_type=%s",
            package_id,
            source,
            source_type,
        )

    def log_retrieve(self, package_id: str, found: bool) -> None:
        """Record a context package retrieval attempt."""
        self._append(
            event_type=self.EVENT_RETRIEVE,
            package_id=package_id,
            outcome="success" if found else "not_found",
            message=f"retrieved context package {'found' if found else 'not found'}",
        )
        logger.debug(
            "ContextAuditLog.log_retrieve: package_id=%s found=%s",
            package_id,
            found,
        )

    def log_transform(self, source_id: str, derived_id: str, transform_type: str) -> None:
        """Record a context transformation."""
        self._append(
            event_type=self.EVENT_TRANSFORM,
            package_id=derived_id,
            parent_id=source_id,
            transform_type=transform_type,
            outcome="success",
            message=f"transformed {source_id} via {transform_type}",
        )
        logger.debug(
            "ContextAuditLog.log_transform: source_id=%s derived_id=%s transform_type=%s",
            source_id,
            derived_id,
            transform_type,
        )

    def log_recover(self, package_id: str, original_id: str, chain_length: int) -> None:
        """Record a context recovery (walking back to the original)."""
        self._append(
            event_type=self.EVENT_RECOVER,
            package_id=package_id,
            original_id=original_id,
            chain_length=chain_length,
            outcome="success",
            message=f"recovered original {original_id} over {chain_length} hops",
        )
        logger.debug(
            "ContextAuditLog.log_recover: package_id=%s original_id=%s chain_length=%d",
            package_id,
            original_id,
            chain_length,
        )

    # -- internal -----------------------------------------------------------

    def _append(
        self,
        *,
        event_type: str,
        package_id: str,
        outcome: str,
        message: str,
        parent_id: str | None = None,
        transform_type: str | None = None,
        source: str | None = None,
        source_type: str | None = None,
        original_id: str | None = None,
        chain_length: int | None = None,
    ) -> None:
        record: dict[str, Any] = {
            "event_id": uuid.uuid4().hex,
            "timestamp": datetime.now(UTC).isoformat(),
            "event_type": event_type,
            "package_id": package_id,
            "outcome": outcome,
            "message": redact_text(message),
            "app_version": "0.7.0",
        }
        if parent_id is not None:
            record["parent_id"] = parent_id
        if transform_type is not None:
            record["transform_type"] = transform_type
        if source is not None:
            record["source"] = redact_text(source)
        if source_type is not None:
            record["source_type"] = source_type
        if original_id is not None:
            record["original_id"] = original_id
        if chain_length is not None:
            record["chain_length"] = chain_length

        payload = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
        self._path.parent.mkdir(parents=True, exist_ok=True)
        created = not self._path.exists()
        with self._path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        logger.debug(
            "ContextAuditLog._append: event_type=%s package_id=%s path=%s",
            event_type,
            package_id,
            self._path,
        )
        if created and os.name != "nt":
            with contextlib.suppress(OSError):
                os.chmod(self._path, 0o600)

    def events(self) -> list[dict[str, Any]]:
        """Read every audit record back; a missing log yields an empty list."""
        if not self._path.is_file():
            return []
        records: list[dict[str, Any]] = []
        for line in self._path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                records.append(json.loads(line))
        logger.debug(
            "ContextAuditLog.events: read %d records from %s",
            len(records),
            self._path,
        )
        return records


__all__ = ["ContextAuditLog"]

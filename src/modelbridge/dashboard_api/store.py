"""Tenant-scoped persistence helpers for the dashboard API.

The dashboard API stores its resources in the same durable JSON storage
engine used by the rest of ModelBridge.  This module adds the conventions
the versioned API needs on top of :class:`StorageEngine`:

* every record carries a ``tenant_id`` (tenant isolation),
* stable ``id`` values and ``created_at`` / ``updated_at`` timestamps,
* tenant-scoped reads and writes that never return another tenant's data,
* an idempotency-key store for safe retries of write requests,
* an append-only dashboard event log used by the polling event contract.

No credentials or secret values are stored here.  Connection records keep a
non-secret ``credential_ref`` only.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from modelbridge.persistence.storage import StorageEngine


def now_iso() -> str:
    """Return the current UTC time as ISO-8601 with a ``Z`` suffix."""

    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_id(prefix: str = "") -> str:
    """Return a stable random identifier, optionally prefixed."""

    value = uuid4().hex
    return f"{prefix}{value}" if prefix else value


class DashboardStore:
    """Tenant-scoped collection access over :class:`StorageEngine`."""

    def __init__(self, engine: StorageEngine) -> None:
        self._engine = engine

    # -- Generic CRUD ---------------------------------------------------

    def create(
        self,
        collection: str,
        tenant_id: str,
        fields: dict[str, Any],
        *,
        record_id: str | None = None,
        id_prefix: str = "",
    ) -> dict[str, Any]:
        """Create a tenant-scoped record and return the stored value."""

        rid = record_id or make_id(id_prefix)
        timestamp = now_iso()
        record: dict[str, Any] = {
            "id": rid,
            "tenant_id": tenant_id,
            "created_at": timestamp,
            "updated_at": timestamp,
        }
        record.update(fields)
        # Tenant scope is authoritative: callers cannot override it.
        record["tenant_id"] = tenant_id
        record["id"] = rid
        self._engine.write_record(collection, rid, record)
        return dict(record)

    def get(self, collection: str, tenant_id: str, record_id: str) -> dict[str, Any] | None:
        """Return a record only when it belongs to ``tenant_id``."""

        record = self._engine.read_record(collection, record_id)
        if record is None:
            return None
        if record.get("tenant_id") != tenant_id:
            return None
        return record

    def list(self, collection: str, tenant_id: str) -> list[dict[str, Any]]:
        """Return all records for ``tenant_id`` (never cross-tenant)."""

        return [
            record
            for record in self._engine.list_records(collection)
            if record.get("tenant_id") == tenant_id
        ]

    def update(
        self,
        collection: str,
        tenant_id: str,
        record_id: str,
        fields: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Update a tenant-scoped record; return ``None`` when not found."""

        existing = self.get(collection, tenant_id, record_id)
        if existing is None:
            return None
        existing.update(fields)
        existing["id"] = record_id
        existing["tenant_id"] = tenant_id
        existing["updated_at"] = now_iso()
        self._engine.write_record(collection, record_id, existing)
        return dict(existing)

    def delete(self, collection: str, tenant_id: str, record_id: str) -> bool:
        """Delete a record only when it belongs to ``tenant_id``."""

        if self.get(collection, tenant_id, record_id) is None:
            return False
        return self._engine.delete_record(collection, record_id)

    def upsert(
        self,
        collection: str,
        tenant_id: str,
        record_id: str,
        fields: dict[str, Any],
    ) -> dict[str, Any]:
        """Create or replace a tenant-scoped record with a fixed ID."""

        existing = self.get(collection, tenant_id, record_id)
        if existing is None:
            return self.create(collection, tenant_id, fields, record_id=record_id)
        existing.update(fields)
        existing["id"] = record_id
        existing["tenant_id"] = tenant_id
        existing["updated_at"] = now_iso()
        self._engine.write_record(collection, record_id, existing)
        return dict(existing)

    # -- Idempotency ----------------------------------------------------

    @staticmethod
    def _idempotency_id(tenant_id: str, principal_id: str, key: str) -> str:
        digest = hashlib.sha256(f"{tenant_id}|{principal_id}|{key}".encode()).hexdigest()
        return f"idem_{digest}"

    def get_idempotent_response(
        self, tenant_id: str, principal_id: str, key: str
    ) -> dict[str, Any] | None:
        """Return a previously stored response record for an idempotency key."""

        record_id = self._idempotency_id(tenant_id, principal_id, key)
        record = self._engine.read_record("idempotency_keys", record_id)
        if record is None or record.get("tenant_id") != tenant_id:
            return None
        return record

    def store_idempotent_response(
        self,
        tenant_id: str,
        principal_id: str,
        key: str,
        request_fingerprint: str,
        status_code: int,
        response: dict[str, Any],
    ) -> None:
        """Persist the response for an idempotency key."""

        record_id = self._idempotency_id(tenant_id, principal_id, key)
        self._engine.write_record(
            "idempotency_keys",
            record_id,
            {
                "id": record_id,
                "tenant_id": tenant_id,
                "principal_id": principal_id,
                "key_hash": hashlib.sha256(key.encode()).hexdigest(),
                "request_fingerprint": request_fingerprint,
                "status_code": status_code,
                "response": response,
                "created_at": now_iso(),
                "updated_at": now_iso(),
            },
        )

    # -- Append-only event log -----------------------------------------

    def append_event(
        self,
        tenant_id: str,
        event_type: str,
        *,
        resource_type: str | None = None,
        resource_id: str | None = None,
        actor: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Append an event to the durable dashboard event log."""

        event = self.create(
            "dashboard_events",
            tenant_id,
            {
                "type": event_type,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "actor": actor,
                "payload": payload or {},
            },
            id_prefix="evt_",
        )
        return event


def request_fingerprint(method: str, path: str, body: Any) -> str:
    """Return a stable fingerprint for an idempotent request."""

    serialized = json.dumps(
        {"method": method, "path": path, "body": body},
        sort_keys=True,
        default=str,
        separators=(",", ":"),
    )
    return hashlib.sha256(serialized.encode()).hexdigest()

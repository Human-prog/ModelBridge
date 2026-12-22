"""Integration Execution Adapter (M4.3).

Bridges connector adapters to the CapabilityExecutionService gateway so
that all connector invocations flow through the single central execution
boundary: authorization, audit logging, and credential-safe redaction.

No second execution path is created -- connector capabilities are registered
as handlers on the existing gateway, preserving the architecture invariant
that every execution goes through CapabilityExecutionService.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from modelbridge.contracts.connector_v1 import ConnectorCapability
from modelbridge.execution.gateway import CapabilityExecutionService
from modelbridge.integration.connectors import (
    ConnectorAdapter,
    ConnectorNotFoundError,
    ConnectorRegistry,
    ConnectorUnreachableError,
)
from modelbridge.security.credentials import CredentialManager, CredentialNotManagedError


class IntegrationExecutionAdapter:
    """Adapt connector invocations to the gateway handler interface.

    Each instance wraps a ConnectorRegistry and optional CredentialManager.
    Call :meth:`register` to bind a connector capability to a gateway
    handler name; the gateway then routes execute_capability calls through
    this adapter, preserving auth, audit, and redaction guarantees.
    """

    def __init__(
        self,
        connector_registry: ConnectorRegistry,
        credential_manager: CredentialManager | None = None,
    ) -> None:
        self._connectors = connector_registry
        self._credentials = credential_manager
        self._invocation_log: list[InvocationRecord] = []
        self._max_log_entries: int = 1000

    # -- registration -------------------------------------------------------

    def register(
        self,
        gateway: CapabilityExecutionService,
        handler_name: str,
        connector_id: str,
        capability_id: str,
    ) -> None:
        """Bind a gateway handler name to a connector capability.

        After registration, ``gateway.execute_capability(handler_name, ...)``
        will resolve to this connector's capability through this adapter.
        """
        handler = self._create_handler(connector_id, capability_id)
        gateway.register_handler(handler_name, handler)

    def _create_handler(
        self,
        connector_id: str,
        capability_id: str,
    ) -> Callable[[dict[str, Any]], Any]:
        """Create a gateway handler for a specific connector capability."""

        def handler(input_data: dict[str, Any]) -> Any:
            return self._invoke(connector_id, capability_id, input_data)

        return handler

    # -- invocation ---------------------------------------------------------

    def _invoke(
        self,
        connector_id: str,
        capability_id: str,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        """Invoke a connector capability and return a serializable result."""
        adapter = self._connectors.get(connector_id)
        params_hash = (
            hashlib.sha256(str(sorted(params.items())).encode()).hexdigest()[:16] if params else ""
        )

        record = InvocationRecord(
            capability_id=capability_id,
            timestamp=datetime.now(UTC).isoformat(),
            ok=True,
            connector_id=connector_id or "",
            params_hash=params_hash,
        )

        if adapter is None:
            record.ok = False
            record.error = f"connector {connector_id!r} not registered"
            self._log_invocation(record)
            return _result_dict(
                False,
                capability_id,
                connector_id=connector_id,
                error=record.error,
            )

        capability = self._find_capability(adapter, capability_id)
        resolved_params = self._resolve_credentials(params, capability)

        try:
            result = adapter.invoke(capability_id, resolved_params)
        except ConnectorNotFoundError as exc:
            record.ok = False
            record.error = str(exc)
            self._log_invocation(record)
            return _result_dict(
                False,
                capability_id,
                connector_id=connector_id,
                error=record.error,
            )
        except ConnectorUnreachableError as exc:
            record.ok = False
            record.error = str(exc)
            self._log_invocation(record)
            return _result_dict(
                False,
                capability_id,
                connector_id=connector_id,
                error=record.error,
            )

        record.ok = True
        record.latency_ms = result.latency_ms if hasattr(result, "latency_ms") else None
        self._log_invocation(record)

        return {
            "ok": result.ok,
            "result": result.result,
            "error": result.error,
            "redacted": result.redacted,
            "latency_ms": result.latency_ms,
            "capability_id": result.capability_id,
            "connector_id": connector_id,
        }

    def _resolve_credentials(
        self,
        params: dict[str, Any],
        capability: ConnectorCapability | None,
    ) -> dict[str, Any]:
        """Resolve declared credential_ref references to actual secrets.

        The resolved secret is injected under a private key so the connector
        can use it without handling references itself. The secret is never
        logged or returned in results.
        """
        resolved = dict(params)
        if capability is None or not capability.credential_ref:
            return resolved
        if self._credentials is None:
            return resolved
        try:
            secret = self._credentials.get_credential(capability.credential_ref)
        except CredentialNotManagedError:
            return resolved  # connector will report missing credential
        resolved["_credential_secret"] = secret
        return resolved

    def _find_capability(
        self,
        adapter: ConnectorAdapter,
        capability_id: str,
    ) -> ConnectorCapability | None:
        for cap in adapter.list_capabilities():
            if cap.id == capability_id:
                return cap
        return None

    def _log_invocation(self, record: InvocationRecord) -> None:
        """Add an invocation record to the log, respecting size limit."""
        self._invocation_log.append(record)
        if len(self._invocation_log) > self._max_log_entries:
            # Remove oldest entries
            self._invocation_log = self._invocation_log[-self._max_log_entries :]

    def get_invocation_history(
        self,
        connector_id: str | None = None,
        capability_id: str | None = None,
        limit: int = 100,
    ) -> list[InvocationRecord]:
        """Get invocation history, optionally filtered by connector or capability."""
        records = self._invocation_log
        if connector_id:
            records = [r for r in records if r.connector_id == connector_id]
        if capability_id:
            records = [r for r in records if r.capability_id == capability_id]
        return records[-limit:]

    def get_error_history(
        self,
        connector_id: str | None = None,
        limit: int = 100,
    ) -> list[InvocationRecord]:
        """Get failed invocations only."""
        records = [r for r in self._invocation_log if not r.ok]
        if connector_id:
            records = [r for r in records if r.connector_id == connector_id]
        return records[-limit:]

    def clear_invocation_log(self) -> int:
        """Clear the invocation log and return count of removed records."""
        count = len(self._invocation_log)
        self._invocation_log.clear()
        return count


class InvocationRecord(BaseModel):
    """Record of a connector capability invocation for audit/error history.

    Stored in the adapter's invocation log so callers can inspect past
    calls, diagnose failures, and implement disconnect/revoke workflows.
    """

    model_config = ConfigDict(extra="forbid")

    capability_id: str = Field(description="Invoked capability identifier.")
    timestamp: str = Field(description="ISO-8601 invocation timestamp.")
    ok: bool = Field(description="Whether the call succeeded.")
    error: str | None = Field(default=None, description="Error message if not ok.")
    connector_id: str = Field(description="Connector that was invoked.")
    latency_ms: float | None = Field(default=None, description="Call latency in ms.")
    params_hash: str = Field(
        description="SHA-256 hash of the input params for audit purposes.",
    )


def _result_dict(
    ok: bool, capability_id: str, connector_id: str | None = None, **extra: Any
) -> dict[str, Any]:
    """Build a serializable connector call result dict."""
    return {
        "ok": ok,
        "capability_id": capability_id,
        "result": None,
        "error": None,
        "redacted": False,
        "latency_ms": None,
        **extra,
    }


__all__ = [
    "IntegrationExecutionAdapter",
    "InvocationRecord",
]

"""Native connector (Phase 3).

Bridges ModelBridge's own built-in capabilities -- the permission engine,
posture diagnostics, capability catalog, and connector registry -- into the
connector interface.  Type: ``ConnectorType.NATIVE``.

A native connector never makes network calls, never stores credentials, and
its capabilities are always locally verified.
"""

from __future__ import annotations

import time
from typing import Any, cast

from modelbridge.capability import catalog
from modelbridge.contracts.connector_v1 import (
    AuthScheme,
    CapabilityState,
    ConnectorCallResult,
    ConnectorCapability,
    ConnectorDescriptor,
    ConnectorHealth,
    ConnectorType,
)
from modelbridge.core.errors import ConnectorError
from modelbridge.integration.connectors import ConnectorAdapter, ConnectorRegistry
from modelbridge.permissions import (
    AuthorizationEngine,
    AuthorizationRequest,
    Scope,
    posture_diagnostics,
)


class NativeConnectorError(ConnectorError):
    """Native connector-specific errors."""


class NativeConnector(ConnectorAdapter):
    """Connector adapter that exposes ModelBridge built-ins as capabilities.

    Capabilities:

    * ``native.permission.check`` -- check whether an action is authorized
      by the permission engine
    * ``native.posture.diagnostics`` -- run read-only system posture
      diagnostics
    * ``native.connector.list`` -- list registered connectors and their
      health (requires an optional :class:`ConnectorRegistry`)
    * ``native.capability.search`` -- search the capability catalog by
      interface or name
    """

    connector_id: str = "native"
    display_name: str = "Native Connector"
    connector_type: ConnectorType = ConnectorType.NATIVE

    def __init__(
        self,
        authorization_engine: AuthorizationEngine | None = None,
        registry: ConnectorRegistry | None = None,
    ) -> None:
        self._auth = authorization_engine or AuthorizationEngine()
        self._registry = registry
        self._capabilities = self._build_capabilities()
        self._descriptor = self._build_descriptor()

    def _build_capabilities(self) -> list[ConnectorCapability]:
        return [
            ConnectorCapability.create(
                name="Permission check",
                interface="native.permission.check",
                description="Check whether an action is authorized by the permission engine.",
                scopes={Scope.READ},
                state=CapabilityState.SUPPORTED,
                metadata={"category": "security"},
            ),
            ConnectorCapability.create(
                name="Posture diagnostics",
                interface="native.posture.diagnostics",
                description="Run read-only system posture diagnostics.",
                scopes={Scope.READ},
                state=CapabilityState.SUPPORTED,
                metadata={"category": "security"},
            ),
            ConnectorCapability.create(
                name="List connectors",
                interface="native.connector.list",
                description="List all registered connectors and their health.",
                scopes={Scope.READ},
                state=CapabilityState.SUPPORTED,
                metadata={"category": "system"},
            ),
            ConnectorCapability.create(
                name="Capability search",
                interface="native.capability.search",
                description="Search the capability catalog by interface or name.",
                scopes={Scope.READ},
                state=CapabilityState.SUPPORTED,
                metadata={"category": "system"},
            ),
        ]

    def _build_descriptor(self) -> ConnectorDescriptor:
        return ConnectorDescriptor(
            id=self.connector_id,
            name=self.display_name,
            type=self.connector_type,
            auth_scheme=AuthScheme.NONE,
            capabilities=list(self._capabilities),
            state=CapabilityState.SUPPORTED,
            metadata={"category": "native"},
        )

    def discover(self) -> ConnectorDescriptor:
        return self._descriptor

    def health_check(self) -> ConnectorHealth:
        return ConnectorHealth(
            connector_id=self.connector_id,
            reachable=True,
            message="Native connector is always available (no external endpoint).",
        )

    def list_capabilities(self) -> list[ConnectorCapability]:
        return list(self._capabilities)

    def invoke(self, capability_id: str, params: dict[str, object]) -> ConnectorCallResult:
        start = time.perf_counter()
        try:
            if capability_id == "native.permission.check":
                result = self._invoke_permission_check(params)
            elif capability_id == "native.posture.diagnostics":
                result = self._invoke_posture_diagnostics(params)
            elif capability_id == "native.connector.list":
                result = self._invoke_connector_list(params)
            elif capability_id == "native.capability.search":
                result = self._invoke_capability_search(params)
            else:
                return ConnectorCallResult(
                    capability_id=capability_id,
                    ok=False,
                    error=f"Unknown capability: {capability_id}",
                )
            latency_ms = (time.perf_counter() - start) * 1000
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=True,
                result=result,
                latency_ms=latency_ms,
            )
        except Exception as exc:
            latency_ms = (time.perf_counter() - start) * 1000
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=str(exc),
                latency_ms=latency_ms,
            )

    def shutdown(self) -> None:
        """Native connector holds no persistent resources."""

    # -- capability implementations -----------------------------------------

    def _invoke_permission_check(self, params: dict[str, object]) -> dict[str, Any]:
        action = str(params.get("action", ""))
        scopes = {Scope(str(s)) for s in cast(list[object], params.get("scopes", []))}
        caller = str(params.get("caller", "sdk"))
        request = AuthorizationRequest(action=action, scopes=scopes, caller=caller)
        decision = self._auth.check_authorization(request)
        return {
            "action": action,
            "decision": decision.value,
            "scopes": [s.value for s in scopes],
        }

    def _invoke_posture_diagnostics(self, params: dict[str, object]) -> dict[str, Any]:
        return posture_diagnostics()

    def _invoke_connector_list(self, params: dict[str, object]) -> dict[str, Any]:
        entries = [dict(self.discover())]
        if self._registry is not None:
            import contextlib

            with contextlib.suppress(Exception):
                for conn in list(self._registry.all()):
                    entries.append(dict(conn.discover()))
        return {"connectors": entries}

    def _invoke_capability_search(self, params: dict[str, object]) -> dict[str, Any]:
        query = str(params.get("query", ""))
        interfaces = catalog.all_interfaces()
        if query:
            interfaces = [i for i in interfaces if query.lower() in i.lower()]
        return {"interfaces": interfaces, "query": query}

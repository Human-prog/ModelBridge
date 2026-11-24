"""BaseConnector SDK class (Phase 3).

External connector developers subclass :class:`BaseConnector` to build
connectors that integrate with ModelBridge's connector registry and
capability gateway.

Subclasses must set the three identifying class attributes
(``connector_id``, ``display_name``, ``connector_type``) and implement
``discover``, ``health_check``, ``list_capabilities``, and ``invoke``.
"""

from __future__ import annotations

from typing import Any

from modelbridge.contracts.connector_v1 import (
    AuthScheme,
    CapabilityState,
    ConnectorCallResult,
    ConnectorCapability,
    ConnectorDescriptor,
    ConnectorHealth,
    ConnectorType,
)
from modelbridge.integration.connectors import ConnectorAdapter


class BaseConnector(ConnectorAdapter):
    """Base class for SDK-built connector adapters.

    Attributes:
        connector_id: Stable identifier for this connector.
        display_name: Human-readable name.
        connector_type: One of ``ConnectorType.NATIVE``, ``ConnectorType.REST``,
            or ``ConnectorType.PLUGIN``.
    """

    connector_id: str = ""
    display_name: str = ""
    connector_type: ConnectorType = ConnectorType.PLUGIN

    def __init__(self, *, auth_scheme: AuthScheme = AuthScheme.NONE) -> None:
        self._auth_scheme = auth_scheme
        self._descriptor: ConnectorDescriptor | None = None
        self._capabilities: list[ConnectorCapability] = []

    def add_capability(
        self,
        *,
        name: str,
        interface: str,
        description: str = "",
        state: CapabilityState = CapabilityState.UNKNOWN,
        credential_ref: str | None = None,
        input_schema: dict[str, Any] | None = None,
        output_schema: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ConnectorCapability:
        """Declare a capability offered by this connector."""
        cap = ConnectorCapability.create(
            name=name,
            interface=interface,
            description=description,
            state=state,
            credential_ref=credential_ref,
            input_schema=input_schema,
            output_schema=output_schema,
            metadata=metadata or {},
        )
        self._capabilities.append(cap)
        return cap

    def discover(self) -> ConnectorDescriptor:
        if self._descriptor is None:
            self._descriptor = ConnectorDescriptor(
                id=self.connector_id,
                name=self.display_name,
                type=self.connector_type,
                auth_scheme=self._auth_scheme,
                capabilities=list(self._capabilities),
                state=(
                    CapabilityState.SUPPORTED
                    if self._capabilities
                    else CapabilityState.PARTIAL
                ),
            )
        return self._descriptor

    def health_check(self) -> ConnectorHealth:
        """Default health check: reports reachable=True.  Override for real checks."""
        return ConnectorHealth(
            connector_id=self.connector_id,
            reachable=True,
            message=(
                "BaseConnector health check not overridden; assuming reachable."
            ),
        )

    def list_capabilities(self) -> list[ConnectorCapability]:
        return list(self._capabilities)

    def invoke(self, capability_id: str, params: dict[str, object]) -> ConnectorCallResult:
        """Default invoke: raises NotImplementedError.  Subclasses must override."""
        raise NotImplementedError(
            f"Connector {self.connector_id!r} does not implement invoke"
        )

    def shutdown(self) -> None:
        """Release resources (default: no-op)."""

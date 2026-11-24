"""Connector registry and base adapter (Phase 1).

Connectors invert the integration direction: instead of clients consuming
ModelBridge, ModelBridge connects *to* external services.  Connectors are
registered like provider/platform adapters and advertise capabilities through
the common internal capability interface.

Failure policy
--------------
Expected, well-defined outcomes are returned as contract data: an unreachable
endpoint yields ``ConnectorHealth(reachable=False)`` rather than an exception.
Genuinely unexpected internal failures raise :class:`ModelBridgeError`
subclasses.

Safety rules for implementations
--------------------------------
* Never store raw credentials; use ``credential_ref`` references only.
* Capability invocation results are filtered through the gateway's redaction
  policy before being returned to callers.
* Network calls are never implicit; a connector must be explicitly enabled
  and its health verified before capabilities are invoked.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from modelbridge.contracts.connector_v1 import (
    AuthScheme,
    ConnectorCallResult,
    ConnectorCapability,
    ConnectorDescriptor,
    ConnectorHealth,
    ConnectorManifest,
    ConnectorType,
)
from modelbridge.core.errors import ModelBridgeError


class ConnectorError(ModelBridgeError):
    """Base class for connector failures."""


class ConnectorNotFoundError(ConnectorError):
    """No connector is registered under the requested identifier."""


class DuplicateConnectorError(ConnectorError):
    """A connector with the same identifier is already registered."""


class ConnectorUnreachableError(ConnectorError):
    """The connector endpoint could not be reached."""


@runtime_checkable
class ConnectorAdapter(Protocol):
    """Structural interface every connector adapter implements.

    The three identifying attributes are declared here so adapters can be
    checked structurally; implementations define them as class attributes.
    """

    connector_id: str
    """Stable identifier, for example ``"github-rest"``."""
    display_name: str
    """Human-readable name for CLI/SDK display."""
    connector_type: ConnectorType
    """Coarse classification used by the capability gateway."""

    def discover(self) -> ConnectorDescriptor:
        """Return the connector's identity card under its current configuration.

        Discovery is read-only and must not require credentials beyond what
        the caller explicitly provided.
        """
        ...

    def health_check(self) -> ConnectorHealth:
        """Probe endpoint reachability and report the outcome as data.

        This method must not raise for ordinary failures (unreachable server,
        timeout); those are health statuses, not exceptions.
        """
        ...

    def list_capabilities(self) -> list[ConnectorCapability]:
        """Return the capabilities this connector currently advertises.

        The returned list may be empty.  Capabilities not positively known
        must be reported as ``CapabilityState.UNKNOWN``.
        """
        ...

    def invoke(
        self,
        capability_id: str,
        params: dict[str, object],
    ) -> ConnectorCallResult:
        """Invoke a connector capability with the given parameters.

        Raises:
            ConnectorNotFoundError: if the capability is not known.
            ConnectorUnreachableError: if the endpoint cannot be reached.
        """
        ...

    def shutdown(self) -> None:
        """Release any resources held by the connector (sessions, clients)."""


class ConnectorRegistry:
    """Registry of connector adapters.

    Analogous to ``ProviderRegistry`` and ``PlatformRegistry``: connectors
    register under stable identifiers, and the capability gateway resolves
    requests to concrete connector capabilities through this registry.
    """

    def __init__(self) -> None:
        self._connectors: dict[str, ConnectorAdapter] = {}
        self._manifests: dict[str, ConnectorManifest] = {}
        self._descriptors: dict[str, ConnectorDescriptor] = {}
        self._health: dict[str, ConnectorHealth] = {}

    # -- registration -------------------------------------------------------

    def register(self, adapter: ConnectorAdapter) -> None:
        """Register a connector adapter.

        Raises:
            DuplicateConnectorError: if an adapter with the same id exists.
        """
        cid = adapter.connector_id
        if cid in self._connectors:
            raise DuplicateConnectorError(cid)
        descriptor = adapter.discover()
        self._connectors[cid] = adapter
        self._descriptors[cid] = descriptor
        self._health[cid] = adapter.health_check()

    def register_manifest(self, manifest: ConnectorManifest) -> None:
        """Register a declarative connector manifest.

        Manifests are resolved to concrete adapters by the SDK-facing
        integration layer; this stores the declaration for later activation.
        """
        self._manifests[manifest.id] = manifest

    # -- lookup -------------------------------------------------------------

    def get(self, connector_id: str) -> ConnectorAdapter | None:
        """Get a connector adapter by ID."""
        return self._connectors.get(connector_id)

    def descriptor(self, connector_id: str) -> ConnectorDescriptor | None:
        """Get a connector's identity card by ID."""
        return self._descriptors.get(connector_id)

    def health(self, connector_id: str) -> ConnectorHealth | None:
        """Get a connector's last-known health by ID."""
        return self._health.get(connector_id)

    def all(self) -> list[ConnectorAdapter]:
        """Return all registered connector adapters."""
        return list(self._connectors.values())

    def all_descriptors(self) -> list[ConnectorDescriptor]:
        """Return all connector identity cards."""
        return list(self._descriptors.values())

    def all_manifests(self) -> list[ConnectorManifest]:
        """Return all registered manifests."""
        return list(self._manifests.values())

    def to_dict(self) -> dict[str, Any]:
        """Serialize all connectors to a dict."""
        return {
            cid: descriptor.model_dump()
            for cid, descriptor in self._descriptors.items()
        }

    # -- capability resolution ----------------------------------------------

    def find_capability(
        self,
        interface: str,
    ) -> list[tuple[str, ConnectorCapability]]:
        """Find all (connector_id, capability) pairs exposing an interface.

        Returns matches across all registered connectors, ordered by
        registration order.  The capability gateway selects among candidates
        using policy and preference.
        """
        matches: list[tuple[str, ConnectorCapability]] = []
        for cid, adapter in self._connectors.items():
            for cap in adapter.list_capabilities():
                if cap.interface == interface:
                    matches.append((cid, cap))
        return matches

    def refresh_health(self, connector_id: str) -> ConnectorHealth | None:
        """Re-run a connector's health check and store the result."""
        adapter = self._connectors.get(connector_id)
        if adapter is None:
            return None
        health = adapter.health_check()
        self._health[connector_id] = health
        return health

    def shutdown_all(self) -> None:
        """Shut down all registered connectors."""
        for adapter in self._connectors.values():
            try:
                adapter.shutdown()
            except Exception:
                # Best-effort shutdown; never raise during teardown.
                pass


__all__ = [
    "ConnectorAdapter",
    "ConnectorRegistry",
    "ConnectorError",
    "ConnectorNotFoundError",
    "DuplicateConnectorError",
    "ConnectorUnreachableError",
]

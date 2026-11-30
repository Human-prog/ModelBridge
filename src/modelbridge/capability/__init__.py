"""Capability catalog (Phase 1).

The capability catalog is the common internal capability interface that
connectors advertise against.  Built-in capabilities (native connectors)
are registered here, and external connectors add their capabilities through
the connector registry.

Capabilities are versioned, schema-constrained, and policy-addressable so
the capability gateway can resolve, authorize, and audit every invocation.
"""

from __future__ import annotations

from typing import Any, Self
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from modelbridge.contracts.connector_v1 import CapabilityState
from modelbridge.permissions import Scope


class BuiltinCapability(BaseModel):
    """A built-in (native) capability provided by ModelBridge itself.

    Built-in capabilities are the fallback when no external connector
    can serve a requested interface.  Examples: ``model.list`` (local
    model discovery), ``connector.list`` (registered connectors),
    ``permission.check`` (authorization check).
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=lambda: f"builtin-{uuid4().hex[:12]}")
    name: str = Field(description="Human-readable capability name.")
    interface: str = Field(
        description="Common internal interface name, e.g. ``chat.completion``.",
    )
    description: str = Field(default="")
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    state: CapabilityState = Field(default=CapabilityState.SUPPORTED)
    scopes: set[Scope] = Field(default_factory=set)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def create(
        cls,
        name: str,
        interface: str,
        *,
        description: str = "",
        scopes: set[Scope] | None = None,
        input_schema: dict[str, Any] | None = None,
        output_schema: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Self:
        return cls(
            name=name,
            interface=interface,
            description=description,
            scopes=scopes if scopes is not None else set(),
            input_schema=input_schema or {},
            output_schema=output_schema or {},
            metadata=metadata or {},
        )


class CapabilityCatalog:
    """Catalog of built-in and connector-provided capabilities.

    The catalog is the single source of truth for what ModelBridge can do.
    Built-in capabilities are registered at startup; connector capabilities
    are added when connectors are discovered.
    """

    def __init__(self) -> None:
        self._builtins: dict[str, BuiltinCapability] = {}
        self._connectors: dict[str, list[tuple[str, object]]] = {}
        # interface -> list of (connector_id, capability) or builtin id
        self._index: dict[str, list[tuple[str, str]]] = {}
        # (source_type, source_id, capability_id) -> interface
        self._register_builtins()

    # -- built-ins ----------------------------------------------------------

    def _register_builtins(self) -> None:
        builtins = [
            BuiltinCapability.create(
                name="List registered connectors",
                interface="connector.list",
                description="List all registered connectors and their health.",
                scopes={Scope.READ},
                metadata={"category": "system"},
            ),
            BuiltinCapability.create(
                name="Connector health check",
                interface="connector.health",
                description="Probe a connector's reachability.",
                scopes={Scope.READ, Scope.NETWORK},
                metadata={"category": "system"},
            ),
            BuiltinCapability.create(
                name="Capability search",
                interface="capability.search",
                description="Search capabilities by interface or name.",
                scopes={Scope.READ},
                metadata={"category": "system"},
            ),
            BuiltinCapability.create(
                name="Permission check",
                interface="permission.check",
                description="Check whether a capability is authorized for a principal.",
                scopes={Scope.READ},
                metadata={"category": "security"},
            ),
        ]
        for cap in builtins:
            self.register_builtin(cap)

    def register_builtin(self, capability: BuiltinCapability) -> None:
        """Register a built-in capability."""
        self._builtins[capability.id] = capability
        self._index.setdefault(capability.interface, []).append(("builtin", capability.id))

    def register_connector_capability(
        self,
        connector_id: str,
        capability: tuple[str, object],
    ) -> None:
        """Register a capability advertised by a connector."""
        self._connectors.setdefault(connector_id, []).append(capability)
        interface = getattr(capability, "interface", None)
        if interface:
            self._index.setdefault(interface, []).append(("connector", connector_id))

    # -- lookup -------------------------------------------------------------

    def find(self, interface: str) -> list[tuple[str, str]]:
        """Find all (source_type, source_id) pairs exposing an interface.

        source_type is ``"builtin"`` or ``"connector"``.
        """
        return list(self._index.get(interface, []))

    def get_builtin(self, capability_id: str) -> BuiltinCapability | None:
        """Get a built-in capability by ID."""
        return self._builtins.get(capability_id)

    def all_builtins(self) -> list[BuiltinCapability]:
        """Return all built-in capabilities."""
        return list(self._builtins.values())

    def all_interfaces(self) -> list[str]:
        """Return all known capability interfaces."""
        return sorted(self._index.keys())

    def has_interface(self, interface: str) -> bool:
        """Check whether any source provides an interface."""
        return interface in self._index and len(self._index[interface]) > 0


# Singleton catalog instance used by the gateway and SDK.
catalog = CapabilityCatalog()

__all__ = ["BuiltinCapability", "CapabilityCatalog", "catalog"]

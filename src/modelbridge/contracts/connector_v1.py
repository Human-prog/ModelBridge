"""Connector and capability contracts (Phase 1).

These are versioned, externally serialized contracts shared by core,
adapters, the gateway, and the SDK. Incompatible changes create a new
module and a migration decision document rather than mutating an existing one.

Schemas live here so every component that needs to reason about connectors,
capabilities, or integrations imports from a single source of truth.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Self
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from modelbridge.permissions import Scope


class ConnectorType(StrEnum):
    """Coarse classification of how a connector reaches an external service."""

    REST = "rest"  # REST/JSON API connector
    GRAPHQL = "graphql"  # GraphQL connector
    OPENAPI = "openapi"  # OpenAPI-spec-driven connector
    MCP = "mcp"  # Model Context Protocol client connector
    NATIVE = "native"  # Native implementation (built into ModelBridge)
    PLUGIN = "plugin"  # Dynamically loaded plugin connector


class CapabilityState(StrEnum):
    """Verification state of a claimed capability."""

    SUPPORTED = "supported"  # Verified end-to-end
    PARTIAL = "partial"  # Supports a subset of the declared interface
    UNKNOWN = "unknown"  # Not verified / not yet tested
    UNSUPPORTED = "unsupported"  # Explicitly not supported


class AuthScheme(StrEnum):
    """Authentication schemes supported by connectors."""

    NONE = "none"  # No authentication required (loopback only)
    API_KEY = "api_key"  # Static API key / bearer token
    OAUTH2 = "oauth2"  # OAuth2 client credentials / authorization code
    KEYRING = "keyring"  # OS keyring-stored secret
    CREDENTIAL_REF = "credential_ref"  # Reference to ModelBridge credential vault


class ConnectorCapability(BaseModel):
    """A single capability offered by a connector.

    Capabilities are the atom of the internal capability interface: every
    connector advertises what it can do, and the capability gateway resolves
    requests to concrete capability implementations.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(
        default_factory=lambda: f"cap-{uuid4().hex[:12]}",
        description="Stable capability identifier within the connector.",
    )
    name: str = Field(description="Human-readable capability name.")
    description: str = Field(default="", description="Capability description.")
    interface: str = Field(
        description="Common internal interface name, e.g. ``chat.completion``, ``model.list``.",
    )
    input_schema: dict[str, Any] = Field(
        default_factory=dict,
        description="JSON Schema describing the capability's input parameters.",
    )
    output_schema: dict[str, Any] = Field(
        default_factory=dict,
        description="JSON Schema describing the capability's output.",
    )
    state: CapabilityState = Field(
        default=CapabilityState.UNKNOWN,
        description="Verification state of this capability.",
    )
    credential_ref: str | None = Field(
        default=None,
        description="Credential reference required to invoke this capability.",
    )
    scopes: set[Scope] = Field(
        default_factory=set,
        description="Authorization scopes required to invoke this capability.",
    )
    task_scope: set[str] = Field(
        default_factory=set,
        description="Task IDs that this capability applies to. Empty set means all tasks.",
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Connector-specific metadata (endpoint, version, limits).",
    )

    @classmethod
    def create(
        cls,
        name: str,
        interface: str,
        *,
        description: str = "",
        state: CapabilityState = CapabilityState.UNKNOWN,
        credential_ref: str | None = None,
        scopes: set[Scope] | None = None,
        task_scope: set[str] | None = None,
        input_schema: dict[str, Any] | None = None,
        output_schema: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Self:
        return cls(
            name=name,
            interface=interface,
            description=description,
            state=state,
            credential_ref=credential_ref,
            scopes=scopes if scopes is not None else set(),
            task_scope=task_scope if task_scope is not None else set(),
            input_schema=input_schema or {},
            output_schema=output_schema or {},
            metadata=metadata or {},
        )


class ConnectorDescriptor(BaseModel):
    """Identity card of a connector.

    Analogous to ``ProviderDescriptor`` and ``PlatformDescriptor``:
    the connector's stable identifier, type, capabilities, and current
    connectivity state.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Stable connector identifier, e.g. ``github-rest``.")
    name: str = Field(description="Human-readable connector name.")
    type: ConnectorType = Field(description="Connector type classification.")
    version: str = Field(default="1.0.0", description="Connector implementation version.")
    state: CapabilityState = Field(
        default=CapabilityState.UNKNOWN,
        description="Overall connector verification state.",
    )
    capabilities: list[ConnectorCapability] = Field(
        default_factory=list,
        description="Capabilities this connector advertises.",
    )
    auth_scheme: AuthScheme = Field(
        default=AuthScheme.NONE,
        description="Authentication scheme required.",
    )
    base_url: str | None = Field(
        default=None,
        description="Endpoint base URL for network connectors.",
    )
    credential_ref: str | None = Field(
        default=None,
        description="Credential reference for connector-level auth.",
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Connector-specific metadata.",
    )
    verified_at: str | None = Field(
        default=None,
        description="Timestamp of last successful end-to-end verification.",
    )


class ConnectorManifest(BaseModel):
    """A connector manifest: declarative registration of an external service.

    Manifests are the SDK-facing registration format: a user or system
    describes what service to connect to, and ModelBridge resolves it to a
    concrete connector adapter.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(
        default_factory=lambda: f"conn-{uuid4().hex[:12]}",
        description="Stable manifest identifier.",
    )
    name: str = Field(description="Human-readable service name.")
    type: ConnectorType = Field(description="Connector type to instantiate.")
    base_url: str | None = Field(
        default=None,
        description="Endpoint base URL (REST/GraphQL/OpenAPI/MCP).",
    )
    auth_scheme: AuthScheme = Field(
        default=AuthScheme.NONE,
        description="Authentication scheme.",
    )
    credential_ref: str | None = Field(
        default=None,
        description="Credential reference for authentication.",
    )
    capabilities: list[ConnectorCapability] = Field(
        default_factory=list,
        description="Capabilities this connector should advertise.",
    )
    enabled: bool = Field(
        default=True,
        description="Whether the connector is enabled.",
    )
    project_access: set[str] = Field(
        default_factory=set,
        description="Projects that can access this connector. Empty set means all projects.",
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Manifest-specific metadata.",
    )
    created_at: str = Field(
        default_factory=lambda: datetime.now(UTC).isoformat(),
        description="Manifest creation timestamp.",
    )


class ConnectorHealth(BaseModel):
    """Connector health probe result (data, never an exception for expected failures)."""

    model_config = ConfigDict(extra="forbid")

    connector_id: str = Field(description="Connector being probed.")
    reachable: bool = Field(description="Whether the endpoint is reachable.")
    latency_ms: float | None = Field(default=None, description="Probe latency in milliseconds.")
    message: str = Field(default="", description="Human-readable health detail (redacted).")
    checked_at: str = Field(
        default_factory=lambda: datetime.now(UTC).isoformat(),
        description="Timestamp of the health check.",
    )


class ConnectorCallResult(BaseModel):
    """Result of invoking a connector capability."""

    model_config = ConfigDict(extra="forbid")

    capability_id: str = Field(description="Invoked capability identifier.")
    ok: bool = Field(description="Whether the call succeeded.")
    result: Any = Field(default=None, description="Capability result data (if ok).")
    error: str | None = Field(default=None, description="Error message (if not ok).")
    redacted: bool = Field(
        default=False,
        description="Whether the result was redacted by policy.",
    )
    latency_ms: float | None = Field(default=None, description="Call latency in milliseconds.")


__all__ = [
    "AuthScheme",
    "CapabilityState",
    "ConnectorCallResult",
    "ConnectorCapability",
    "ConnectorDescriptor",
    "ConnectorHealth",
    "ConnectorManifest",
    "ConnectorType",
]

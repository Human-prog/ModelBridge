"""Agent adapter contract, schema version 1.

An *agent* is an external AI runtime or framework that can register with
ModelBridge, advertise capabilities, receive context packages, and report
execution results.  Agent adapters implement
:class:`modelbridge.agents.base.AgentAdapter` and exchange only the data
structures defined here.

Design rules encoded by this contract:

* Agent identifiers are opaque strings assigned at registration time.
* Capability support is declared by the agent and verified by ModelBridge;
  ``UNKNOWN`` must be used whenever support has not been positively
  established.  ModelBridge never assumes an agent feature.
* Credential values never appear in any structure in this module.  Endpoints
  carry non-secret metadata only; secrets are referenced by ID.
* Context formats are declared, not inferred: an agent lists the context
  representations it can consume and produce.

Versioning policy: every externally serialized contract declares
``schema_version``.  Incompatible changes require a new module
(``..._v2``) and an entry in ``docs/decisions``.  See
``contracts/README.md``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION: Literal[1] = 1


class _ContractModel(BaseModel):
    """Shared base for serialized data: immutable and strict about extra fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class AgentFramework(StrEnum):
    """Coarse classification of an agent's runtime/framework."""

    HERMES = "hermes"
    OPENCODE = "opencode"
    OPENCLAW = "openclaw"
    GENERIC_HTTP = "generic_http"
    MCP = "mcp"
    CUSTOM = "custom"


class AgentHealthStatus(StrEnum):
    """Outcome of an agent health check."""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    OFFLINE = "offline"
    UNKNOWN = "unknown"
    NOT_CONFIGURED = "not_configured"


class ContextFormat(StrEnum):
    """Context representations an agent can consume or produce."""

    CANONICAL = "canonical"  # ModelBridge canonical context package
    HERMES_TRANSFER = "hermes_transfer"  # Hermes transfer format
    OPENCODE_SESSION = "opencode_session"  # OpenCode session context
    RAW_TEXT = "raw_text"  # Plain text
    STRUCTURED_JSON = "structured_json"  # Arbitrary JSON


class CapabilityState(StrEnum):
    """Verification state of a declared capability."""

    SUPPORTED = "supported"
    PARTIAL = "partial"
    UNKNOWN = "unknown"
    UNSUPPORTED = "unsupported"


class AgentCapability(_ContractModel):
    """A single capability declared by an agent."""

    name: str = Field(min_length=1, max_length=128, description="Capability name.")
    state: CapabilityState = Field(
        default=CapabilityState.UNKNOWN,
        description="Verification state of this capability.",
    )
    description: str = Field(default="", max_length=512, description="Human-readable description.")


class AgentDescriptor(_ContractModel):
    """Static description of a registered agent."""

    agent_id: str = Field(min_length=1, max_length=128, description="Opaque agent identifier.")
    name: str = Field(min_length=1, max_length=256, description="Human-readable agent name.")
    framework: AgentFramework = Field(description="Agent framework/runtime.")
    version: str = Field(default="", max_length=64, description="Agent version string.")
    endpoint: str = Field(
        default="", max_length=512, description="Agent endpoint URL (non-secret)."
    )
    runtime: str = Field(
        default="", max_length=128, description="Runtime environment (e.g. 'python', 'node')."
    )
    model: str = Field(
        default="", max_length=256, description="Model the agent uses (verbatim identifier)."
    )
    capabilities: list[AgentCapability] = Field(
        default_factory=list, description="Declared capabilities."
    )
    supported_context_formats: list[ContextFormat] = Field(
        default_factory=list, description="Context formats the agent can consume."
    )
    produced_context_formats: list[ContextFormat] = Field(
        default_factory=list, description="Context formats the agent can produce."
    )
    available_tools: list[str] = Field(
        default_factory=list, description="Tool names available to the agent."
    )
    permission_scope: str = Field(
        default="", max_length=256, description="Permission scope identifier."
    )
    schema_version: Literal[1] = SCHEMA_VERSION


class AgentHealth(_ContractModel):
    """Result of an agent health check."""

    agent_id: str = Field(min_length=1, max_length=128)
    status: AgentHealthStatus = Field(default=AgentHealthStatus.UNKNOWN)
    last_activity: datetime | None = Field(default=None)
    error: str | None = Field(default=None, max_length=512)
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AgentRegistration(_ContractModel):
    """Payload for registering an agent with ModelBridge."""

    name: str = Field(min_length=1, max_length=256)
    framework: AgentFramework
    version: str = Field(default="", max_length=64)
    endpoint: str = Field(default="", max_length=512)
    runtime: str = Field(default="", max_length=128)
    model: str = Field(default="", max_length=256)
    capabilities: list[AgentCapability] = Field(default_factory=list)
    supported_context_formats: list[ContextFormat] = Field(default_factory=list)
    produced_context_formats: list[ContextFormat] = Field(default_factory=list)
    available_tools: list[str] = Field(default_factory=list)
    permission_scope: str = Field(default="", max_length=256)
    credential_ref: str | None = Field(
        default=None, max_length=256, description="Opaque credential reference (never a value)."
    )


class AgentCommunicationMessage(_ContractModel):
    """A message exchanged between ModelBridge and an agent."""

    message_id: str = Field(default_factory=lambda: f"msg-{uuid4().hex[:12]}")
    agent_id: str = Field(min_length=1, max_length=128)
    direction: Literal["inbound", "outbound"] = Field(description="Message direction.")
    payload_type: str = Field(
        min_length=1, max_length=64, description="Type of payload (task, context, status, etc.)."
    )
    payload: dict[str, Any] = Field(default_factory=dict, description="Message payload.")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


__all__ = [
    "SCHEMA_VERSION",
    "AgentCapability",
    "AgentCommunicationMessage",
    "AgentDescriptor",
    "AgentFramework",
    "AgentHealth",
    "AgentHealthStatus",
    "AgentRegistration",
    "CapabilityState",
    "ContextFormat",
]

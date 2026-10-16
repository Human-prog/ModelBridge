"""Provider adapter contract, schema version 1.

A *provider* is a source of models: a local server (for example Ollama), a
hosted API, or a generic OpenAI-compatible endpoint.  Provider adapters
implement :class:`modelbridge.providers.base.ProviderAdapter` and exchange only
the data structures defined here.

Design rules encoded by this contract:

* Model identifiers are returned exactly as the provider reports them.
* Capability support is tri-state; ``UNKNOWN`` must be used whenever support has
  not been positively established.  ModelBridge never assumes a model feature.
* Credential values never appear in any structure in this module.  Endpoints
  carry non-secret metadata only; secrets are referenced by ID from profiles.

Versioning policy: every externally serialized contract declares
``schema_version``.  Incompatible changes require a new module (``..._v2``) and
an entry in ``docs/decisions``.  See ``contracts/README.md``.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

SCHEMA_VERSION: Literal[1] = 1


class _ContractModel(BaseModel):
    """Shared base for serialized data: immutable and strict about extra fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class ProviderType(StrEnum):
    """Coarse classification used by the compatibility engine."""

    LOCAL_SERVER = "local_server"
    OPENAI_COMPATIBLE = "openai_compatible"
    HOSTED_API = "hosted_api"


class HealthStatus(StrEnum):
    """Outcome of a provider health check."""

    REACHABLE = "reachable"
    UNREACHABLE = "unreachable"
    TIMEOUT = "timeout"
    AUTH_FAILED = "auth_failed"
    MISCONFIGURED = "misconfigured"
    UNKNOWN = "unknown"


class ModelCapability(StrEnum):
    """Protocol-level model features.

    Capabilities are deliberately coarse.  A capability describes what the
    provider protocol exposes, not a quality judgement about the model.
    """

    STREAMING = "streaming"
    TOOL_CALLING = "tool_calling"
    STRUCTURED_OUTPUT = "structured_output"
    VISION = "vision"


class CapabilityState(StrEnum):
    """Tri-state capability support; absence of knowledge is ``UNKNOWN``."""

    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"


class EndpointConfig(_ContractModel):
    """Non-secret connection metadata for a provider endpoint.

    Credentials never live here.  A connection profile references a credential
    by ID (``credential_ref``) when the provider requires one.
    """

    base_url: str = Field(min_length=1, max_length=2048)
    timeout_seconds: float = Field(default=10.0, gt=0, le=600)
    tls_verify: bool = True
    schema_version: Literal[1] = SCHEMA_VERSION

    @field_validator("base_url")
    @classmethod
    def _validate_base_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"}:
            raise ValueError("base_url must use the http or https scheme")
        if not parsed.hostname:
            raise ValueError("base_url must include a host")
        if parsed.username or parsed.password:
            raise ValueError(
                "base_url must not embed credentials; use a credential reference instead"
            )
        if parsed.fragment:
            raise ValueError("base_url must not contain a fragment")
        return value.rstrip("/")


class ModelCapabilities(_ContractModel):
    """Capability states reported for a single model.

    Unknown or unlisted capabilities resolve to :attr:`CapabilityState.UNKNOWN`
    through :meth:`state_of`; callers must handle that explicitly.
    """

    capabilities: dict[ModelCapability, CapabilityState] = Field(default_factory=dict)
    schema_version: Literal[1] = SCHEMA_VERSION

    def state_of(self, capability: ModelCapability) -> CapabilityState:
        """Return the reported state, defaulting to ``UNKNOWN`` when unlisted."""
        return self.capabilities.get(capability, CapabilityState.UNKNOWN)


class ModelDescriptor(_ContractModel):
    """A model as reported by a provider.

    ``model_id`` is stored exactly as the provider returns it, with no
    normalisation, and must be passed back to the provider unmodified.
    """

    model_id: str = Field(min_length=1, max_length=256)
    provider_id: str = Field(min_length=1, max_length=128)
    display_name: str | None = Field(default=None, max_length=256)
    size_bytes: int | None = Field(default=None, ge=0)
    digest: str | None = Field(default=None, max_length=256)
    modified_at: datetime | None = None
    capabilities: ModelCapabilities = Field(default_factory=ModelCapabilities)
    attributes: dict[str, str] = Field(default_factory=dict)
    """Provider-specific, non-secret, display-only metadata (for example
    parameter size or quantisation level).  Never authority for behaviour."""
    schema_version: Literal[1] = SCHEMA_VERSION

    @field_validator("model_id")
    @classmethod
    def _validate_model_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("model_id must not be blank")
        return value


class ProviderDescriptor(_ContractModel):
    """Identity card of a provider adapter instance under its current endpoint."""

    provider_id: str = Field(min_length=1, max_length=128)
    display_name: str = Field(min_length=1, max_length=256)
    provider_type: ProviderType
    endpoint: EndpointConfig
    credential_required: bool = False
    """True when the provider cannot serve models without a credential
    reference; the compatibility engine treats a missing reference as a
    misconfiguration."""
    limitations: tuple[str, ...] = ()
    """Known, documented limitations (for example: no structured output for
    locally installed models).  Non-blocking by themselves."""
    schema_version: Literal[1] = SCHEMA_VERSION


class ProviderHealth(_ContractModel):
    """Result of a provider health check.

    ``message`` carries human-readable context and must already be redacted by
    the adapter (see :mod:`modelbridge.security.redaction`).
    """

    status: HealthStatus
    checked_at: datetime
    latency_ms: float | None = Field(default=None, ge=0)
    message: str | None = Field(default=None, max_length=2048)
    schema_version: Literal[1] = SCHEMA_VERSION

    @property
    def is_reachable(self) -> bool:
        return self.status is HealthStatus.REACHABLE

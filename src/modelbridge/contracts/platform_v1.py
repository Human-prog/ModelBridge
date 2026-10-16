"""Platform adapter contract, schema version 1.

A *platform* is a destination that consumes models: a coding environment such as
OpenCode, OpenClaw or Cursor.  Platform adapters implement
:class:`modelbridge.platforms.base.PlatformAdapter`.

Design rules encoded by this contract:

* Capability detection, never assumption.  A platform declares which provider
  types and model capabilities it accepts; anything not positively declared is
  treated as unsupported or unknown by the compatibility engine.
* Configuration operations distinguish read-only inspection from file
  modification, and every planned modification declares the paths it touches.
* Existing, unrelated configuration is preserved by policy; see
  ``docs/security/CONFIGURATION_CHANGE_POLICY.md``.

Versioning policy: see ``contracts/README.md``.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from modelbridge.contracts.provider_v1 import (
    CapabilityState,
    ModelCapability,
    ProviderType,
)

SCHEMA_VERSION: Literal[1] = 1


class _ContractModel(BaseModel):
    """Shared base for serialized data: immutable and strict about extra fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class DetectionStatus(StrEnum):
    """Outcome of platform installation/configuration detection."""

    DETECTED = "detected"
    NOT_INSTALLED = "not_installed"
    CONFIG_MISSING = "config_missing"
    UNSUPPORTED_ENVIRONMENT = "unsupported_environment"
    DETECTION_FAILED = "detection_failed"
    UNKNOWN = "unknown"


class ConfigurationMechanism(StrEnum):
    """How the platform stores provider/model configuration."""

    JSON_FILE = "json_file"
    YAML_FILE = "yaml_file"
    TOML_FILE = "toml_file"
    ENVIRONMENT_ONLY = "environment_only"
    MANUAL_EDITOR = "manual_editor"
    NONE = "none"


class PlatformFeature(StrEnum):
    """Automation features a platform MAY expose; each is tri-state.

    ``AUTOMATED_APPLY`` and ``AUTOMATED_ROLLBACK`` claim that ModelBridge can
    change and restore configuration without hand editing.  A platform may be
    usable while both are ``UNSUPPORTED`` (manual steps are then reported to the
    user instead).
    """

    PROVIDER_SWITCH = "provider_switch"
    MODEL_SELECT = "model_select"
    CUSTOM_ENDPOINT = "custom_endpoint"
    CONNECTION_VERIFY = "connection_verify"
    AUTOMATED_APPLY = "automated_apply"
    AUTOMATED_ROLLBACK = "automated_rollback"


class ConfigurationSummary(_ContractModel):
    """Read-only summary of a platform's configuration state.

    Paths are absolute strings; contents are never included here.  ``writable``
    reports the filesystem observation, not a granted permission: modification
    always requires explicit approval regardless of writability.
    """

    mechanism: ConfigurationMechanism
    primary_path: str | None = Field(default=None, max_length=2048)
    additional_paths: tuple[str, ...] = ()
    exists: bool
    readable: bool
    writable: bool
    last_modified: datetime | None = None
    active_model_ref: str | None = Field(default=None, max_length=256)
    """The model reference the configuration currently selects, in the
    platform's own notation (OpenCode: ``<provider>/<model>``).  ``None`` means
    the platform cannot report it - unknown is never guessed."""
    notes: tuple[str, ...] = ()
    schema_version: Literal[1] = SCHEMA_VERSION


class PlatformDetection(_ContractModel):
    """Result of platform detection."""

    status: DetectionStatus
    checked_at: datetime
    version: str | None = Field(default=None, max_length=128)
    notes: tuple[str, ...] = ()
    schema_version: Literal[1] = SCHEMA_VERSION


class PlatformDescriptor(_ContractModel):
    """Identity card of a platform adapter instance.

    ``accepted_provider_types`` lists the provider types this platform can
    consume at all; per-model nuances are expressed through
    ``required_model_capabilities`` and ``limitations``.
    """

    platform_id: str = Field(min_length=1, max_length=128)
    display_name: str = Field(min_length=1, max_length=256)
    version: str | None = Field(default=None, max_length=128)
    config_mechanism: ConfigurationMechanism
    features: dict[PlatformFeature, CapabilityState] = Field(default_factory=dict)
    accepted_provider_types: frozenset[ProviderType] = frozenset()
    required_model_capabilities: frozenset[ModelCapability] = frozenset()
    """Capabilities the platform needs to use a model at all.  Missing or
    unknown support for these blocks a fully verified assessment."""
    limitations: tuple[str, ...] = ()
    """Known, documented limitations.  Non-blocking by themselves; surfaced as
    "compatible with limitations" findings."""
    schema_version: Literal[1] = SCHEMA_VERSION


class PlatformInspection(_ContractModel):
    """Combined detection + configuration state for CLI display.

    Fields are optional because a platform that is not installed has neither a
    descriptor nor a configuration summary to report.
    """

    detection: PlatformDetection
    descriptor: PlatformDescriptor | None = None
    configuration: ConfigurationSummary | None = None
    schema_version: Literal[1] = SCHEMA_VERSION

    @field_validator("descriptor")
    @classmethod
    def _descriptor_requires_detection(
        cls, value: PlatformDescriptor | None
    ) -> PlatformDescriptor | None:
        if value is not None and not value.platform_id.strip():
            raise ValueError("descriptor platform_id must not be blank")
        return value

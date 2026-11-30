"""Shared builders for contract objects used across test suites.

Factories return valid, minimal objects with sensible defaults; tests override
only the fields relevant to the behaviour under test.  Factories are plain
functions (not pytest fixtures) so they can be imported directly:

    from tests.fixtures.factories import make_provider
"""

from __future__ import annotations

from typing import Any, Final

from modelbridge.contracts.connector_v1 import (
    CapabilityState,
    ConnectorCapability,
)
from modelbridge.contracts.platform_v1 import (
    ConfigurationMechanism,
    PlatformDescriptor,
)
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.contracts.provider_v1 import (
    CapabilityState as ProviderCapabilityState,
)
from modelbridge.contracts.provider_v1 import (
    EndpointConfig,
    HealthStatus,
    ModelCapabilities,
    ModelDescriptor,
    ProviderDescriptor,
    ProviderHealth,
    ProviderType,
)

DEFAULT_PROVIDER_ID: Final = "test-provider"
DEFAULT_MODEL_ID: Final = "test-provider/test-model"
DEFAULT_PLATFORM_ID: Final = "test-platform"


def make_endpoint(**overrides: Any) -> EndpointConfig:
    """Build an endpoint config pointing at a local test address."""
    defaults: dict[str, Any] = {"base_url": "http://127.0.0.1:11434"}
    return EndpointConfig.model_validate({**defaults, **overrides})


def make_provider(**overrides: Any) -> ProviderDescriptor:
    """Build a local-server provider descriptor."""
    defaults: dict[str, Any] = {
        "provider_id": DEFAULT_PROVIDER_ID,
        "display_name": "Test Provider",
        "provider_type": ProviderType.LOCAL_SERVER,
        "endpoint": make_endpoint(),
    }
    return ProviderDescriptor.model_validate({**defaults, **overrides})


def make_model(**overrides: Any) -> ModelDescriptor:
    """Build a model descriptor owned by the default provider."""
    defaults: dict[str, Any] = {
        "model_id": DEFAULT_MODEL_ID,
        "provider_id": DEFAULT_PROVIDER_ID,
    }
    return ModelDescriptor.model_validate({**defaults, **overrides})


def make_capabilities(**states: str) -> ModelCapabilities:
    """Build capabilities from keyword pairs, for example ``streaming="supported"``."""
    return ModelCapabilities(
        capabilities={key: ProviderCapabilityState(value) for key, value in states.items()}
    )


def make_platform(**overrides: Any) -> PlatformDescriptor:
    """Build a platform descriptor accepting the default provider type."""
    defaults: dict[str, Any] = {
        "platform_id": DEFAULT_PLATFORM_ID,
        "display_name": "Test Platform",
        "config_mechanism": ConfigurationMechanism.JSON_FILE,
        "accepted_provider_types": frozenset({ProviderType.LOCAL_SERVER}),
    }
    return PlatformDescriptor.model_validate({**defaults, **overrides})


def make_profile(**overrides: Any) -> ConnectionProfile:
    """Build a connection profile matching the default provider/model/platform."""
    defaults: dict[str, Any] = {
        "name": "default",
        "provider_id": DEFAULT_PROVIDER_ID,
        "model_id": DEFAULT_MODEL_ID,
        "platform_id": DEFAULT_PLATFORM_ID,
    }
    return ConnectionProfile.model_validate({**defaults, **overrides})


def make_health(**overrides: Any) -> ProviderHealth:
    """Build a provider health result; defaults to reachable."""
    defaults: dict[str, Any] = {
        "status": HealthStatus.REACHABLE,
        "checked_at": "2026-01-01T00:00:00Z",
    }
    return ProviderHealth.model_validate({**defaults, **overrides})


def make_connector_capability(**overrides: Any) -> ConnectorCapability:
    """Build a connector capability; defaults to unknown state, opaque credential ref only."""
    defaults: dict[str, Any] = {
        "name": "chat.completion",
        "interface": "chat.completion",
        "description": "Chat completion via connector.",
        "state": CapabilityState.UNKNOWN,
    }
    return ConnectorCapability.model_validate({**defaults, **overrides})

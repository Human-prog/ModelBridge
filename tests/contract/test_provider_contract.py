"""Contract tests for ``modelbridge.contracts.provider_v1``."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from modelbridge.contracts.provider_v1 import (
    CapabilityState,
    EndpointConfig,
    HealthStatus,
    ModelCapabilities,
    ModelCapability,
    ModelDescriptor,
    ProviderDescriptor,
    ProviderType,
)
from tests.fixtures.factories import make_endpoint, make_health, make_model, make_provider


class TestEndpointConfig:
    def test_accepts_local_http_endpoint(self) -> None:
        endpoint = make_endpoint()
        assert endpoint.base_url == "http://127.0.0.1:11434"
        assert endpoint.tls_verify is True
        assert endpoint.timeout_seconds == 10.0

    def test_strips_trailing_slash(self) -> None:
        endpoint = make_endpoint(base_url="https://api.example.com/v1/")
        assert endpoint.base_url == "https://api.example.com/v1"

    def test_rejects_non_http_scheme(self) -> None:
        with pytest.raises(ValidationError, match="http or https"):
            make_endpoint(base_url="ftp://example.com")

    def test_rejects_missing_host(self) -> None:
        with pytest.raises(ValidationError, match="host"):
            make_endpoint(base_url="http:///models")

    def test_rejects_embedded_credentials(self) -> None:
        with pytest.raises(ValidationError, match="credential reference"):
            make_endpoint(base_url="https://user:pass@example.com")

    def test_rejects_fragment(self) -> None:
        with pytest.raises(ValidationError, match="fragment"):
            make_endpoint(base_url="https://example.com/models#frag")

    @pytest.mark.parametrize("timeout", [0, -1.0, 601.0])
    def test_rejects_timeout_out_of_bounds(self, timeout: float) -> None:
        with pytest.raises(ValidationError):
            EndpointConfig(base_url="http://127.0.0.1:1", timeout_seconds=timeout)


class TestModelCapabilities:
    def test_unlisted_capability_is_unknown(self) -> None:
        capabilities = ModelCapabilities()
        assert capabilities.state_of(ModelCapability.TOOL_CALLING) is CapabilityState.UNKNOWN

    def test_reported_state_is_returned(self) -> None:
        capabilities = ModelCapabilities(
            capabilities={ModelCapability.TOOL_CALLING: CapabilityState.SUPPORTED}
        )
        assert capabilities.state_of(ModelCapability.TOOL_CALLING) is CapabilityState.SUPPORTED
        assert capabilities.state_of(ModelCapability.VISION) is CapabilityState.UNKNOWN


class TestModelDescriptor:
    def test_requires_non_blank_model_id(self) -> None:
        with pytest.raises(ValidationError):
            make_model(model_id="   ")

    def test_model_id_is_preserved_verbatim(self) -> None:
        model = make_model(model_id="qwen2.5-coder:7b")
        assert model.model_id == "qwen2.5-coder:7b"

    def test_round_trip_serialization(self) -> None:
        model = make_model(
            display_name="Test Model",
            size_bytes=4_000_000_000,
            attributes={"parameter_size": "7B"},
        )
        restored = ModelDescriptor.model_validate_json(model.model_dump_json())
        assert restored == model

    def test_rejects_unknown_fields(self) -> None:
        with pytest.raises(ValidationError):
            ModelDescriptor.model_validate({"model_id": "m", "provider_id": "p", "surprise": True})

    def test_rejects_future_schema_version(self) -> None:
        with pytest.raises(ValidationError):
            ModelDescriptor.model_validate(
                {"model_id": "m", "provider_id": "p", "schema_version": 2}
            )


class TestProviderDescriptor:
    def test_defaults_are_conservative(self) -> None:
        provider = make_provider()
        assert provider.provider_type is ProviderType.LOCAL_SERVER
        assert provider.credential_required is False
        assert provider.limitations == ()

    def test_round_trip_serialization(self) -> None:
        provider = make_provider(
            credential_required=True,
            limitations=("no structured output for local models",),
        )
        restored = ProviderDescriptor.model_validate_json(provider.model_dump_json())
        assert restored == provider


class TestProviderHealth:
    def test_reachable_property(self) -> None:
        assert make_health().is_reachable is True

    @pytest.mark.parametrize(
        "status",
        [
            HealthStatus.UNREACHABLE,
            HealthStatus.TIMEOUT,
            HealthStatus.AUTH_FAILED,
            HealthStatus.MISCONFIGURED,
            HealthStatus.UNKNOWN,
        ],
    )
    def test_not_reachable_property(self, status: HealthStatus) -> None:
        assert make_health(status=status.value).is_reachable is False

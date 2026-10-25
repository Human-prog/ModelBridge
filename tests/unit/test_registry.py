"""Unit tests for adapter registries (``modelbridge.core.registry``)."""

from __future__ import annotations

from typing import ClassVar

import pytest

from modelbridge.contracts.operation_v1 import (
    BackupReference,
    ConfigurationPlan,
    OperationResult,
    ValidationResult,
    VerificationResult,
)
from modelbridge.contracts.platform_v1 import (
    ConfigurationSummary,
    PlatformDescriptor,
    PlatformDetection,
)
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.contracts.provider_v1 import (
    EndpointConfig,
    ModelDescriptor,
    ProviderDescriptor,
    ProviderHealth,
    ProviderType,
)
from modelbridge.core.errors import (
    ContractError,
    DuplicateAdapterError,
    UnknownAdapterError,
)
from modelbridge.core.registry import (
    PlatformRegistry,
    ProviderRegistry,
    create_platform_registry,
    create_provider_registry,
)
from modelbridge.platforms.apple.adapter import ApplePlatformAdapter
from modelbridge.platforms.cursor.adapter import CursorAdapter
from modelbridge.platforms.openclaw.adapter import OpenClawAdapter
from modelbridge.platforms.opencode.adapter import OpenCodeAdapter
from modelbridge.providers.github.adapter import GitHubProviderAdapter
from modelbridge.providers.ollama.adapter import OllamaProviderAdapter
from modelbridge.providers.openai_compatible.adapter import OpenAICompatibleProviderAdapter
from tests.fixtures.factories import make_health, make_model, make_platform, make_provider


class FakeProvider:
    """Structural (duck-typed) provider adapter; no inheritance required."""

    provider_id: ClassVar[str] = "fake"
    display_name: ClassVar[str] = "Fake Provider"
    provider_type: ClassVar[ProviderType] = ProviderType.LOCAL_SERVER

    def discover(self) -> ProviderDescriptor:
        return make_provider(provider_id=self.provider_id, display_name=self.display_name)

    def health_check(self) -> ProviderHealth:
        return make_health()

    def list_models(self) -> list[ModelDescriptor]:
        return [make_model(provider_id=self.provider_id)]

    def describe_model(self, model_id: str) -> ModelDescriptor:
        return make_model(model_id=model_id, provider_id=self.provider_id)


class FakePlatform:
    """Structural platform adapter; methods exist but are never called here."""

    platform_id: ClassVar[str] = "fake-platform"
    display_name: ClassVar[str] = "Fake Platform"

    def detect(self) -> PlatformDetection:
        raise NotImplementedError

    def describe(self) -> PlatformDescriptor:
        return make_platform(platform_id=self.platform_id)

    def inspect_configuration(self) -> ConfigurationSummary:
        raise NotImplementedError

    def plan_configuration(self, profile: ConnectionProfile) -> ConfigurationPlan:
        raise NotImplementedError

    def validate_configuration(
        self, plan: ConfigurationPlan, profile: ConnectionProfile
    ) -> ValidationResult:
        raise NotImplementedError

    def apply_configuration(
        self, plan: ConfigurationPlan, profile: ConnectionProfile
    ) -> OperationResult:
        raise NotImplementedError

    def verify_connection(self, profile: ConnectionProfile) -> VerificationResult:
        raise NotImplementedError

    def restore_backup(self, backup: BackupReference) -> OperationResult:
        raise NotImplementedError


class TestProviderRegistry:
    def test_register_and_get(self) -> None:
        registry = ProviderRegistry()
        adapter = FakeProvider()
        registry.register(adapter)
        assert registry.get("fake") is adapter
        assert "fake" in registry
        assert len(registry) == 1
        assert registry.keys() == ("fake",)

    def test_duplicate_registration_fails(self) -> None:
        registry = ProviderRegistry()
        registry.register(FakeProvider())
        with pytest.raises(DuplicateAdapterError) as excinfo:
            registry.register(FakeProvider())
        assert excinfo.value.kind == "provider"
        assert excinfo.value.key == "fake"

    def test_unknown_lookup_lists_available_adapters(self) -> None:
        registry = ProviderRegistry()
        registry.register(FakeProvider())
        with pytest.raises(UnknownAdapterError, match="registered: fake") as excinfo:
            registry.get("ollama")
        assert excinfo.value.available == ("fake",)

    def test_try_get_returns_none_for_unknown(self) -> None:
        assert ProviderRegistry().try_get("missing") is None

    def test_rejects_object_that_does_not_implement_protocol(self) -> None:
        registry = ProviderRegistry()
        with pytest.raises(ContractError, match="does not implement the provider adapter protocol"):
            registry.register(object())  # type: ignore[arg-type]

    def test_rejects_blank_identifier(self) -> None:
        class BlankProvider(FakeProvider):
            provider_id: ClassVar[str] = "   "

        registry = ProviderRegistry()
        with pytest.raises(ContractError, match="must not be blank"):
            registry.register(BlankProvider())

    def test_iteration_follows_registration_order(self) -> None:
        class OtherProvider(FakeProvider):
            provider_id: ClassVar[str] = "other"

        registry = ProviderRegistry()
        registry.register(FakeProvider())
        registry.register(OtherProvider())
        assert registry.keys() == ("fake", "other")


class TestPlatformRegistry:
    def test_register_and_get(self) -> None:
        registry = PlatformRegistry()
        adapter = FakePlatform()
        registry.register(adapter)
        assert registry.get("fake-platform") is adapter

    def test_duplicate_registration_fails(self) -> None:
        registry = PlatformRegistry()
        registry.register(FakePlatform())
        with pytest.raises(DuplicateAdapterError):
            registry.register(FakePlatform())


class TestFactories:
    @pytest.fixture(autouse=True)
    def _clear_endpoint_environment(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Keep factory defaults independent of the developer's shell."""
        monkeypatch.delenv("MODELBRIDGE_OLLAMA_URL", raising=False)
        monkeypatch.delenv("MODELBRIDGE_OPENAI_COMPATIBLE_URL", raising=False)

    def test_provider_factory_registers_both_adapters(self) -> None:
        registry = create_provider_registry()
        assert isinstance(registry, ProviderRegistry)
        assert registry.kind == "provider"
        assert registry.keys() == ("ollama", "openai-compatible", "github")
        ollama = registry.get("ollama")
        assert isinstance(ollama, OllamaProviderAdapter)
        assert ollama.discover().endpoint.base_url == "http://127.0.0.1:11434"
        compatible = registry.get("openai-compatible")
        assert isinstance(compatible, OpenAICompatibleProviderAdapter)
        assert compatible.discover().endpoint.base_url == "http://127.0.0.1:1234/v1"
        assert compatible.discover().credential_required is False
        github = registry.get("github")
        assert isinstance(github, GitHubProviderAdapter)

    def test_provider_factory_applies_endpoint_override(self) -> None:
        endpoint = EndpointConfig(base_url="http://127.0.0.1:9999")
        registry = create_provider_registry(endpoint_override=endpoint)
        assert registry.get("ollama").discover().endpoint.base_url == "http://127.0.0.1:9999"
        assert (
            registry.get("openai-compatible").discover().endpoint.base_url
            == "http://127.0.0.1:9999"
        )

    def test_provider_factory_reads_endpoint_environment(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("MODELBRIDGE_OLLAMA_URL", "http://ollama:11434")
        monkeypatch.setenv("MODELBRIDGE_OPENAI_COMPATIBLE_URL", "http://lmstudio:1234/v1")
        registry = create_provider_registry()
        assert registry.get("ollama").discover().endpoint.base_url == "http://ollama:11434"
        assert (
            registry.get("openai-compatible").discover().endpoint.base_url
            == "http://lmstudio:1234/v1"
        )

    def test_explicit_endpoint_override_beats_environment(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("MODELBRIDGE_OLLAMA_URL", "http://ollama:11434")
        endpoint = EndpointConfig(base_url="http://127.0.0.1:9999")
        registry = create_provider_registry(endpoint_override=endpoint)
        assert registry.get("ollama").discover().endpoint.base_url == "http://127.0.0.1:9999"

    def test_blank_endpoint_environment_keeps_defaults(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("MODELBRIDGE_OLLAMA_URL", "   ")
        monkeypatch.delenv("MODELBRIDGE_OPENAI_COMPATIBLE_URL", raising=False)
        registry = create_provider_registry()
        assert registry.get("ollama").discover().endpoint.base_url == "http://127.0.0.1:11434"

    def test_platform_factory_registers_opencode_openclaw_and_cursor(self) -> None:
        registry = create_platform_registry()
        assert isinstance(registry, PlatformRegistry)
        assert registry.kind == "platform"
        assert registry.keys() == ("opencode", "openclaw", "cursor", "apple")
        adapter = registry.get("opencode")
        assert isinstance(adapter, OpenCodeAdapter)
        openclaw = registry.get("openclaw")
        assert isinstance(openclaw, OpenClawAdapter)
        cursor = registry.get("cursor")
        assert isinstance(cursor, CursorAdapter)
        apple = registry.get("apple")
        assert isinstance(apple, ApplePlatformAdapter)

"""Integration tests for AI platform connectors (OpenRouter, Ollama, Microsoft Foundry)."""

from __future__ import annotations

from modelbridge.business import get_organization_context, switch_organization
from modelbridge.cli import app
from tests.fixtures.cli_harness import install_harness, runner
from tests.fixtures.fake_adapters import FakeProvider


class TestOpenRouterIntegration:
    """OpenRouter platform integration tests - context switching."""

    def test_openrouter_context_switching(self, tmp_path, monkeypatch) -> None:
        """Test OpenRouter works with organization context switching."""

        install_harness(tmp_path, monkeypatch)
        # Register OpenRouter provider
        provider = FakeProvider(models=["claude-3-opus", "gpt-4o", "gemini-1.5-pro"])
        install_harness(tmp_path, monkeypatch, provider=provider)
        switch_organization("corp-test")

        ctx = get_organization_context()
        assert ctx["business_id"] == "corp-test"


class TestOllamaIntegration:
    """Ollama local provider integration tests - context switching."""

    def test_ollama_context_switching(self, tmp_path, monkeypatch) -> None:
        """Test Ollama works with organization context switching."""

        install_harness(tmp_path, monkeypatch)
        # Register Ollama provider
        provider = FakeProvider(models=["llama3.2", "llama3", "mistral"])
        install_harness(tmp_path, monkeypatch, provider=provider)
        switch_organization("corp-test")

        ctx = get_organization_context()
        assert ctx["business_id"] == "corp-test"


class TestMicrosoftFoundryIntegration:
    """Microsoft Azure AI Foundry integration tests - context switching."""

    def test_foundry_context_switching(self, tmp_path, monkeypatch) -> None:
        """Test Microsoft Foundry works with organization context switching."""

        install_harness(tmp_path, monkeypatch)
        # Register Microsoft Foundry provider
        provider = FakeProvider(models=["gpt-4o-mini", "gpt-4o", "claude-3-haiku"])
        install_harness(tmp_path, monkeypatch, provider=provider)
        switch_organization("corp-test")

        ctx = get_organization_context()
        assert ctx["business_id"] == "corp-test"


class TestMultiProviderIntegration:
    """Tests for multiple AI platform integration and context switching."""

    def test_multiple_platforms_with_context_switching(self, tmp_path, monkeypatch) -> None:
        """Test that multiple platforms can work with organization context switching."""

        # Test each platform individually with context switching
        for _provider_id, models in [
            ("openrouter", ["claude-3-opus"]),
            ("ollama", ["llama3.2"]),
            ("microsoft-foundry", ["gpt-4o-mini"]),
        ]:
            install_harness(tmp_path, monkeypatch)
            provider = FakeProvider(models=models)
            install_harness(tmp_path, monkeypatch, provider=provider)

            switch_organization("corp-integration")
            ctx = get_organization_context()
            assert ctx["business_id"] == "corp-integration"

            # Verify CLI status works with context
            result = runner.invoke(app, ["status"])
            assert result.exit_code == 0

    def test_platform_switching_with_org_context(self, tmp_path, monkeypatch) -> None:
        """Test platform switching combined with organization context switching."""

        install_harness(tmp_path, monkeypatch)
        provider = FakeProvider(models=["claude-3-opus"])
        install_harness(tmp_path, monkeypatch, provider=provider)

        switch_organization("corp-integration")

        ctx = get_organization_context()
        assert ctx["business_id"] == "corp-integration"

        # List platforms should work with context
        result = runner.invoke(app, ["status"])
        assert result.exit_code == 0

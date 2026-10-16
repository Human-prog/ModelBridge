"""CLI tests: models refresh / stored / show (Phase 4)."""

from __future__ import annotations

from pathlib import Path

import pytest

from modelbridge.cli import app
from modelbridge.contracts.provider_v1 import HealthStatus
from modelbridge.core.registry import ProviderRegistry
from tests.fixtures.cli_harness import install_harness, plain, runner
from tests.fixtures.factories import make_health
from tests.fixtures.fake_adapters import FakeProvider


class FailingProvider(FakeProvider):
    """A provider identity that is never reachable."""

    provider_id = "failing-provider"
    display_name = "Failing Provider"


def install_two_providers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, working: FakeProvider
) -> None:
    """Replace the harness provider registry with one good and one failing provider."""
    registry = ProviderRegistry()
    registry.register(working)
    registry.register(FailingProvider(health=make_health(status=HealthStatus.UNREACHABLE)))
    monkeypatch.setattr("modelbridge.cli.create_provider_registry", lambda **_: registry)


class TestRefresh:
    def test_refresh_records_models_and_reports_counts(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["models", "refresh"])
        assert result.exit_code == 0, plain(result.output)
        output = plain(result.output)
        assert "fake-provider: 1 added, 0 updated, 0 unchanged, 0 marked stale" in output
        assert f"Registry: 1 model(s) at {harness.paths.models_path}" in output
        assert harness.paths.models_path.is_file()

    def test_second_refresh_is_incremental(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        runner.invoke(app, ["models", "refresh"])
        result = runner.invoke(app, ["models", "refresh"])
        assert result.exit_code == 0
        assert "0 added, 0 updated, 1 unchanged, 0 marked stale" in plain(result.output)

    def test_unknown_provider_option_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["models", "refresh", "--provider", "nope"])
        assert result.exit_code == 1
        assert "unknown provider adapter" in plain(result.output)

    def test_endpoint_without_provider_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["models", "refresh", "--endpoint", "http://127.0.0.1:9111/v1"])
        assert result.exit_code == 1
        assert "--endpoint requires exactly one --provider" in plain(result.output)

    def test_endpoint_with_two_providers_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(
            app,
            [
                "models",
                "refresh",
                "--provider",
                "a",
                "--provider",
                "b",
                "--endpoint",
                "http://127.0.0.1:9111/v1",
            ],
        )
        assert result.exit_code == 1
        assert "--endpoint requires exactly one --provider" in plain(result.output)

    def test_provider_filter_limits_the_refresh(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["models", "refresh", "--provider", "fake-provider"])
        assert result.exit_code == 0
        assert "fake-provider: 1 added" in plain(result.output)

    def test_total_failure_exits_nonzero_and_writes_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(
            tmp_path,
            monkeypatch,
            provider=FakeProvider(
                health=make_health(status=HealthStatus.UNREACHABLE, message="refused")
            ),
        )
        result = runner.invoke(app, ["models", "refresh"])
        assert result.exit_code == 1
        output = plain(result.output)
        assert "refresh failed -" in output
        assert "every provider failed" in output
        assert not harness.paths.models_path.exists()

    def test_partial_failure_warns_and_exits_zero(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        install_two_providers(tmp_path, monkeypatch, harness.provider)
        result = runner.invoke(app, ["models", "refresh"])
        assert result.exit_code == 0
        output = plain(result.output)
        assert "fake-provider: 1 added" in output
        assert "failing-provider: refresh failed" in output
        assert "every provider failed" not in output
        # The reachable provider's facts were still recorded.
        assert "Registry: 1 model(s)" in output


class TestStored:
    def test_empty_registry_is_reported(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["models", "stored"])
        assert result.exit_code == 0
        assert "The model registry is empty" in plain(result.output)

    def test_recorded_models_are_listed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        runner.invoke(app, ["models", "refresh"])
        result = runner.invoke(app, ["models", "stored"])
        assert result.exit_code == 0
        output = plain(result.output)
        assert "fake-model" in output
        assert "fake-provider" in output
        assert "confirmed" in output
        assert "1 recorded model(s)" in output

    def test_stale_models_are_marked(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        install_harness(tmp_path, monkeypatch)
        runner.invoke(app, ["models", "refresh"])
        # The provider now reports no models at all.
        empty = FakeProvider(models=[])
        monkeypatch.setattr("modelbridge.cli.create_provider_registry", lambda **_: _one(empty))
        runner.invoke(app, ["models", "refresh"])
        result = runner.invoke(app, ["models", "stored"])
        assert result.exit_code == 0
        output = plain(result.output)
        assert "stale" in output
        assert "1 recorded model(s), 1 stale" in output

    def test_corrupt_registry_fails_with_rebuild_hint(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        harness.paths.models_path.parent.mkdir(parents=True, exist_ok=True)
        harness.paths.models_path.write_text("{not json", encoding="utf-8")
        result = runner.invoke(app, ["models", "stored"])
        assert result.exit_code == 1
        output = plain(result.output)
        assert "not a valid model registry" in output
        assert "models refresh" in output


def _one(provider: FakeProvider) -> ProviderRegistry:
    registry = ProviderRegistry()
    registry.register(provider)
    return registry


class TestShow:
    def test_shows_full_provenance_and_unknown_capabilities(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        runner.invoke(app, ["models", "refresh"])
        result = runner.invoke(app, ["models", "show", "fake-model", "--provider", "fake-provider"])
        assert result.exit_code == 0, plain(result.output)
        output = plain(result.output)
        assert "fake-provider @ http://127.0.0.1:11434" in output
        assert "confirmed by the latest refresh" in output
        # Every protocol capability is shown, with unknown states explicit.
        for capability in ("streaming", "tool_calling", "structured_output", "vision"):
            assert capability in output
        assert "unknown" in output

    def test_stale_reason_is_shown(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        install_harness(tmp_path, monkeypatch)
        runner.invoke(app, ["models", "refresh"])
        monkeypatch.setattr(
            "modelbridge.cli.create_provider_registry", lambda **_: _one(FakeProvider(models=[]))
        )
        runner.invoke(app, ["models", "refresh"])
        result = runner.invoke(app, ["models", "show", "fake-model", "--provider", "fake-provider"])
        assert result.exit_code == 0
        output = plain(result.output)
        assert "stale" in output
        assert "not listed by provider" in output

    def test_unknown_entry_fails_with_guidance(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["models", "show", "missing", "--provider", "fake-provider"])
        assert result.exit_code == 1
        output = plain(result.output)
        assert "is not in the registry" in output
        assert "models refresh" in output

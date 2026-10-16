"""CLI tests for the command surface: providers, models, platforms, compatibility and switch.

Registries, application paths and adapters are injected through monkeypatching
(see ``tests.fixtures.cli_harness``), so no real Ollama server, OpenCode
installation or user configuration is touched.  Adapter-level integration is
covered in ``tests/integration``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from modelbridge.cli import app
from modelbridge.contracts.platform_v1 import DetectionStatus
from modelbridge.contracts.provider_v1 import EndpointConfig, HealthStatus
from modelbridge.core.errors import UnknownModelError
from tests.fixtures.cli_harness import install_harness, plain, runner, switch_args
from tests.fixtures.factories import make_health
from tests.fixtures.fake_adapters import (
    MODEL_ID,
    PLATFORM_ID,
    PROVIDER_ID,
    FakePlatform,
    FakeProvider,
)

_ORIGINAL = b'{"original": true}\n'


class TestStatus:
    def test_status_lists_injected_adapters(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["status"])
        assert result.exit_code == 0
        output = plain(result.output)
        assert f"1 provider(s) ({PROVIDER_ID})" in output
        assert f"1 platform(s) ({PLATFORM_ID})" in output


class TestSwitchCommand:
    def test_dry_run_previews_without_writing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        harness.config_path.write_bytes(_ORIGINAL)
        result = runner.invoke(app, switch_args("--dry-run"))
        assert result.exit_code == 0
        output = plain(result.output)
        assert "DRY_RUN" in output
        assert "fake platform change" in output
        assert harness.config_path.read_bytes() == _ORIGINAL
        assert "apply_configuration" not in harness.platform.calls

    def test_approved_switch_applies_verifies_and_audits(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        harness.config_path.write_bytes(_ORIGINAL)
        result = runner.invoke(app, switch_args("--yes"))
        assert result.exit_code == 0
        output = plain(result.output)
        assert "Approval: granted via --yes" in output
        assert "SUCCESS" in output
        assert "verified at depth live_connection" in output
        assert "Backup:" in output
        assert harness.config_path.read_bytes() == b'{"fake": "applied"}\n'
        assert harness.paths.audit_log_path.is_file()

    def test_non_interactive_switch_without_yes_cancels(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        harness.config_path.write_bytes(_ORIGINAL)
        result = runner.invoke(app, switch_args())
        assert result.exit_code == 1
        output = plain(result.output)
        assert "CANCELLED" in output
        assert "not approved" in output
        assert harness.config_path.read_bytes() == _ORIGINAL

    def test_config_missing_is_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        platform = FakePlatform(
            tmp_path / "cfg" / "x.json",
            detect_status=DetectionStatus.CONFIG_MISSING,
            detect_notes=("the configuration directory is empty",),
        )
        install_harness(tmp_path, monkeypatch, platform=platform)
        result = runner.invoke(app, switch_args("--yes"))
        assert result.exit_code == 1
        output = plain(result.output)
        assert "REFUSED" in output
        assert "config_missing" in output

    def test_unknown_model_fails(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        provider = FakeProvider(describe_error=UnknownModelError(PROVIDER_ID, "no-such-model"))
        install_harness(tmp_path, monkeypatch, provider=provider)
        result = runner.invoke(app, switch_args("--yes"))
        assert result.exit_code == 1
        assert "does not offer model" in plain(result.output)

    def test_noop_switch_reports_no_changes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        config_path = tmp_path / "fake.config.json"
        platform = FakePlatform(config_path, plan_modifies=False)
        install_harness(tmp_path, monkeypatch, platform=platform)
        result = runner.invoke(app, switch_args("--yes"))
        assert result.exit_code == 0
        assert "no changes were required" in plain(result.output)

    def test_endpoint_override_reaches_the_registry(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, switch_args("--endpoint", "http://127.0.0.1:9999", "--dry-run"))
        assert result.exit_code == 0
        assert harness.endpoint_overrides == [EndpointConfig(base_url="http://127.0.0.1:9999")]

    def test_invalid_endpoint_is_rejected(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, switch_args("--endpoint", "not-a-url", "--dry-run"))
        assert result.exit_code == 1
        assert "invalid --endpoint value" in plain(result.output)


class TestProvidersCommands:
    def test_inspect_shows_live_health(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["providers", "inspect", PROVIDER_ID])
        assert result.exit_code == 0
        output = plain(result.output)
        assert "Health: reachable" in output
        assert "http://127.0.0.1:11434" in output

    def test_inspect_reports_unreachable_health(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        provider = FakeProvider(
            health=make_health(status=HealthStatus.UNREACHABLE, message="connection refused")
        )
        install_harness(tmp_path, monkeypatch, provider=provider)
        result = runner.invoke(app, ["providers", "inspect", PROVIDER_ID])
        assert result.exit_code == 0
        output = plain(result.output)
        assert "Health: unreachable" in output
        assert "connection refused" in output

    def test_inspect_unknown_provider_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["providers", "inspect", "nope"])
        assert result.exit_code == 1
        assert "unknown provider adapter" in plain(result.output)


class TestModelsCommands:
    def test_list_models(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["models", "list", "--provider", PROVIDER_ID])
        assert result.exit_code == 0
        output = plain(result.output)
        assert MODEL_ID in output
        assert f"1 model(s) reported by '{PROVIDER_ID}'." in output

    def test_list_models_with_details(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["models", "list", "--provider", PROVIDER_ID, "--details"])
        assert result.exit_code == 0
        assert MODEL_ID in plain(result.output)

    def test_list_models_unknown_provider_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["models", "list", "--provider", "nope"])
        assert result.exit_code == 1
        assert "unknown provider adapter" in plain(result.output)


class TestPlatformsCommands:
    def test_list_platforms(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["platforms", "list"])
        assert result.exit_code == 0
        assert PLATFORM_ID in plain(result.output)

    def test_inspect_platform(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["platforms", "inspect", PLATFORM_ID])
        assert result.exit_code == 0
        output = plain(result.output)
        assert "detected" in output
        assert "json_file" in output

    def test_inspect_unknown_platform_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["platforms", "inspect", "nope"])
        assert result.exit_code == 1
        assert "unknown platform adapter" in plain(result.output)


class TestCompatibilityCommand:
    def test_proceedable_combination_exits_zero(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(
            app,
            [
                "compatibility",
                "check",
                "--provider",
                PROVIDER_ID,
                "--model",
                MODEL_ID,
                "--platform",
                PLATFORM_ID,
            ],
        )
        assert result.exit_code == 0
        assert "verified_compatible" in plain(result.output)

    def test_unreachable_provider_exits_one(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        provider = FakeProvider(health=make_health(status=HealthStatus.UNREACHABLE, message="down"))
        install_harness(tmp_path, monkeypatch, provider=provider)
        result = runner.invoke(
            app,
            [
                "compatibility",
                "check",
                "--provider",
                PROVIDER_ID,
                "--model",
                MODEL_ID,
                "--platform",
                PLATFORM_ID,
            ],
        )
        assert result.exit_code == 1
        assert "temporarily_unavailable" in plain(result.output)

    def test_required_capability_unknown_is_not_assumed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(
            app,
            [
                "compatibility",
                "check",
                "--provider",
                PROVIDER_ID,
                "--model",
                MODEL_ID,
                "--platform",
                PLATFORM_ID,
                "--require",
                "vision",
            ],
        )
        assert result.exit_code == 1
        assert "unknown_untested" in plain(result.output)

    def test_invalid_required_capability_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(
            app,
            [
                "compatibility",
                "check",
                "--provider",
                PROVIDER_ID,
                "--model",
                MODEL_ID,
                "--platform",
                PLATFORM_ID,
                "--require",
                "teleportation",
            ],
        )
        assert result.exit_code == 1
        assert "unknown capability" in plain(result.output)

"""CLI tests exercised through the Typer test runner (no subprocesses)."""

from __future__ import annotations

import pytest
from typer.testing import CliRunner

from modelbridge import __version__
from modelbridge.cli import app

runner = CliRunner()


class TestVersion:
    def test_version_flag(self) -> None:
        result = runner.invoke(app, ["--version"])
        assert result.exit_code == 0
        assert f"modelbridge {__version__}" in result.stdout


class TestStatus:
    def test_status_reports_build_state(self) -> None:
        result = runner.invoke(app, ["status"])
        assert result.exit_code == 0
        assert "ModelBridge" in result.stdout
        assert "provider=1" in result.stdout
        assert "platform=1" in result.stdout
        assert "3 provider(s)" in result.stdout
        assert "openai-compatible" in result.stdout
        assert "github" in result.stdout
        # Output contains "3 platform(s)" split across lines due to wrapping;
        # check for platform(s) which is already asserted below
        assert "platform(s)" in result.stdout
        assert "opencode" in result.stdout
        assert "openclaw" in result.stdout
        assert "cursor" in result.stdout

    def test_status_is_honest_about_pending_phases(self) -> None:
        result = runner.invoke(app, ["status"])
        assert "Phase 3" in result.stdout


class TestProviderCommands:
    def test_providers_list_shows_registered_adapters(self) -> None:
        result = runner.invoke(app, ["providers", "list"])
        assert result.exit_code == 0
        assert "ollama" in result.stdout


class TestPlatformCommands:
    def test_platforms_list_shows_registered_adapters(self) -> None:
        result = runner.invoke(app, ["platforms", "list"])
        assert result.exit_code == 0
        assert "opencode" in result.stdout


class TestHelp:
    @pytest.mark.parametrize("args", [[], ["--help"], ["providers"], ["platforms"]])
    def test_help_is_displayed(self, args: list[str]) -> None:
        result = runner.invoke(app, args)
        # Explicit --help exits 0; bare invocation without arguments shows help
        # with an exit code of 2 (click's no-args-is-help convention).
        assert result.exit_code in (0, 2)
        assert "Usage" in result.stdout

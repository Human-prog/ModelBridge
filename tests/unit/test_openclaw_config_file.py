"""Unit tests for OpenClaw configuration file resolution and loading.

Facts asserted here were verified against OpenClaw 2026.10.4 on 2026-10-16
(isolated ``OPENCLAW_CONFIG_PATH``/``OPENCLAW_STATE_DIR`` environment,
``openclaw config file`` output, and its rejection of empty files).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from modelbridge.platforms.config_file import ConfigFileError
from modelbridge.platforms.openclaw.config_file import (
    CONFIG_PATH_ENV_VAR,
    DEFAULT_CONFIG_FILE_NAME,
    DEFAULT_STATE_DIRECTORY_NAME,
    STATE_DIR_ENV_VAR,
    load_config,
    render_config,
    resolve_config_path,
    resolve_state_dir,
)


class TestResolveConfigPath:
    def test_default_is_home_openclaw_json(self, tmp_path: Path) -> None:
        resolved = resolve_config_path(env={}, home=tmp_path)
        assert resolved == tmp_path / DEFAULT_STATE_DIRECTORY_NAME / DEFAULT_CONFIG_FILE_NAME

    def test_env_var_wins_over_home(self, tmp_path: Path) -> None:
        override = tmp_path / "isolated" / "openclaw.json"
        resolved = resolve_config_path(
            env={CONFIG_PATH_ENV_VAR: str(override)}, home=tmp_path / "elsewhere"
        )
        assert resolved == override

    def test_explicit_override_wins_over_env(self, tmp_path: Path) -> None:
        explicit = tmp_path / "explicit.json"
        resolved = resolve_config_path(
            override=explicit,
            env={CONFIG_PATH_ENV_VAR: str(tmp_path / "env.json")},
            home=tmp_path,
        )
        assert resolved == explicit

    def test_blank_env_var_falls_back(self, tmp_path: Path) -> None:
        resolved = resolve_config_path(env={CONFIG_PATH_ENV_VAR: "   "}, home=tmp_path)
        assert resolved == tmp_path / DEFAULT_STATE_DIRECTORY_NAME / DEFAULT_CONFIG_FILE_NAME


class TestResolveStateDir:
    def test_default_is_home_openclaw(self, tmp_path: Path) -> None:
        assert resolve_state_dir(env={}, home=tmp_path) == tmp_path / DEFAULT_STATE_DIRECTORY_NAME

    def test_env_var_wins(self, tmp_path: Path) -> None:
        resolved = resolve_state_dir(
            env={STATE_DIR_ENV_VAR: str(tmp_path / "state")}, home=tmp_path / "elsewhere"
        )
        assert resolved == tmp_path / "state"


class TestLoadConfig:
    def test_missing_file_loads_as_empty_mapping(self, tmp_path: Path) -> None:
        assert load_config(tmp_path / "missing.json") == {}

    def test_empty_file_is_an_error(self, tmp_path: Path) -> None:
        path = tmp_path / "openclaw.json"
        path.write_text("", encoding="utf-8")
        with pytest.raises(ConfigFileError, match="empty"):
            load_config(path)

    def test_whitespace_only_file_is_an_error(self, tmp_path: Path) -> None:
        path = tmp_path / "openclaw.json"
        path.write_text("  \n\t\n", encoding="utf-8")
        with pytest.raises(ConfigFileError, match="empty"):
            load_config(path)

    def test_json5_comments_and_trailing_commas_parse(self, tmp_path: Path) -> None:
        path = tmp_path / "openclaw.json"
        path.write_text('{\n  // comment\n  logging: { level: "info" },\n}\n', encoding="utf-8")
        assert load_config(path) == {"logging": {"level": "info"}}

    def test_invalid_text_reports_json5(self, tmp_path: Path) -> None:
        path = tmp_path / "openclaw.json"
        path.write_text("{ not json5 at all", encoding="utf-8")
        with pytest.raises(ConfigFileError, match="not valid JSON5"):
            load_config(path)

    def test_non_object_top_level_is_rejected(self, tmp_path: Path) -> None:
        path = tmp_path / "openclaw.json"
        path.write_text("[1, 2]", encoding="utf-8")
        with pytest.raises(ConfigFileError, match="must be an object"):
            load_config(path)


class TestRenderConfig:
    def test_renders_canonical_json_round_trip(self, tmp_path: Path) -> None:
        data = {"models": {"providers": {"ollama": {"api": "ollama"}}}, "n": 1}
        rendered = render_config(data)
        assert rendered.endswith(b"\n")
        path = tmp_path / "openclaw.json"
        path.write_bytes(rendered)
        assert load_config(path) == data

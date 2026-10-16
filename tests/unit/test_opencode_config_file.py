"""Unit tests for OpenCode configuration file handling (pure filesystem)."""

from __future__ import annotations

from pathlib import Path

import pytest

from modelbridge.platforms.opencode.config_file import (
    ConfigFileError,
    find_config_file,
    load_config,
    parse_config_text,
    render_config,
    resolve_config_dir,
)


class TestResolveConfigDir:
    def test_explicit_override_wins(self, tmp_path: Path) -> None:
        resolved = resolve_config_dir(
            override=tmp_path / "explicit",
            env={"OPENCODE_CONFIG_DIR": str(tmp_path / "env")},
        )
        assert resolved == tmp_path / "explicit"

    def test_opencode_config_dir_env(self, tmp_path: Path) -> None:
        resolved = resolve_config_dir(env={"OPENCODE_CONFIG_DIR": str(tmp_path / "env")})
        assert resolved == tmp_path / "env"

    def test_xdg_config_home(self, tmp_path: Path) -> None:
        resolved = resolve_config_dir(env={"XDG_CONFIG_HOME": str(tmp_path / "xdg")})
        assert resolved == tmp_path / "xdg" / "opencode"

    def test_default_is_dot_config(self, tmp_path: Path) -> None:
        resolved = resolve_config_dir(env={}, home=tmp_path)
        assert resolved == tmp_path / ".config" / "opencode"

    def test_blank_env_values_are_ignored(self, tmp_path: Path) -> None:
        resolved = resolve_config_dir(
            env={"OPENCODE_CONFIG_DIR": "  ", "XDG_CONFIG_HOME": ""}, home=tmp_path
        )
        assert resolved == tmp_path / ".config" / "opencode"


class TestFindConfigFile:
    def test_prefers_jsonc(self, tmp_path: Path) -> None:
        (tmp_path / "opencode.json").write_text("{}", encoding="utf-8")
        (tmp_path / "opencode.jsonc").write_text("{}", encoding="utf-8")
        assert find_config_file(tmp_path) == tmp_path / "opencode.jsonc"

    def test_json_when_no_jsonc(self, tmp_path: Path) -> None:
        (tmp_path / "opencode.json").write_text("{}", encoding="utf-8")
        assert find_config_file(tmp_path) == tmp_path / "opencode.json"

    def test_legacy_config_json(self, tmp_path: Path) -> None:
        (tmp_path / "config.json").write_text("{}", encoding="utf-8")
        assert find_config_file(tmp_path) == tmp_path / "config.json"

    def test_default_create_target_is_jsonc(self, tmp_path: Path) -> None:
        assert find_config_file(tmp_path) == tmp_path / "opencode.jsonc"

    def test_directories_are_not_mistaken_for_files(self, tmp_path: Path) -> None:
        (tmp_path / "opencode.jsonc").mkdir()
        (tmp_path / "opencode.json").write_text("{}", encoding="utf-8")
        assert find_config_file(tmp_path) == tmp_path / "opencode.json"


class TestParseConfigText:
    def test_plain_json(self) -> None:
        parsed = parse_config_text('{"a": 1}', path=Path("x.json"))
        assert parsed == {"a": 1}

    def test_jsonc_comments_and_trailing_commas(self) -> None:
        text = """
        {
            // line comment
            "provider": { /* block comment */ "ollama": {} },
            "model": "ollama/qwen2.5-coder:7b",
        }
        """
        parsed = parse_config_text(text, path=Path("x.jsonc"))
        assert parsed == {
            "provider": {"ollama": {}},
            "model": "ollama/qwen2.5-coder:7b",
        }

    def test_empty_text_is_an_empty_object(self) -> None:
        assert parse_config_text("   \n", path=Path("x.json")) == {}

    def test_invalid_text_raises(self) -> None:
        with pytest.raises(ConfigFileError, match="not valid JSON"):
            parse_config_text('{"provider": {', path=Path("x.json"))

    def test_top_level_array_raises(self) -> None:
        with pytest.raises(ConfigFileError, match="must be an object"):
            parse_config_text("[1, 2]", path=Path("x.json"))


class TestLoadConfig:
    def test_missing_file_is_empty_object(self, tmp_path: Path) -> None:
        assert load_config(tmp_path / "missing.jsonc") == {}

    def test_utf8_bom_is_tolerated(self, tmp_path: Path) -> None:
        path = tmp_path / "opencode.jsonc"
        path.write_bytes(b"\xef\xbb\xbf{}")
        assert load_config(path) == {}

    def test_invalid_file_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "opencode.jsonc"
        path.write_text("{definitely broken", encoding="utf-8")
        with pytest.raises(ConfigFileError):
            load_config(path)


class TestRenderConfig:
    def test_two_space_indent_and_trailing_newline(self) -> None:
        rendered = render_config({"a": {"b": 1}})
        assert rendered == b'{\n  "a": {\n    "b": 1\n  }\n}\n'

    def test_unicode_is_preserved(self) -> None:
        rendered = render_config({"name": "caf\u00e9 \u2192"})
        assert "caf\u00e9 \u2192".encode("utf-8") in rendered

    def test_round_trips_through_parser(self) -> None:
        data = {"provider": {"ollama": {"models": {"qwen2.5-coder:7b": {"name": "x"}}}}}
        rendered = render_config(data)
        assert parse_config_text(rendered.decode("utf-8"), path=Path("x")) == data

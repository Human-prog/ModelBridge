"""Unit tests for OpenClaw configuration file resolution and loading.

Facts asserted here were verified against OpenClaw 2026.10.4 on 2026-10-16
(isolated ``OPENCLAW_CONFIG_PATH``/``OPENCLAW_STATE_DIR`` environment,
``openclaw config file`` output, and its rejection of empty files).

Converted from the pytest-based ``tests/unit/test_openclaw_config_file.py``
to stdlib unittest because pytest is not installed in this environment.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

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


class TestResolveConfigPath(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_default_is_home_openclaw_json(self) -> None:
        resolved = resolve_config_path(env={}, home=self.tmp_path)
        self.assertEqual(
            resolved, self.tmp_path / DEFAULT_STATE_DIRECTORY_NAME / DEFAULT_CONFIG_FILE_NAME
        )

    def test_env_var_wins_over_home(self) -> None:
        override = self.tmp_path / "isolated" / "openclaw.json"
        resolved = resolve_config_path(
            env={CONFIG_PATH_ENV_VAR: str(override)}, home=self.tmp_path / "elsewhere"
        )
        self.assertEqual(resolved, override)

    def test_explicit_override_wins_over_env(self) -> None:
        explicit = self.tmp_path / "explicit.json"
        resolved = resolve_config_path(
            override=explicit,
            env={CONFIG_PATH_ENV_VAR: str(self.tmp_path / "env.json")},
            home=self.tmp_path,
        )
        self.assertEqual(resolved, explicit)

    def test_blank_env_var_falls_back(self) -> None:
        resolved = resolve_config_path(
            env={CONFIG_PATH_ENV_VAR: "   "}, home=self.tmp_path
        )
        self.assertEqual(
            resolved, self.tmp_path / DEFAULT_STATE_DIRECTORY_NAME / DEFAULT_CONFIG_FILE_NAME
        )


class TestResolveStateDir(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_default_is_home_openclaw(self) -> None:
        self.assertEqual(
            resolve_state_dir(env={}, home=self.tmp_path),
            self.tmp_path / DEFAULT_STATE_DIRECTORY_NAME,
        )

    def test_env_var_wins(self) -> None:
        resolved = resolve_state_dir(
            env={STATE_DIR_ENV_VAR: str(self.tmp_path / "state")},
            home=self.tmp_path / "elsewhere",
        )
        self.assertEqual(resolved, self.tmp_path / "state")


class TestLoadConfig(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_missing_file_loads_as_empty_mapping(self) -> None:
        self.assertEqual(load_config(self.tmp_path / "missing.json"), {})

    def test_empty_file_is_an_error(self) -> None:
        path = self.tmp_path / "openclaw.json"
        path.write_text("", encoding="utf-8")
        with self.assertRaises(ConfigFileError) as cm:
            load_config(path)
        self.assertIn("empty", str(cm.exception))

    def test_whitespace_only_file_is_an_error(self) -> None:
        path = self.tmp_path / "openclaw.json"
        path.write_text("  \n\t\n", encoding="utf-8")
        with self.assertRaises(ConfigFileError) as cm:
            load_config(path)
        self.assertIn("empty", str(cm.exception))

    def test_json5_comments_and_trailing_commas_parse(self) -> None:
        path = self.tmp_path / "openclaw.json"
        path.write_text(
            '{\n  // comment\n  logging: { level: "info" },\n}\n', encoding="utf-8"
        )
        self.assertEqual(load_config(path), {"logging": {"level": "info"}})

    def test_invalid_text_reports_json5(self) -> None:
        path = self.tmp_path / "openclaw.json"
        path.write_text("{ not json5 at all", encoding="utf-8")
        with self.assertRaises(ConfigFileError) as cm:
            load_config(path)
        self.assertIn("not valid JSON5", str(cm.exception))

    def test_non_object_top_level_is_rejected(self) -> None:
        path = self.tmp_path / "openclaw.json"
        path.write_text("[1, 2]", encoding="utf-8")
        with self.assertRaises(ConfigFileError) as cm:
            load_config(path)
        self.assertIn("must be an object", str(cm.exception))


class TestRenderConfig(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_renders_canonical_json_round_trip(self) -> None:
        data = {"models": {"providers": {"ollama": {"api": "ollama"}}}, "n": 1}
        rendered = render_config(data)
        self.assertTrue(rendered.endswith(b"\n"))
        path = self.tmp_path / "openclaw.json"
        path.write_bytes(rendered)
        self.assertEqual(load_config(path), data)


if __name__ == "__main__":
    unittest.main()

"""Unit tests for application path resolution (``modelbridge.config.paths``)."""

from __future__ import annotations

from pathlib import Path

from modelbridge.config.paths import APP_NAME, resolve_paths


class TestResolvePaths:
    def test_defaults_use_application_name(self) -> None:
        paths = resolve_paths(env={})
        assert APP_NAME in str(paths.config_dir).lower()
        assert APP_NAME in str(paths.data_dir).lower()
        assert APP_NAME in str(paths.cache_dir).lower()

    def test_application_name_is_not_duplicated_on_windows(self) -> None:
        # platformdirs would nest appauthor/appname; paths.py passes
        # appauthor=False so the final config directory is exactly the app name.
        paths = resolve_paths(env={})
        assert paths.config_dir.name.lower() == APP_NAME

    def test_environment_overrides_are_honoured(self, tmp_path: Path) -> None:
        paths = resolve_paths(
            env={
                "MODELBRIDGE_CONFIG_DIR": str(tmp_path / "cfg"),
                "MODELBRIDGE_DATA_DIR": str(tmp_path / "data"),
                "MODELBRIDGE_CACHE_DIR": str(tmp_path / "cache"),
            }
        )
        assert paths.config_dir == tmp_path / "cfg"
        assert paths.data_dir == tmp_path / "data"
        assert paths.cache_dir == tmp_path / "cache"

    def test_empty_override_falls_back_to_default(self) -> None:
        paths = resolve_paths(env={"MODELBRIDGE_CONFIG_DIR": ""})
        assert APP_NAME in str(paths.config_dir).lower()

    def test_derived_locations(self, tmp_path: Path) -> None:
        paths = resolve_paths(env={"MODELBRIDGE_DATA_DIR": str(tmp_path)})
        assert paths.backup_dir == tmp_path / "backups"
        assert paths.audit_log_path == tmp_path / "audit" / "operations.jsonl"

    def test_resolution_does_not_create_directories(self, tmp_path: Path) -> None:
        target = tmp_path / "never-created"
        paths = resolve_paths(env={"MODELBRIDGE_CONFIG_DIR": str(target)})
        assert paths.config_dir == target
        assert not paths.config_dir.exists()

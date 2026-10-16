"""CLI tests for the profile command group and ``switch --profile`` (Phase 3).

Everything runs against the injected adapter doubles and temporary application
paths from ``tests.fixtures.cli_harness``; no real provider or platform is
touched.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from modelbridge.cli import app
from modelbridge.core.errors import UnknownModelError
from modelbridge.core.profiles import ProfileStore
from modelbridge.security.audit import AuditLog
from tests.fixtures.cli_harness import install_harness, plain, runner
from tests.fixtures.fake_adapters import (
    MODEL_ID,
    PLATFORM_ID,
    PROVIDER_ID,
    FakePlatform,
    FakeProvider,
)

_ORIGINAL = b'{"original": true}\n'
_SECRET_LOOKING = "sk-" + "a1b2c3d4e5f6" * 3


def create_args(name: str, *extra: str) -> list[str]:
    return [
        "profile",
        "create",
        name,
        "--provider",
        PROVIDER_ID,
        "--model",
        MODEL_ID,
        "--platform",
        PLATFORM_ID,
        *extra,
    ]


class TestProfileCreate:
    def test_create_saves_and_lists(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, create_args("work"))
        assert result.exit_code == 0, plain(result.output)
        output = plain(result.output)
        assert "Profile work saved to" in output
        store = ProfileStore(harness.paths.profiles_path)
        saved = store.get("work")
        assert saved.provider_id == PROVIDER_ID
        assert saved.model_id == MODEL_ID
        assert saved.platform_id == PLATFORM_ID
        assert saved.endpoint is not None
        assert saved.endpoint.base_url == "http://127.0.0.1:11434"
        listing = runner.invoke(app, ["profile", "list"])
        assert listing.exit_code == 0
        assert "1 profile(s) saved" in plain(listing.output)

    def test_create_requires_an_installed_model(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        provider = FakeProvider(describe_error=UnknownModelError(PROVIDER_ID, MODEL_ID))
        install_harness(tmp_path, monkeypatch, provider=provider)
        result = runner.invoke(app, create_args("work"))
        assert result.exit_code == 1
        assert "does not offer model" in plain(result.output)

    def test_create_duplicate_fails_and_force_replaces(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        assert runner.invoke(app, create_args("work")).exit_code == 0
        duplicate = runner.invoke(app, create_args("work"))
        assert duplicate.exit_code == 1
        assert "already exists" in plain(duplicate.output)
        forced = runner.invoke(app, create_args("work", "--force"))
        assert forced.exit_code == 0

    def test_create_rejects_invalid_name(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, create_args("x" * 129))
        assert result.exit_code == 1
        assert "invalid profile" in plain(result.output)

    def test_create_rejects_secret_looking_credential_ref(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, create_args("work", "--credential-ref", _SECRET_LOOKING))
        assert result.exit_code == 1
        assert "raw secret" in plain(result.output)

    def test_create_accepts_opaque_credential_ref(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, create_args("work", "--credential-ref", "vault:main"))
        assert result.exit_code == 0
        saved = ProfileStore(harness.paths.profiles_path).get("work")
        assert saved.credential_ref == "vault:main"


class TestProfileShowRemove:
    def test_show_reports_the_saved_fields(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        runner.invoke(app, create_args("work"))
        result = runner.invoke(app, ["profile", "show", "work"])
        assert result.exit_code == 0
        output = plain(result.output)
        assert "work" in output
        assert PROVIDER_ID in output
        assert MODEL_ID in output
        assert "(not set)" in output  # no credential reference

    def test_show_unknown_profile_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["profile", "show", "missing"])
        assert result.exit_code == 1
        assert "no saved profile named" in plain(result.output)

    def test_remove_requires_confirmation_non_interactively(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        runner.invoke(app, create_args("work"))
        result = runner.invoke(app, ["profile", "remove", "work"])
        assert result.exit_code == 1
        assert "not interactive" in plain(result.output)
        assert ProfileStore(harness.paths.profiles_path).get("work").name == "work"

    def test_remove_with_yes_persists(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        runner.invoke(app, create_args("work"))
        result = runner.invoke(app, ["profile", "remove", "work", "--yes"])
        assert result.exit_code == 0
        assert "was not changed" in plain(result.output)
        assert ProfileStore(harness.paths.profiles_path).load() == []

    def test_list_empty_store_suggests_next_steps(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["profile", "list"])
        assert result.exit_code == 0
        assert "No profiles are saved" in plain(result.output)


class TestProfileSeed:
    def test_seed_requires_the_provider_option(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["profile", "seed"])
        assert result.exit_code != 0

    def test_seed_creates_one_profile_per_model_and_is_idempotent(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        result = runner.invoke(
            app, ["profile", "seed", "--provider", PROVIDER_ID, "--platform", PLATFORM_ID, "--yes"]
        )
        assert result.exit_code == 0, plain(result.output)
        saved = ProfileStore(harness.paths.profiles_path).load()
        assert [profile.name for profile in saved] == [f"{PROVIDER_ID}/{MODEL_ID}"]
        assert saved[0].model_id == MODEL_ID
        again = runner.invoke(
            app, ["profile", "seed", "--provider", PROVIDER_ID, "--platform", PLATFORM_ID, "--yes"]
        )
        assert again.exit_code == 0
        assert "Nothing to do" in plain(again.output)

    def test_seed_non_interactive_without_yes_changes_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        result = runner.invoke(
            app, ["profile", "seed", "--provider", PROVIDER_ID, "--platform", PLATFORM_ID]
        )
        assert result.exit_code == 1
        assert "not interactive" in plain(result.output)
        assert ProfileStore(harness.paths.profiles_path).load() == []


class TestSwitchByProfile:
    def test_switch_by_profile_applies_verifies_and_audits(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        harness.config_path.write_bytes(_ORIGINAL)
        runner.invoke(app, create_args("work"))
        result = runner.invoke(app, ["switch", "--profile", "work", "--yes"])
        assert result.exit_code == 0, plain(result.output)
        output = plain(result.output)
        assert "SUCCESS" in output
        assert "verified at depth live_connection" in output
        assert harness.config_path.read_bytes() == b'{"fake": "applied"}\n'
        events = AuditLog(harness.paths.audit_log_path).events()
        assert len(events) == 1
        saved = ProfileStore(harness.paths.profiles_path).get("work")
        assert events[0].profile_id == saved.profile_id
        assert events[0].backup_sha256 is not None

    def test_switch_by_profile_dry_run_writes_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harness = install_harness(tmp_path, monkeypatch)
        harness.config_path.write_bytes(_ORIGINAL)
        runner.invoke(app, create_args("work"))
        result = runner.invoke(app, ["switch", "--profile", "work", "--dry-run"])
        assert result.exit_code == 0
        assert "DRY_RUN" in plain(result.output)
        assert harness.config_path.read_bytes() == _ORIGINAL

    def test_switch_by_unknown_profile_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["switch", "--profile", "missing", "--yes"])
        assert result.exit_code == 1
        assert "no saved profile named" in plain(result.output)

    def test_switch_rejects_profile_plus_provider(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(
            app, ["switch", "--profile", "work", "--provider", PROVIDER_ID, "--model", MODEL_ID]
        )
        assert result.exit_code == 1
        assert "not both" in plain(result.output)

    def test_switch_requires_a_target(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["switch"])
        assert result.exit_code == 1
        assert "provide --profile NAME" in plain(result.output)

    def test_switch_rejects_endpoint_with_profile(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(
            app, ["switch", "--profile", "work", "--endpoint", "http://127.0.0.1:9999"]
        )
        assert result.exit_code == 1
        assert "--endpoint applies" in plain(result.output)


class TestProfileActive:
    def test_active_reports_the_matching_profile(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        config_path = tmp_path / "fake.config.json"
        platform = FakePlatform(config_path, plan_modifies=False)
        install_harness(tmp_path, monkeypatch, platform=platform)
        runner.invoke(app, create_args("work"))
        result = runner.invoke(app, ["profile", "active", "--platform", PLATFORM_ID])
        assert result.exit_code == 0, plain(result.output)
        assert "Active profile: work" in plain(result.output)

    def test_active_detects_a_configuration_changed_outside_modelbridge(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        config_path = tmp_path / "fake.config.json"
        platform = FakePlatform(
            config_path,
            plan_modifies=True,
            active_model_ref="other-provider/other-model",
        )
        install_harness(tmp_path, monkeypatch, platform=platform)
        runner.invoke(app, create_args("work"))
        result = runner.invoke(app, ["profile", "active", "--platform", PLATFORM_ID])
        assert result.exit_code == 1
        output = plain(result.output)
        assert "No saved profile matches" in output
        assert "other-provider/other-model" in output

    def test_active_reports_ambiguity(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        config_path = tmp_path / "fake.config.json"
        platform = FakePlatform(config_path, plan_modifies=False)
        install_harness(tmp_path, monkeypatch, platform=platform)
        runner.invoke(app, create_args("alpha"))
        runner.invoke(app, create_args("beta"))
        result = runner.invoke(app, ["profile", "active", "--platform", PLATFORM_ID])
        assert result.exit_code == 1
        output = plain(result.output)
        assert "Ambiguous" in output
        assert "alpha" in output
        assert "beta" in output

    def test_active_without_profiles_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        install_harness(tmp_path, monkeypatch)
        result = runner.invoke(app, ["profile", "active", "--platform", PLATFORM_ID])
        assert result.exit_code == 1
        assert "No saved profiles target platform" in plain(result.output)

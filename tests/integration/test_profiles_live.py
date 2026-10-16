"""Live integration test: connection profiles, a second real model, and rollback.

Runs the real ``opencode`` binary and a real local Ollama server, but only
against an isolated temporary ``OPENCODE_CONFIG_DIR``: the user's global
OpenCode configuration is never read or written.

The test asserts the full Phase 3 chain: profiles persisted in the store, a
switch between two real models addressed by profile, the recorded backup of the
first configuration, a restore through the transaction engine that returns the
file byte-for-byte, and the stale-configuration detection used by
``profile active``.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from modelbridge.config.paths import AppPaths
from modelbridge.contracts.operation_v1 import (
    BackupReference,
    OperationOutcome,
    OperationType,
    VerificationDepth,
)
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.contracts.provider_v1 import HealthStatus
from modelbridge.core.profiles import ProfileStore
from modelbridge.core.transactions import ConfigurationTransactionEngine
from modelbridge.platforms.opencode.adapter import OpenCodeAdapter
from modelbridge.platforms.opencode.config_file import parse_config_text
from modelbridge.providers.ollama.adapter import OllamaProviderAdapter
from modelbridge.security.audit import AuditLog

_PREFERRED_MODEL = "qwen2.5-coder:7b"


def live_stack(
    tmp_path: Path,
) -> tuple[OllamaProviderAdapter, OpenCodeAdapter, list[str], Path, AppPaths]:
    if shutil.which("opencode") is None:
        pytest.skip("the opencode CLI is not installed; live platform checks need it")
    provider = OllamaProviderAdapter()
    health = provider.health_check()
    if health.status is not HealthStatus.REACHABLE:
        pytest.skip(f"Ollama is not reachable ({health.status.value})")
    model_ids = [model.model_id for model in provider.list_models()]
    if len(model_ids) < 2:
        pytest.skip("this test needs two installed Ollama models to switch between")
    config_dir = tmp_path / "opencode-config"
    config_dir.mkdir()
    (config_dir / "opencode.jsonc").write_text(
        '{\n  "$schema": "https://opencode.ai/config.json"\n}\n', encoding="utf-8"
    )
    platform = OpenCodeAdapter(config_dir=config_dir)
    paths = AppPaths(
        config_dir=tmp_path / "mb-cfg",
        data_dir=tmp_path / "mb-data",
        cache_dir=tmp_path / "mb-cache",
    )
    return provider, platform, model_ids, config_dir, paths


def make_profile(provider: OllamaProviderAdapter, model_id: str, *, name: str) -> ConnectionProfile:
    return ConnectionProfile(
        name=name,
        provider_id="ollama",
        model_id=model_id,
        platform_id="opencode",
        endpoint=provider.discover().endpoint,
    )


def test_profile_switch_between_two_models_and_rollback(tmp_path: Path) -> None:
    provider, platform, model_ids, config_dir, paths = live_stack(tmp_path)
    model_one = _PREFERRED_MODEL if _PREFERRED_MODEL in model_ids else model_ids[0]
    model_two = next(model_id for model_id in model_ids if model_id != model_one)

    store = ProfileStore(paths.profiles_path)
    profile_one = store.add(make_profile(provider, model_one, name=f"ollama/{model_one}"))
    profile_two = store.add(make_profile(provider, model_two, name=f"ollama/{model_two}"))
    # The store survives a fresh instance (process restart).
    reopened = ProfileStore(paths.profiles_path)
    assert [profile.name for profile in reopened.load()] == sorted(
        [profile_one.name, profile_two.name], key=str.casefold
    )

    audit = AuditLog(paths.audit_log_path)
    engine = ConfigurationTransactionEngine(paths=paths, audit=audit)

    first = engine.switch(
        provider=provider,
        platform=platform,
        profile=profile_one,
        approve=lambda *_args: True,
    )
    assert first.result.outcome is OperationOutcome.SUCCESS, (
        first.result.message + " | " + " | ".join(first.result.diagnostics)
    )
    assert first.verification is not None
    assert first.verification.depth is VerificationDepth.LIVE_CONNECTION
    config_path = config_dir / "opencode.jsonc"
    after_first = config_path.read_bytes()
    document = parse_config_text(after_first.decode("utf-8"), path=config_path)
    assert document["model"] == f"ollama/{model_one}"

    second = engine.switch(
        provider=provider,
        platform=platform,
        profile=profile_two,
        approve=lambda *_args: True,
    )
    assert second.result.outcome is OperationOutcome.SUCCESS, (
        second.result.message + " | " + " | ".join(second.result.diagnostics)
    )
    document = parse_config_text(config_path.read_text(encoding="utf-8"), path=config_path)
    assert document["model"] == f"ollama/{model_two}"
    assert second.backups, "the pre-switch configuration must have been backed up"
    backup = second.backups[0]
    assert Path(backup.backup_path).read_bytes() == after_first

    # Restore through the engine: the file must return byte-for-byte.
    restore = engine.restore(
        platform=platform,
        backup=backup,
        approve=lambda _preview: True,
        provider_id="ollama",
        model_id=model_two,
    )
    assert restore.result.outcome is OperationOutcome.SUCCESS, (
        restore.result.message + " | " + " | ".join(restore.result.diagnostics)
    )
    assert config_path.read_bytes() == after_first
    document = parse_config_text(config_path.read_text(encoding="utf-8"), path=config_path)
    assert document["model"] == f"ollama/{model_one}"
    assert restore.pre_restore_backups
    assert Path(restore.pre_restore_backups[0].backup_path).read_bytes() != after_first

    events = audit.events()
    assert [event.operation_type for event in events] == [
        OperationType.CONFIGURATION_APPLY,
        OperationType.CONFIGURATION_APPLY,
        OperationType.CONFIGURATION_ROLLBACK,
    ]
    assert all(event.outcome is OperationOutcome.SUCCESS for event in events)
    assert events[0].profile_id == profile_one.profile_id
    assert events[1].profile_id == profile_two.profile_id
    assert events[2].verification_depth is VerificationDepth.STATIC
    assert events[2].backup_sha256 == restore.pre_restore_backups[0].sha256

    # After the rollback the file is back to the model_one state; this is the
    # matching logic behind ``profile active``.
    assert platform.plan_configuration(profile_one).modifies_files is False
    assert platform.plan_configuration(profile_two).modifies_files is True, (
        "profile two no longer matches after its switch was rolled back"
    )

    # A hand edit made outside ModelBridge is detected (the profile plans a
    # change) instead of being reported as active...
    edited = config_path.read_text(encoding="utf-8").replace(
        f"ollama/{model_one}", "ollama/not-installed:0b"
    )
    config_path.write_text(edited, encoding="utf-8")
    assert platform.plan_configuration(profile_one).modifies_files is True

    # ... and when the file matches the profile again, no change is planned.
    config_path.write_bytes(after_first)
    assert platform.plan_configuration(profile_one).modifies_files is False


def test_restore_of_a_corrupted_backup_fails_safely_live(tmp_path: Path) -> None:
    provider, platform, model_ids, config_dir, paths = live_stack(tmp_path)
    model_one = model_ids[0]
    store = ProfileStore(paths.profiles_path)
    profile = store.add(make_profile(provider, model_one, name="live-one"))
    audit = AuditLog(paths.audit_log_path)
    engine = ConfigurationTransactionEngine(paths=paths, audit=audit)
    switched = engine.switch(
        provider=provider,
        platform=platform,
        profile=profile,
        approve=lambda *_args: True,
    )
    assert switched.result.outcome is OperationOutcome.SUCCESS
    assert switched.backups
    backup: BackupReference = switched.backups[0]
    config_path = config_dir / "opencode.jsonc"
    before = config_path.read_bytes()

    backup_file = Path(backup.backup_path)
    backup_file.write_bytes(backup_file.read_bytes() + b"corruption")

    restore = engine.restore(platform=platform, backup=backup, approve=lambda _p: True)
    assert restore.result.outcome is OperationOutcome.FAILURE
    assert restore.result.user_action_required is True
    assert "integrity check" in restore.result.message
    assert config_path.read_bytes() == before, "no writes after a failed check"

"""Live integration test: Ollama -> OpenClaw configuration transactions.

This test runs the real ``openclaw`` binary and a real local Ollama server,
but only against isolated temporary directories used as the OpenClaw state
directory and configuration path.  The user's global ``~/.openclaw`` state is
never read or written: the adapter passes ``OPENCLAW_STATE_DIR`` and
``OPENCLAW_CONFIG_PATH`` explicitly to every child process.

The child environment deliberately excludes ``OLLAMA_API_KEY``.  An explicit
``models.providers.ollama`` entry makes model references resolvable without
any credential (verified 2026-10-16); these tests assert that end to end, so
keyless operation is a tested property, not an assumption.

Ollama's OpenAI-compatible surface (``http://127.0.0.1:11434/v1``) is used
for the ``openai-compatible`` provider variant; ``api: "openai-completions"``
with the verbatim ``/v1`` root was verified against ``openclaw config
validate`` and ``openclaw models list --plain`` before this suite was written.

Verified against OpenClaw 2026.10.4 (383c124) on Windows, Node 26.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from modelbridge.config.paths import AppPaths
from modelbridge.contracts.operation_v1 import OperationOutcome, VerificationDepth
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.contracts.provider_v1 import EndpointConfig, HealthStatus
from modelbridge.core.transactions import ConfigurationTransactionEngine
from modelbridge.platforms.openclaw.adapter import OpenClawAdapter
from modelbridge.platforms.openclaw.config_file import load_config
from modelbridge.providers.ollama.adapter import OllamaProviderAdapter
from modelbridge.providers.openai_compatible.adapter import OpenAICompatibleProviderAdapter
from modelbridge.security.audit import AuditLog

_OLLAMA_URL = "http://127.0.0.1:11434"
_OLLAMA_OPENAI_URL = "http://127.0.0.1:11434/v1"
_PREFERRED_MODEL = "qwen2.5-coder:7b"


def _approve_change(*_args: object) -> bool:
    """Approve every change; these tests exercise the transaction machinery."""
    return True


def _child_env() -> dict[str, str]:
    """The real process environment with any ``OLLAMA_API_KEY`` removed."""
    return {key: value for key, value in os.environ.items() if key != "OLLAMA_API_KEY"}


def _isolated_platform(
    tmp_path: Path, *, initial_config: str | None = None
) -> tuple[OpenClawAdapter, Path]:
    state_dir = tmp_path / "openclaw-state"
    state_dir.mkdir()
    config_path = tmp_path / "openclaw.json"
    if initial_config is not None:
        config_path.write_text(initial_config, encoding="utf-8")
    platform = OpenClawAdapter(
        config_path=config_path,
        state_dir=state_dir,
        env=_child_env(),
    )
    return platform, config_path


def _engine(tmp_path: Path) -> ConfigurationTransactionEngine:
    paths = AppPaths(
        config_dir=tmp_path / "mb-cfg",
        data_dir=tmp_path / "mb-data",
        cache_dir=tmp_path / "mb-cache",
    )
    return ConfigurationTransactionEngine(paths=paths, audit=AuditLog(paths.audit_log_path))


def live_ollama_stack(
    tmp_path: Path, *, initial_config: str | None = None
) -> tuple[OllamaProviderAdapter, OpenClawAdapter, str, Path]:
    if shutil.which("openclaw") is None:
        pytest.skip("the openclaw CLI is not installed; live platform checks need it")
    provider = OllamaProviderAdapter()
    health = provider.health_check()
    if health.status is not HealthStatus.REACHABLE:
        pytest.skip(f"Ollama is not reachable ({health.status.value})")
    models = provider.list_models()
    if not models:
        pytest.skip("Ollama is running but no models are installed")
    ids = [model.model_id for model in models]
    model_id = _PREFERRED_MODEL if _PREFERRED_MODEL in ids else ids[0]
    platform, config_path = _isolated_platform(tmp_path, initial_config=initial_config)
    return provider, platform, model_id, config_path


def _profile(
    provider: OllamaProviderAdapter | OpenAICompatibleProviderAdapter, model_id: str
) -> ConnectionProfile:
    descriptor = provider.discover()
    return ConnectionProfile(
        name="live openclaw integration",
        provider_id=descriptor.provider_id,
        model_id=model_id,
        platform_id="openclaw",
        endpoint=descriptor.endpoint,
    )


def test_detection_sees_the_real_binary(tmp_path: Path) -> None:
    provider, platform, _model_id, _config_path = live_ollama_stack(tmp_path)
    assert provider.provider_id == "ollama"
    detection = platform.detect()
    assert detection.status.value == "detected"
    assert detection.version is not None


def test_full_switch_transaction_against_real_openclaw(tmp_path: Path) -> None:
    provider, platform, model_id, config_path = live_ollama_stack(tmp_path, initial_config="{}\n")
    profile = _profile(provider, model_id)
    paths = AppPaths(
        config_dir=tmp_path / "mb-cfg",
        data_dir=tmp_path / "mb-data",
        cache_dir=tmp_path / "mb-cache",
    )
    engine = ConfigurationTransactionEngine(paths=paths, audit=AuditLog(paths.audit_log_path))
    outcome = engine.switch(
        provider=provider, platform=platform, profile=profile, approve=_approve_change
    )
    result = outcome.result
    assert result.outcome is OperationOutcome.SUCCESS, (
        result.message + " | " + " | ".join(result.diagnostics)
    )
    assert outcome.verification is not None
    assert outcome.verification.verified is True
    assert outcome.verification.depth is VerificationDepth.LIVE_CONNECTION
    document = load_config(config_path)
    entry = document["models"]["providers"]["ollama"]
    assert entry["baseUrl"] == _OLLAMA_URL
    assert entry["api"] == "ollama"
    assert model_id in [row["id"] for row in entry["models"]]
    assert document["agents"]["defaults"]["model"]["primary"] == f"ollama/{model_id}"
    assert outcome.backups, "the pre-existing configuration must have been backed up"
    events = AuditLog(paths.audit_log_path).events()
    assert len(events) == 1
    assert events[0].outcome is OperationOutcome.SUCCESS
    assert events[0].verification_depth is VerificationDepth.LIVE_CONNECTION


def test_second_switch_is_a_verified_no_op(tmp_path: Path) -> None:
    provider, platform, model_id, _config_path = live_ollama_stack(tmp_path, initial_config="{}\n")
    profile = _profile(provider, model_id)
    engine = _engine(tmp_path)
    first = engine.switch(
        provider=provider, platform=platform, profile=profile, approve=_approve_change
    )
    assert first.result.outcome is OperationOutcome.SUCCESS, first.result.message
    second = engine.switch(
        provider=provider, platform=platform, profile=profile, approve=_approve_change
    )
    assert second.result.outcome is OperationOutcome.SUCCESS, second.result.message
    assert "no changes were required" in second.result.message
    assert second.verification is not None
    assert second.verification.verified is True
    assert second.verification.depth is VerificationDepth.LIVE_CONNECTION
    assert second.backups == ()
    assert second.result.phase_reached.value == "complete"


def test_switch_creates_missing_config_file(tmp_path: Path) -> None:
    provider, platform, model_id, config_path = live_ollama_stack(tmp_path)
    assert not config_path.exists()
    profile = _profile(provider, model_id)
    engine = _engine(tmp_path)
    outcome = engine.switch(
        provider=provider, platform=platform, profile=profile, approve=_approve_change
    )
    result = outcome.result
    assert result.outcome is OperationOutcome.SUCCESS, (
        result.message + " | " + " | ".join(result.diagnostics)
    )
    # The transaction engine's post-apply validation and live verification
    # both ran against the created file, so a working OpenClaw configuration
    # is the tested outcome; the adapter reports which writer was used.
    assert outcome.verification is not None
    assert outcome.verification.verified is True
    assert outcome.verification.depth is VerificationDepth.LIVE_CONNECTION
    document = load_config(config_path)
    entry = document["models"]["providers"]["ollama"]
    assert entry["baseUrl"] == _OLLAMA_URL
    assert model_id in [row["id"] for row in entry["models"]]


def test_openai_compatible_switch_writes_verbatim_v1_root(tmp_path: Path) -> None:
    if shutil.which("openclaw") is None:
        pytest.skip("the openclaw CLI is not installed; live platform checks need it")
    provider = OpenAICompatibleProviderAdapter(endpoint=EndpointConfig(base_url=_OLLAMA_OPENAI_URL))
    health = provider.health_check()
    if health.status is not HealthStatus.REACHABLE:
        pytest.skip(f"Ollama's OpenAI-compatible surface is not reachable ({health.status.value})")
    models = provider.list_models()
    if not models:
        pytest.skip("Ollama's OpenAI-compatible surface lists no models")
    ids = [model.model_id for model in models]
    model_id = _PREFERRED_MODEL if _PREFERRED_MODEL in ids else ids[0]
    platform, config_path = _isolated_platform(tmp_path, initial_config="{}\n")
    profile = _profile(provider, model_id)
    engine = _engine(tmp_path)
    outcome = engine.switch(
        provider=provider, platform=platform, profile=profile, approve=_approve_change
    )
    result = outcome.result
    assert result.outcome is OperationOutcome.SUCCESS, (
        result.message + " | " + " | ".join(result.diagnostics)
    )
    assert outcome.verification is not None
    assert outcome.verification.verified is True
    assert outcome.verification.depth is VerificationDepth.LIVE_CONNECTION
    document = load_config(config_path)
    entry = document["models"]["providers"]["openai-compatible"]
    assert entry["baseUrl"] == _OLLAMA_OPENAI_URL
    assert entry["api"] == "openai-completions"
    assert model_id in [row["id"] for row in entry["models"]]
    assert document["agents"]["defaults"]["model"]["primary"] == f"openai-compatible/{model_id}"


def test_backup_restore_round_trip(tmp_path: Path) -> None:
    provider, platform, model_id, config_path = live_ollama_stack(tmp_path, initial_config="{}\n")
    original = config_path.read_bytes()
    profile = _profile(provider, model_id)
    engine = _engine(tmp_path)
    switched = engine.switch(
        provider=provider, platform=platform, profile=profile, approve=_approve_change
    )
    assert switched.result.outcome is OperationOutcome.SUCCESS, switched.result.message
    assert switched.backups, "the pre-existing configuration must have been backed up"
    restore = engine.restore(
        platform=platform,
        backup=switched.backups[0],
        approve=lambda _preview: True,
    )
    assert restore.result.outcome is OperationOutcome.SUCCESS, (
        restore.result.message + " | " + " | ".join(restore.result.diagnostics)
    )
    assert restore.pre_restore_backups, "the state being replaced must be backed up again"
    assert config_path.read_bytes() == original

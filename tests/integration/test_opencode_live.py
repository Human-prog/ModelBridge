"""Live integration test: Ollama -> OpenCode configuration transaction.

This test runs the real ``opencode`` binary and a real local Ollama server, but
only against an isolated temporary ``OPENCODE_CONFIG_DIR``.  The user's global
OpenCode configuration is never read or written.

The test asserts the full pipeline: detect, plan, approval, backup, apply,
post-validation and live verification through ``opencode models``.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from modelbridge.config.paths import AppPaths
from modelbridge.contracts.operation_v1 import OperationOutcome, VerificationDepth
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.contracts.provider_v1 import HealthStatus
from modelbridge.core.transactions import ConfigurationTransactionEngine
from modelbridge.platforms.opencode.adapter import OpenCodeAdapter
from modelbridge.platforms.opencode.config_file import parse_config_text
from modelbridge.providers.ollama.adapter import OllamaProviderAdapter
from modelbridge.security.audit import AuditLog

_PREFERRED_MODEL = "qwen2.5-coder:7b"


def live_stack(tmp_path: Path) -> tuple[OllamaProviderAdapter, OpenCodeAdapter, str, Path]:
    if shutil.which("opencode") is None:
        pytest.skip("the opencode CLI is not installed; live platform checks need it")
    provider = OllamaProviderAdapter()
    health = provider.health_check()
    if health.status is not HealthStatus.REACHABLE:
        pytest.skip(f"Ollama is not reachable ({health.status.value})")
    models = provider.list_models()
    if not models:
        pytest.skip("Ollama is running but no models are installed")
    ids = [model.model_id for model in models]
    model_id = _PREFERRED_MODEL if _PREFERRED_MODEL in ids else ids[0]
    config_dir = tmp_path / "opencode-config"
    config_dir.mkdir()
    (config_dir / "opencode.jsonc").write_text(
        '{\n  "$schema": "https://opencode.ai/config.json"\n}\n', encoding="utf-8"
    )
    platform = OpenCodeAdapter(config_dir=config_dir)
    return provider, platform, model_id, config_dir


def test_detection_sees_the_real_binary(tmp_path: Path) -> None:
    provider, platform, _model_id, _config_dir = live_stack(tmp_path)
    assert provider.provider_id == "ollama"
    detection = platform.detect()
    assert detection.status.value == "detected"
    assert detection.version is not None


def test_full_switch_transaction_against_real_opencode(tmp_path: Path) -> None:
    provider, platform, model_id, config_dir = live_stack(tmp_path)
    descriptor = provider.discover()
    profile = ConnectionProfile(
        name="live integration",
        provider_id="ollama",
        model_id=model_id,
        platform_id="opencode",
        endpoint=descriptor.endpoint,
    )
    paths = AppPaths(
        config_dir=tmp_path / "mb-cfg",
        data_dir=tmp_path / "mb-data",
        cache_dir=tmp_path / "mb-cache",
    )
    engine = ConfigurationTransactionEngine(paths=paths, audit=AuditLog(paths.audit_log_path))
    outcome = engine.switch(
        provider=provider,
        platform=platform,
        profile=profile,
        approve=lambda *_args: True,
    )
    result = outcome.result
    assert result.outcome is OperationOutcome.SUCCESS, (
        result.message + " | " + " | ".join(result.diagnostics)
    )
    assert outcome.verification is not None
    assert outcome.verification.verified is True
    assert outcome.verification.depth is VerificationDepth.LIVE_CONNECTION
    config_path = config_dir / "opencode.jsonc"
    document = parse_config_text(config_path.read_text(encoding="utf-8"), path=config_path)
    assert document["model"] == f"ollama/{model_id}"
    assert model_id in document["provider"]["ollama"]["models"]
    assert outcome.backups, "the pre-existing configuration must have been backed up"
    events = AuditLog(paths.audit_log_path).events()
    assert len(events) == 1
    assert events[0].outcome is OperationOutcome.SUCCESS
    assert events[0].verification_depth is VerificationDepth.LIVE_CONNECTION

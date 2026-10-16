"""Live integration tests against a real, locally running Ollama server.

These tests connect to ``http://127.0.0.1:11434`` for real.  When no server is
reachable they skip with an explicit reason instead of failing.  They are the
only place in the suite that creates real provider connections: mocked tests
are never proof of provider integration.
"""

from __future__ import annotations

import pytest

from modelbridge.contracts.provider_v1 import HealthStatus
from modelbridge.core.errors import UnknownModelError
from modelbridge.providers.ollama.adapter import OllamaProviderAdapter


def reachable_adapter() -> OllamaProviderAdapter:
    adapter = OllamaProviderAdapter()
    health = adapter.health_check()
    if health.status is not HealthStatus.REACHABLE:
        pytest.skip(f"Ollama is not reachable ({health.status.value}): {health.message}")
    return adapter


def test_health_check_reports_ollama() -> None:
    adapter = reachable_adapter()
    health = adapter.health_check()
    assert health.status is HealthStatus.REACHABLE


def test_list_models_returns_real_descriptors() -> None:
    adapter = reachable_adapter()
    models = adapter.list_models()
    if not models:
        pytest.skip("Ollama is running but no models are installed")
    for model in models:
        assert model.model_id
        assert model.provider_id == "ollama"


def test_describe_model_round_trips_a_real_model() -> None:
    adapter = reachable_adapter()
    models = adapter.list_models()
    if not models:
        pytest.skip("Ollama is running but no models are installed")
    target = models[0].model_id
    descriptor = adapter.describe_model(target)
    assert descriptor.model_id == target
    assert descriptor.provider_id == "ollama"


def test_describe_unknown_model_raises() -> None:
    adapter = reachable_adapter()
    with pytest.raises(UnknownModelError):
        adapter.describe_model("modelbridge-model-that-does-not-exist:0b")

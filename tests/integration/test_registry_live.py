"""Live integration test: the discovery registry against a real Ollama server.

These tests connect to ``http://127.0.0.1:11434`` for real and write only into
a temporary directory.  When no server is reachable they skip with an explicit
reason instead of failing.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from modelbridge.contracts.provider_v1 import (
    CapabilityState,
    EndpointConfig,
    HealthStatus,
    ModelCapability,
)
from modelbridge.core.models import ModelRegistry
from modelbridge.providers.ollama.adapter import OllamaProviderAdapter


def live_adapter() -> OllamaProviderAdapter:
    adapter = OllamaProviderAdapter()
    health = adapter.health_check()
    if health.status is not HealthStatus.REACHABLE:
        pytest.skip(f"Ollama is not reachable ({health.status.value}): {health.message}")
    return adapter


def test_live_refresh_is_incremental_and_persistent(tmp_path: Path) -> None:
    adapter = live_adapter()
    store = ModelRegistry(tmp_path / "models.json")

    first = store.refresh([adapter])
    assert first.succeeded, [result.error for result in first.failed]
    added, updated, unchanged, stale = first.totals()
    records = store.load()
    assert added == len(records) >= 1
    assert (updated, unchanged, stale) == (0, 0, 0)

    for record in records:
        assert record.provider_id == "ollama"
        assert record.source == "ollama @ http://127.0.0.1:11434"
        assert record.first_seen_at == record.last_seen_at == first.refreshed_at
        assert not record.stale
    # The Ollama adapter reports some capabilities as UNKNOWN - absence of
    # knowledge must survive the registry round trip unchanged.
    assert any(
        record.capabilities.state_of(capability) is CapabilityState.UNKNOWN
        for record in records
        for capability in ModelCapability
    )

    second = store.refresh([adapter])
    assert second.succeeded, [result.error for result in second.failed]
    assert second.totals() == (0, 0, len(records), 0)

    # A fresh process (new store instance) reads identical records.
    reopened = ModelRegistry(store.path).load()
    assert [record.model_id for record in reopened] == [record.model_id for record in records]
    assert [record.fingerprint for record in reopened] == [record.fingerprint for record in records]

    # Recorded facts match what the provider reports right now.
    descriptors = {descriptor.model_id: descriptor for descriptor in adapter.list_models()}
    for record in reopened:
        descriptor = descriptors[record.model_id]
        assert record.model_id == descriptor.model_id  # verbatim, never normalised
        assert record.size_bytes == descriptor.size_bytes
        assert record.digest == descriptor.digest
        assert record.capabilities.capabilities == descriptor.capabilities.capabilities


def test_live_outage_marks_records_stale_without_deleting(tmp_path: Path) -> None:
    """A real connection refusal (dead endpoint) must stale, not delete."""
    adapter = live_adapter()
    store = ModelRegistry(tmp_path / "models.json")
    store.refresh([adapter])
    before = store.load()
    assert before

    dead_endpoint = OllamaProviderAdapter(
        endpoint=EndpointConfig(base_url="http://127.0.0.1:9", timeout_seconds=2)
    )
    report = store.refresh([dead_endpoint])
    assert report.failed
    failed = report.failed[0]
    assert failed.error is not None
    assert failed.marked_stale
    after = store.load()
    assert len(after) == len(before)
    for old, new in zip(before, after, strict=True):
        assert new.model_id == old.model_id
        assert new.stale is True
        assert new.stale_reason is not None
        assert "could not be refreshed" in new.stale_reason
        assert new.fingerprint == old.fingerprint  # facts untouched by an outage
        assert new.last_seen_at == old.last_seen_at

    # When the provider returns, the stale flags clear and history survives.
    store.refresh([adapter])
    for old, revived in zip(before, store.load(), strict=True):
        assert revived.stale is False
        assert revived.stale_reason is None
        assert revived.first_seen_at == old.first_seen_at

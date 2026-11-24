"""Unit tests: durable model discovery registry semantics (Phase 4).

Converted from pytest to stdlib unittest so the suite runs without
third-party packages (pytest is not installed in this environment).
"""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

import pytest

from modelbridge.contracts.model_v1 import ModelRecord
from modelbridge.contracts.provider_v1 import CapabilityState, HealthStatus, ModelCapability
from modelbridge.core.errors import (
    ModelRegistryError,
    ProviderUnreachableError,
    UnknownModelError,
)
from modelbridge.core.models import ModelRegistry
from tests.fixtures.factories import make_capabilities, make_health, make_model
from tests.fixtures.fake_adapters import MODEL_ID, FakeProvider

_T1 = datetime(2026, 2, 1, 12, 0, 0, tzinfo=UTC)
_T2 = datetime(2026, 2, 2, 12, 0, 0, tzinfo=UTC)


class SecondProvider(FakeProvider):
    """A second provider identity for multi-provider refresh tests."""

    provider_id = "second-provider"
    display_name = "Second Provider"


class TestPersistence(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "models.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def registry(self) -> ModelRegistry:
        return ModelRegistry(self.path)

    def test_missing_file_loads_as_empty(self) -> None:
        assert self.registry().load() == []

    def test_save_and_load_round_trip(self) -> None:
        store = self.registry()
        report = store.refresh([FakeProvider()], now=_T1)
        assert report.succeeded
        assert not report.failed
        records = store.load()
        assert len(records) == 1
        record = records[0]
        assert record.model_id == MODEL_ID
        assert record.provider_id == "fake-provider"
        assert record.first_seen_at == _T1
        assert record.last_seen_at == _T1
        assert record.source == "fake-provider @ http://127.0.0.1:11434"
        assert not record.stale

    def test_file_is_a_versioned_document_with_trailing_newline(self) -> None:
        store = self.registry()
        store.refresh([FakeProvider()], now=_T1)
        text = store.path.read_text(encoding="utf-8")
        assert text.endswith("\n")
        document = json.loads(text)
        assert document["schema_version"] == 1
        assert len(document["models"]) == 1

    def test_records_are_ordered_by_provider_and_model(self) -> None:
        store = self.registry()
        models = [
            make_model(provider_id="fake-provider", model_id="zzz"),
            make_model(provider_id="fake-provider", model_id="aaa"),
        ]
        store.refresh([FakeProvider(models=models)], now=_T1)
        assert [record.model_id for record in store.load()] == ["aaa", "zzz"]

    def test_corrupt_file_is_detected_with_rebuild_guidance(self) -> None:
        store = self.registry()
        store.path.write_text("{not json", encoding="utf-8")
        with pytest.raises(ModelRegistryError) as cm:
            store.load()
        message = str(cm.value)
        assert str(store.path) in message
        assert "not a valid model registry" in message
        assert "models refresh" in message
        # The broken file is never overwritten implicitly.
        assert store.path.read_text(encoding="utf-8") == "{not json"

    def test_refresh_refuses_to_run_on_a_corrupt_registry(self) -> None:
        store = self.registry()
        store.path.write_text("{not json", encoding="utf-8")
        with pytest.raises(ModelRegistryError):
            store.refresh([FakeProvider()], now=_T1)

    def test_hand_added_duplicate_entries_are_rejected(self) -> None:
        store = self.registry()
        store.refresh([FakeProvider()], now=_T1)
        document = json.loads(store.path.read_text(encoding="utf-8"))
        document["models"].append(document["models"][0])
        store.path.write_text(json.dumps(document), encoding="utf-8")
        with pytest.raises(ModelRegistryError) as cm:
            store.load()
        assert "duplicate registry entry" in str(cm.value)

    def test_non_utf8_file_is_rejected(self) -> None:
        store = self.registry()
        store.path.write_bytes(b"\xff\xfe\x00")
        with pytest.raises(ModelRegistryError) as cm:
            store.load()
        assert "not valid UTF-8" in str(cm.value)

    def test_file_where_directory_should_be_is_a_read_failure(self) -> None:
        blocker = Path(self._tmp.name) / "blocker"
        blocker.write_text("this file is in the way", encoding="utf-8")
        store = ModelRegistry(blocker / "models.json")
        with pytest.raises(ModelRegistryError) as cm:
            store.load()
        assert "cannot be read" in str(cm.value)

    def test_saving_duplicates_is_refused(self) -> None:
        store = self.registry()
        rec = ModelRecord(
            model_id="duplicate",
            provider_id="fake-provider",
            source="test",
            fingerprint="b" * 64,
            first_seen_at=_T1,
            last_seen_at=_T1,
        )
        with pytest.raises(ModelRegistryError) as cm:
            store.save([rec, rec])
        assert "refusing to save" in str(cm.value)


class TestRefresh(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "models.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def registry(self) -> ModelRegistry:
        return ModelRegistry(self.path)

    def test_first_refresh_adds_and_second_is_incremental(self) -> None:
        store = self.registry()
        provider = FakeProvider()
        first = store.refresh([provider], now=_T1)
        assert first.totals() == (1, 0, 0, 0)
        second = store.refresh([provider], now=_T2)
        assert second.totals() == (0, 0, 1, 0)
        record = store.load()[0]
        assert record.first_seen_at == _T1
        assert record.last_seen_at == _T2

    def test_changed_facts_update_the_record(self) -> None:
        store = self.registry()
        store.refresh([FakeProvider()], now=_T1)
        changed = make_model(
            provider_id="fake-provider",
            model_id=MODEL_ID,
            attributes={"quantization_level": "Q8_0"},
        )
        report = store.refresh([FakeProvider(model=changed)], now=_T2)
        assert report.totals() == (0, 1, 0, 0)
        record = store.load()[0]
        assert record.attributes["quantization_level"] == "Q8_0"
        assert record.first_seen_at == _T1  # identity facts are preserved
        assert record.last_seen_at == _T2

    def test_model_no_longer_listed_is_marked_stale_not_deleted(self) -> None:
        store = self.registry()
        store.refresh([FakeProvider()], now=_T1)
        report = store.refresh([FakeProvider(models=[])], now=_T2)
        assert report.totals() == (0, 0, 0, 1)
        record = store.load()[0]
        assert record.stale
        assert record.stale_reason is not None
        assert "not listed by provider 'fake-provider'" in record.stale_reason
        assert record.first_seen_at == _T1

    def test_second_missing_refresh_does_not_re_mark(self) -> None:
        store = self.registry()
        store.refresh([FakeProvider()], now=_T1)
        store.refresh([FakeProvider(models=[])], now=_T2)
        report = store.refresh([FakeProvider(models=[])], now=_T2)
        assert report.totals() == (0, 0, 0, 0)

    def test_returning_model_clears_stale(self) -> None:
        store = self.registry()
        store.refresh([FakeProvider()], now=_T1)
        store.refresh([FakeProvider(models=[])], now=_T2)
        report = store.refresh([FakeProvider()], now=_T2)
        assert report.totals() == (0, 0, 1, 0)
        record = store.load()[0]
        assert not record.stale
        assert record.stale_reason is None

    def test_provider_outage_marks_stale_and_keeps_facts(self) -> None:
        store = self.registry()
        store.refresh([FakeProvider()], now=_T1)
        before = store.load()[0]
        offline = FakeProvider(
            health=make_health(status=HealthStatus.UNREACHABLE, message="refused")
        )
        report = store.refresh([offline], now=_T2)
        assert not report.succeeded
        assert len(report.failed) == 1
        assert report.failed[0].error is not None
        assert "refused" in report.failed[0].error
        assert report.totals() == (0, 0, 0, 1)
        after = store.load()[0]
        assert after.stale
        assert after.stale_reason is not None
        assert "could not be refreshed" in after.stale_reason
        # Facts are untouched by an outage.
        assert after.fingerprint == before.fingerprint
        assert after.size_bytes == before.size_bytes
        assert after.last_seen_at == before.last_seen_at

    def test_listing_failure_is_an_outage_too(self) -> None:
        store = self.registry()
        store.refresh([FakeProvider()], now=_T1)
        broken = FakeProvider(list_error=ProviderUnreachableError("fake-provider", "socket closed"))
        report = store.refresh([broken], now=_T2)
        assert report.failed
        error = report.failed[0].error
        assert error is not None
        assert "socket closed" in error
        assert store.load()[0].stale

    def test_outage_with_empty_registry_creates_no_file(self) -> None:
        store = self.registry()
        offline = FakeProvider(health=make_health(status=HealthStatus.TIMEOUT))
        report = store.refresh([offline], now=_T1)
        assert report.failed
        assert not store.path.exists()

    def test_absent_capabilities_remain_unknown_after_refresh(self) -> None:
        store = self.registry()
        provider = FakeProvider(
            model=make_model(
                provider_id="fake-provider",
                model_id=MODEL_ID,
                capabilities=make_capabilities(streaming="supported"),
            )
        )
        store.refresh([provider], now=_T1)
        record = store.load()[0]
        assert record.capabilities.state_of(ModelCapability.STREAMING) is CapabilityState.SUPPORTED
        assert record.capabilities.state_of(ModelCapability.VISION) is CapabilityState.UNKNOWN

    def test_model_ids_are_verbatim(self) -> None:
        exotic = "Library/Some:Model-Q4_K_M@v2"
        provider = FakeProvider(models=[make_model(provider_id="fake-provider", model_id=exotic)])
        store = self.registry()
        store.refresh([provider], now=_T1)
        assert store.load()[0].model_id == exotic
        assert exotic in store.path.read_text(encoding="utf-8")

    def test_multi_provider_refresh_merges_and_reports_per_provider(self) -> None:
        store = self.registry()
        first = FakeProvider()
        second = SecondProvider(
            models=[make_model(provider_id="second-provider", model_id="second-model")]
        )
        report = store.refresh([first, second], now=_T1)
        assert [result.provider_id for result in report.succeeded] == [
            "fake-provider",
            "second-provider",
        ]
        records = store.load()
        assert [(record.provider_id, record.model_id) for record in records] == [
            ("fake-provider", MODEL_ID),
            ("second-provider", "second-model"),
        ]

    def test_partial_failure_still_records_the_reachable_provider(self) -> None:
        store = self.registry()
        good = FakeProvider()
        bad = SecondProvider(health=make_health(status=HealthStatus.UNREACHABLE))
        report = store.refresh([good, bad], now=_T1)
        assert [result.provider_id for result in report.succeeded] == ["fake-provider"]
        assert [result.provider_id for result in report.failed] == ["second-provider"]
        assert [record.provider_id for record in store.load()] == ["fake-provider"]


class TestFind(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "models.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def registry(self) -> ModelRegistry:
        return ModelRegistry(self.path)

    def test_finds_the_exact_entry(self) -> None:
        store = self.registry()
        store.refresh([FakeProvider()], now=_T1)
        record = store.find("fake-provider", MODEL_ID)
        assert record.model_id == MODEL_ID

    def test_unknown_model_raises(self) -> None:
        store = self.registry()
        with pytest.raises(UnknownModelError):
            store.find("fake-provider", "missing")


if __name__ == "__main__":
    unittest.main()

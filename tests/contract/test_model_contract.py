"""Contract tests: model registry document and records (schema version 1)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from modelbridge.contracts.model_v1 import ModelRecord, ModelRegistryDocument
from modelbridge.contracts.provider_v1 import CapabilityState, ModelCapability

_NOW = datetime(2026, 1, 1, tzinfo=UTC)
_FINGERPRINT = "a" * 64


def make_record(**overrides: object) -> ModelRecord:
    defaults: dict[str, object] = {
        "model_id": "qwen2.5-coder:7b",
        "provider_id": "ollama",
        "source": "ollama @ http://127.0.0.1:11434",
        "fingerprint": _FINGERPRINT,
        "first_seen_at": _NOW,
        "last_seen_at": _NOW,
    }
    return ModelRecord.model_validate({**defaults, **overrides})


class TestModelRecord:
    def test_round_trip(self) -> None:
        record = make_record(display_name="Qwen Coder", size_bytes=4096)
        restored = ModelRecord.model_validate_json(record.model_dump_json())
        assert restored == record
        assert restored.schema_version == 1

    def test_defaults_are_conservative(self) -> None:
        record = make_record()
        assert record.stale is False
        assert record.stale_reason is None
        assert record.capabilities.capabilities == {}

    def test_rejects_blank_model_id(self) -> None:
        with pytest.raises(ValidationError):
            make_record(model_id="   ")

    def test_rejects_extra_fields(self) -> None:
        with pytest.raises(ValidationError):
            ModelRecord.model_validate(
                {
                    "model_id": "m",
                    "provider_id": "p",
                    "source": "s",
                    "fingerprint": _FINGERPRINT,
                    "first_seen_at": _NOW,
                    "last_seen_at": _NOW,
                    "unexpected": True,
                }
            )

    def test_rejects_non_hex_fingerprint(self) -> None:
        with pytest.raises(ValidationError):
            make_record(fingerprint="not-a-fingerprint")

    def test_rejects_last_seen_before_first_seen(self) -> None:
        with pytest.raises(ValidationError, match="last_seen_at"):
            make_record(last_seen_at=datetime(2025, 12, 31, tzinfo=UTC))

    def test_stale_reason_requires_stale(self) -> None:
        with pytest.raises(ValidationError, match="stale_reason requires stale"):
            make_record(stale=False, stale_reason="provider outage")
        record = make_record(stale=True, stale_reason="provider outage")
        assert record.stale_reason == "provider outage"

    def test_absent_capabilities_stay_unknown(self) -> None:
        record = make_record()
        assert record.capabilities.state_of(ModelCapability.VISION) is CapabilityState.UNKNOWN


class TestModelRegistryDocument:
    def test_round_trip(self) -> None:
        document = ModelRegistryDocument(
            models=(
                make_record(),
                make_record(provider_id="other", model_id="llama3.2:1b"),
            )
        )
        restored = ModelRegistryDocument.model_validate_json(document.model_dump_json())
        assert restored == document
        assert restored.schema_version == 1

    def test_empty_document_is_valid(self) -> None:
        assert ModelRegistryDocument().models == ()

    def test_rejects_duplicate_entries(self) -> None:
        with pytest.raises(ValidationError, match="duplicate registry entry"):
            ModelRegistryDocument(models=(make_record(), make_record()))

    def test_same_model_from_two_providers_is_allowed(self) -> None:
        document = ModelRegistryDocument(
            models=(
                make_record(model_id="shared-name", provider_id="provider-a"),
                make_record(model_id="shared-name", provider_id="provider-b"),
            )
        )
        assert len(document.models) == 2

    def test_preserves_model_ids_verbatim(self) -> None:
        exotic = "Library/Some:Model-Q4_K_M@v2"
        document = ModelRegistryDocument(models=(make_record(model_id=exotic),))
        assert document.models[0].model_id == exotic
        restored = ModelRegistryDocument.model_validate_json(document.model_dump_json())
        assert restored.models[0].model_id == exotic

    def test_rejects_extra_fields(self) -> None:
        with pytest.raises(ValidationError):
            ModelRegistryDocument.model_validate(
                {"schema_version": 1, "models": [], "unexpected": True}
            )

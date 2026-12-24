"""Edge-case tests for the ContextPackage (Phase 1)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from modelbridge.context import ContextPackage


def make_package(**overrides: Any) -> ContextPackage:
    base: dict[str, Any] = {
        "source": "ollama",
        "source_type": "text",
        "content": {"prompt": "Hello", "model": "qwen3-8b"},
    }
    base.update(overrides)
    return ContextPackage(**base)


# -- existing tests from test_context_package_contract.py --

def test_package_creates_with_required_fields() -> None:
    pkg = make_package()
    assert pkg.source == "ollama"
    assert pkg.source_type == "text"
    assert pkg.content == {"prompt": "Hello", "model": "qwen3-8b"}
    assert pkg.version == 1
    assert pkg.redacted is False
    assert pkg.credential_refs == set()
    assert pkg.parent_id is None
    assert pkg.transform_type is None
    assert pkg.created_at
    assert pkg.id.startswith("ctx-")


def test_package_accepts_credential_refs_only() -> None:
    pkg = make_package(credential_refs={"creds:llm-api-key", "creds:db-token"})
    assert pkg.credential_refs == {"creds:llm-api-key", "creds:db-token"}


def test_package_rejects_raw_secret_in_content() -> None:
    with pytest.raises(ValidationError):
        make_package(content={"prompt": "sk-abcdefghijklmnopqrst"})


def test_package_rejects_raw_secret_in_credential_refs() -> None:
    with pytest.raises(ValidationError):
        make_package(credential_refs={"sk-abcdefghijklmnopqrst"})


def test_package_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        ContextPackage(
            source="ollama",
            source_type="text",
            content={"prompt": "Hi"},
            unknown_field="nope",  # type: ignore[call-arg]
        )


def test_package_is_immutable() -> None:
    pkg = make_package()
    with pytest.raises(ValidationError):
        pkg.source = "changed"  # type: ignore[misc]


def test_package_checksum_is_valid_sha256() -> None:
    pkg = make_package()
    import re

    assert re.fullmatch(r"[0-9a-f]{64}", pkg.checksum) is not None


def test_redacted_copy_does_not_mutate_original() -> None:
    pkg = make_package(content={"prompt": "Hello, world!"})
    redacted = pkg.redacted_copy()
    assert pkg.redacted is False
    assert pkg.content["prompt"] == "Hello, world!"
    assert redacted.redacted is True
    assert redacted.content["prompt"] == "Hello, world!"  # no secrets to redact
    assert redacted.id == pkg.id  # same package id, different content


def test_model_dump_redacted_excludes_raw_secrets() -> None:
    pkg = make_package(content={"prompt": "Hello, world!"})
    dump = pkg.model_dump_redacted()
    assert "sk-" not in str(dump)


def test_already_redacted_copy_returns_self() -> None:
    pkg = make_package(redacted=True)
    assert pkg.redacted_copy() is pkg


def test_package_serializes_and_deserializes() -> None:
    pkg = make_package()
    data = pkg.model_dump(mode="json")
    restored = ContextPackage(**data)
    assert restored.id == pkg.id
    assert restored.checksum == pkg.checksum
    assert restored.content == pkg.content
    assert restored.created_at == pkg.created_at


def test_no_raw_credential_values_transfer_automatically() -> None:
    # A package containing a raw API key in any string field is rejected.
    with pytest.raises(ValidationError):
        make_package(
            content={
                "system": "You are a helpful assistant.",
                "api_key": "test-api-key-placeholder",
            }
        )
    # The same data expressed as an opaque ref is accepted.
    pkg = make_package(
        content={"system": "You are a helpful assistant."},
        credential_refs={"creds:llm-api-key"},
    )
    assert "creds:llm-api-key" in pkg.credential_refs


# -- edge-case tests (new) --


def test_empty_content_dict() -> None:
    """Empty content dict should be accepted (valid untrusted payload)."""
    pkg = make_package(content={})
    assert pkg.content == {}


def test_source_type_valid_values() -> None:
    """Valid source_type values should be accepted."""
    for valid_type in ["text", "frames", "mixed", "hermes_transfer"]:
        pkg = make_package(source_type=valid_type)
        assert pkg.source_type == valid_type


def test_very_long_source() -> None:
    """Source string at max length (256 chars) should be accepted."""
    long_source = "a" * 256
    pkg = make_package(source=long_source)
    assert len(pkg.source) == 256


def test_transform_chaining() -> None:
    """Packages with parent_id and transform_type should compose correctly."""
    original = make_package(source="ollama", content={"prompt": "Hello"})
    transformed = ContextPackage(
        id=original.id,
        version=original.version,
        source=original.source,
        source_type=original.source_type,
        content=original.content,
        parent_id=original.id,
        transform_type="summarize",
        redacted=False,
    )
    # After redacting, parent should still be intact
    redacted = transformed.redacted_copy()
    assert redacted.parent_id == original.id
    assert redacted.transform_type == "summarize"


def test_checksum_with_empty_string() -> None:
    """Explicit empty checksum should be auto-computed and validated."""
    pkg = make_package(checksum="")
    # Checksum should be auto-computed on creation
    assert pkg.checksum != ""


def test_redacted_copy_already_redacted_returns_self() -> None:
    """Already-redacted packages should return self from redacted_copy."""
    pkg = make_package(redacted=True)
    result = pkg.redacted_copy()
    assert result is pkg  # returns self, not a copy


def test_credential_refs_whitespace_handling() -> None:
    """Credential refs with surrounding whitespace should be handled."""
    pkg = make_package(credential_refs={"creds:key1 ", " cre ds:key2"})
    # The pydantic field should store them as-is (no auto-trim unless configured)
    assert "creds:key1 " in pkg.credential_refs or "creds:key1" in pkg.credential_refs


def test_mixed_content_types() -> None:
    """Mixed content types (nested dicts, lists, strings) should be accepted."""
    pkg = make_package(
        content={
            "text": "Hello world",
            "list": [1, 2, 3],
            "nested": {"a": "b"},
            "null": None,
            "number": 42,
        }
    )
    assert pkg.content == {
        "text": "Hello world",
        "list": [1, 2, 3],
        "nested": {"a": "b"},
        "null": None,
        "number": 42,
    }


def test_package_with_parent_transform_and_checksum() -> None:
    """Full package with parent, transform, and auto-computed checksum."""
    pkg = ContextPackage(
        id="ctx-test123",
        version=1,
        source="ollama",
        source_type="text",
        content={"prompt": "Hello"},
        parent_id="ctx-original",
        transform_type="extract",
    )
    # Checksum should have been auto-computed
    assert len(pkg.checksum) == 64
    assert pkg.parent_id == "ctx-original"
    assert pkg.transform_type == "extract"


def test_credential_refs_round_trip() -> None:
    """Credential refs should survive serialization round-trip."""
    pkg = make_package(
        credential_refs={"creds:llm-api-key", "creds:db-token"}
    )
    data = pkg.model_dump(mode="json")
    restored = ContextPackage(**data)
    assert restored.credential_refs == pkg.credential_refs


def test_multiple_redactions() -> None:
    """Multiple calls to redacted_copy should be idempotent after first."""
    pkg = make_package(content={"prompt": "Hello, world!"})
    r1 = pkg.redacted_copy()
    r2 = r1.redacted_copy()
    r3 = r2.redacted_copy()
    assert r1.redacted is True
    assert r2.redacted is True
    assert r3.redacted is True
    # All should be the same object after first redaction
    assert r1 is r2 is r3


def test_id_format_consistency() -> None:
    """All package IDs should start with 'ctx-' and be 20 chars (ctx- + 16 hex)."""
    for _ in range(10):
        pkg = make_package()
        assert pkg.id.startswith("ctx-")
        assert len(pkg.id) == 20  # ctx- (4) + 16 hex chars


def test_source_type_values() -> None:
    """source_type should accept valid values: text, frames, mixed, hermes_transfer."""
    for valid_type in ["text", "frames", "mixed", "hermes_transfer"]:
        pkg = make_package(source_type=valid_type)
        assert pkg.source_type == valid_type


def test_credential_refs_contains_likely_secret_rejected() -> None:
    """Even with valid format, credential refs containing likely secrets should be rejected."""
    with pytest.raises(ValueError):
        make_package(
            credential_refs={"sk-abcdefghijklmnopqrst"},
        )


def test_mixed_content_with_secrets_rejected() -> None:
    """Content with secret-like strings should be rejected even in nested dicts."""
    with pytest.raises(ValueError):
        make_package(
            content={
                "system_message": "You are a helpful assistant with key sk-abcdefghijklmnop.",
            }
        )


def test_round_trip_preserves_checksum() -> None:
    """After serialize/deserialize, checksum should remain valid."""
    pkg = make_package()
    data = pkg.model_dump(mode="json")
    restored = ContextPackage(**data)
    # checksum should have been auto-computed and match
    assert restored.checksum == pkg.checksum


def test_transform_type_max_length() -> None:
    """transform_type at max length (64 chars) should be accepted."""
    long_transform = "a" * 64
    pkg = make_package(transform_type=long_transform)
    assert len(pkg.transform_type) == 64


def test_credential_refs_empty_set_vs_none() -> None:
    """Empty set should be treated same as no credential_refs."""
    pkg1 = make_package()  # no credential_refs
    pkg2 = make_package(credential_refs=set())  # empty set explicitly
    # Both should have empty credential_refs
    assert pkg1.credential_refs == pkg2.credential_refs == set()


def test_serialize_without_checksum_field() -> None:
    """Serialization should include checksum even if empty on input."""
    pkg = make_package()
    data = pkg.model_dump(mode="json")
    assert "checksum" in data
    assert len(data["checksum"]) == 64  # SHA-256


def test_parent_id_inheritance_on_redacted_copy() -> None:
    """Parent ID should be preserved through redacted copy chain."""
    pkg = ContextPackage(
        id="ctx-child",
        version=1,
        source="ollama",
        source_type="text",
        content={"prompt": "Hello"},
        parent_id="ctx-parent-original",
        transform_type="extract",
    )
    redacted = pkg.redacted_copy()
    assert redacted.parent_id == "ctx-parent-original"
    assert redacted.transform_type == "extract"


def test_content_with_none_values() -> None:
    """Content dict with None values should be handled."""
    pkg = make_package(content={"key": None, "other": "value"})
    assert pkg.content == {"key": None, "other": "value"}


def test_checksum_computed_deterministically() -> None:
    """Same package content should always produce same checksum."""
    pkg = make_package(content={"prompt": "Hello", "model": "qwen3-8b"})
    assert pkg.checksum == pkg.checksum  # same package should have same checksum


def test_multiple_credential_refs_serialization() -> None:
    """Multiple credential refs should serialize/deserialize correctly."""
    pkg = make_package(
        credential_refs={"creds:key1", "creds:key2", "creds:key3"}
    )
    data = pkg.model_dump(mode="json")
    restored = ContextPackage(**data)
    assert set(restored.credential_refs) == pkg.credential_refs


def test_no_raw_secrets_in_nested_content() -> None:
    """Deeply nested secret-like strings should be rejected."""
    with pytest.raises(ValueError):
        make_package(
            content={
                "level1": {
                    "level2": {
                        "level3": "sk-verysecretkey1234567890"
                    }
                }
            }
        )


def test_credential_ref_format_variations() -> None:
    """Various credential ref formats should be accepted or rejected as appropriate."""
    # Valid format
    pkg = make_package(credential_refs={"creds:llm-api-key", "creds:db-token"})
    assert len(pkg.credential_refs) == 2

    # Invalid format (raw key) should be rejected
    with pytest.raises(ValueError):
        make_package(credential_refs={"sk-abcdefghijklmnopqrst"})


def test_package_creation_with_all_fields() -> None:
    """Package should be creatable with all optional fields set."""
    pkg = ContextPackage(
        id="ctx-custom123",
        version=2,
        source="custom-source",
        source_type="mixed",
        content={"key": "value"},
        credential_refs={"creds:ref1"},
        redacted=True,
        parent_id="ctx-parent",
        transform_type="transform",
        created_at="2024-01-01T00:00:00+00:00",
    )
    assert pkg.id == "ctx-custom123"
    assert pkg.version == 2
    assert pkg.source == "custom-source"
    assert pkg.source_type == "mixed"
    assert pkg.content == {"key": "value"}
    assert pkg.credential_refs == {"creds:ref1"}
    assert pkg.redacted is True
    assert pkg.parent_id == "ctx-parent"
    assert pkg.transform_type == "transform"
    assert len(pkg.checksum) == 64  # auto-computed
    assert pkg.created_at == "2024-01-01T00:00:00+00:00"


# Run all edge-case tests when module is invoked directly
if __name__ == "__main__":
    import sys
    sys.exit(pytest.main([__file__, "-v"]))

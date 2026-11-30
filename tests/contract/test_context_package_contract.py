"""Contract tests for the context package (Phase 1).

The ContextPackage is the atom of context transfer between Hermes and
ModelBridge. These tests enforce the non-negotiable D-9 contract:

* Context package = untrusted input; credentials never transfer automatically.
* No raw secret values; only opaque ``credential_ref`` references.
* Immutable: no field can change after creation.
* Extra fields forbidden.
* Integrity checksum always valid.
* Redacted serialization never leaks raw credentials.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from modelbridge.context import ContextPackage

# -- helpers ----------------------------------------------------------------


def make_package(**overrides: Any) -> ContextPackage:
    base: dict[str, Any] = {
        "source": "ollama",
        "source_type": "text",
        "content": {"prompt": "Hello", "model": "qwen3-8b"},
    }
    base.update(overrides)
    return ContextPackage(**base)


# -- construction ----------------------------------------------------------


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
    # Opaque credential references are fine.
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


# -- redaction -------------------------------------------------------------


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


# -- round-trip serialization ---------------------------------------------


def test_package_serializes_and_deserializes() -> None:
    pkg = make_package()
    data = pkg.model_dump(mode="json")
    restored = ContextPackage(**data)
    assert restored.id == pkg.id
    assert restored.checksum == pkg.checksum
    assert restored.content == pkg.content
    assert restored.created_at == pkg.created_at


# -- D-9 enforcement ------------------------------------------------------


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


__all__ = ["make_package"]

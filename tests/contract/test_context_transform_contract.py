"""Contract tests for loss-aware context transformation (Phase 2).

These tests enforce the non-negotiable loss-aware transformation contract:

* Every transformation produces a NEW package (original never mutated).
* Each derived package records ``parent_id`` pointing at its source.
* The original context is always recoverable by walking the parent chain
  back to the root (no ``parent_id``).
* Chain verification passes for intact chains, fails for broken ones.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from modelbridge.context import ContextPackage
from modelbridge.context.audit import ContextAuditLog
from modelbridge.context.store import SQLiteContextStore
from modelbridge.context.transform import (
    LossAwareTransformer,
    TransformationError,
)

# -- fixtures ---------------------------------------------------------------


@pytest.fixture
def store() -> SQLiteContextStore:
    fd, path = tempfile.mkstemp(suffix=".db")
    import os

    os.close(fd)
    os.unlink(path)  # SQLite will recreate it
    return SQLiteContextStore(Path(path))


@pytest.fixture
def audit() -> ContextAuditLog:
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    import os

    os.close(fd)
    os.unlink(path)
    return ContextAuditLog(Path(path))


@pytest.fixture
def transformer(store: SQLiteContextStore, audit: ContextAuditLog) -> LossAwareTransformer:
    return LossAwareTransformer(store=store, audit=audit)


def make_package(store: SQLiteContextStore, **overrides: object) -> ContextPackage:
    from modelbridge.context import ContextPackage

    base: dict[str, object] = {
        "source": "ollama",
        "source_type": "text",
        "content": {
            "prompt": "Summarize this document",
            "document": "The quick brown fox jumps over the lazy dog.",
        },
    }
    base.update(overrides)
    pkg = ContextPackage.model_validate(base)
    store.store(pkg)
    return pkg


# -- transformation produces new package -----------------------------------


def test_transform_produces_new_package_without_mutating_source(
    transformer: LossAwareTransformer,
    store: SQLiteContextStore,
) -> None:
    source = make_package(store)
    derived = transformer.transform(source.id, "summarize", {"max_keys": 5})

    assert derived.id != source.id
    assert derived.parent_id == source.id
    assert derived.transform_type == "summarize"
    assert derived.source == source.source

    # Source unchanged in store
    unchanged = store.retrieve(source.id)
    assert unchanged is not None
    assert unchanged.transform_type is None
    assert unchanged.parent_id is None


def test_unknown_transform_type_raises(
    transformer: LossAwareTransformer,
    store: SQLiteContextStore,
) -> None:
    source = make_package(store)
    with pytest.raises(TransformationError, match="Unknown transform type"):
        transformer.transform(source.id, "not_a_real_transform")


def test_transform_nonexistent_package_raises(transformer: LossAwareTransformer) -> None:
    with pytest.raises(TransformationError, match="Package not found"):
        transformer.transform("ctx-nonexistent", "redact")


# -- recovery of original --------------------------------------------------


def test_recover_original_returns_root_without_parent(
    transformer: LossAwareTransformer,
    store: SQLiteContextStore,
) -> None:
    source = make_package(store)
    step1 = transformer.transform(source.id, "summarize", {"max_keys": 3})
    step2 = transformer.transform(step1.id, "redact")

    original = transformer.recover_original(step2.id)
    assert original.id == source.id
    assert original.parent_id is None


def test_recover_original_of_root_is_itself(
    transformer: LossAwareTransformer,
    store: SQLiteContextStore,
) -> None:
    source = make_package(store)
    original = transformer.recover_original(source.id)
    assert original.id == source.id


def test_recover_original_nonexistent_package_raises(
    transformer: LossAwareTransformer,
) -> None:
    with pytest.raises(TransformationError, match="Package not found"):
        transformer.recover_original("ctx-nonexistent")


def test_recover_original_broken_chain_raises(
    transformer: LossAwareTransformer,
    store: SQLiteContextStore,
) -> None:
    source = make_package(store)
    step1 = transformer.transform(source.id, "redact")
    # Delete the parent to break the chain
    assert store.delete(source.id) is True
    with pytest.raises(TransformationError, match="Broken transformation chain"):
        transformer.recover_original(step1.id)


def test_recover_original_circular_chain_raises(
    transformer: LossAwareTransformer,
    store: SQLiteContextStore,
) -> None:
    source = make_package(store)
    step1 = transformer.transform(source.id, "redact")
    # Manually create a cycle: source.parent_id = step1.id (invalid but possible via direct store manipulation)
    # Simulate by storing a package whose parent points back
    cyclic = ContextPackage(
        source="ollama",
        source_type="text",
        content={"x": 1},
        parent_id=step1.id,
        transform_type="redact",
    )
    store.store(cyclic)
    # Now step1's parent is source, source's parent is step1 -> cycle
    store.store(
        ContextPackage(
            id=source.id,
            source=source.source,
            source_type=source.source_type,
            content=source.content,
            credential_refs=source.credential_refs,
            redacted=source.redacted,
            parent_id=step1.id,
            transform_type=source.transform_type,
            created_at=source.created_at,
        ),
        overwrite=True,
    )
    with pytest.raises(TransformationError, match="Circular transformation chain"):
        transformer.recover_original(cyclic.id)


# -- chain verification ----------------------------------------------------


def test_verify_chain_passes_for_intact_chain(
    transformer: LossAwareTransformer,
    store: SQLiteContextStore,
) -> None:
    source = make_package(store)
    step1 = transformer.transform(source.id, "summarize", {"max_keys": 3})
    step2 = transformer.transform(step1.id, "redact")

    assert transformer.verify_chain(step2.id) is True
    assert transformer.verify_chain(source.id) is True


def test_verify_chain_fails_for_nonexistent_package(
    transformer: LossAwareTransformer,
) -> None:
    assert transformer.verify_chain("ctx-nonexistent") is False


def test_verify_chain_fails_when_checksum_tampered(
    transformer: LossAwareTransformer,
    store: SQLiteContextStore,
) -> None:
    source = make_package(store)
    # Tamper: directly overwrite the row's checksum in SQLite (bypasses model validation)
    store._conn.execute(
        "UPDATE context_packages SET checksum = ? WHERE id = ?", ("0" * 64, source.id)
    )
    store._conn.commit()
    assert transformer.verify_chain(source.id) is False


__all__ = ["make_package"]

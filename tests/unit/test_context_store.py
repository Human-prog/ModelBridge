"""Unit tests for SQLiteContextStore (Phase 1)."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

from modelbridge.context import ContextPackage
from modelbridge.context.store import DuplicateContextPackageError, SQLiteContextStore


@pytest.fixture
def store() -> SQLiteContextStore:
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.unlink(path)
    return SQLiteContextStore(Path(path))


def test_store_and_retrieve_round_trip(store: SQLiteContextStore) -> None:
    pkg = ContextPackage(
        source="ollama",
        source_type="text",
        content={"prompt": "Hello"},
    )
    store.store(pkg)
    retrieved = store.retrieve(pkg.id)
    assert retrieved is not None
    assert retrieved.id == pkg.id
    assert retrieved.content == {"prompt": "Hello"}
    assert retrieved.checksum == pkg.checksum


def test_store_rejects_duplicate_id_without_overwriting(store: SQLiteContextStore) -> None:
    original = ContextPackage(
        source="ollama",
        source_type="text",
        content={"prompt": "original"},
    )
    replacement = ContextPackage(
        id=original.id,
        source="ollama",
        source_type="text",
        content={"prompt": "replacement"},
    )
    store.store(original)

    with pytest.raises(DuplicateContextPackageError, match="already exists"):
        store.store(replacement)

    retrieved = store.retrieve(original.id)
    assert retrieved is not None
    assert retrieved.content == {"prompt": "original"}
    assert store.count() == 1


def test_retrieve_nonexistent_returns_none(store: SQLiteContextStore) -> None:
    assert store.retrieve("ctx-does-not-exist") is None


def test_exists(store: SQLiteContextStore) -> None:
    pkg = ContextPackage(
        source="ollama",
        source_type="text",
        content={"prompt": "Hello"},
    )
    assert store.exists(pkg.id) is False
    store.store(pkg)
    assert store.exists(pkg.id) is True


def test_delete_removes_package(store: SQLiteContextStore) -> None:
    pkg = ContextPackage(
        source="ollama",
        source_type="text",
        content={"prompt": "Hello"},
    )
    store.store(pkg)
    assert store.delete(pkg.id) is True
    assert store.retrieve(pkg.id) is None
    assert store.delete(pkg.id) is False  # already gone


def test_list_by_source(store: SQLiteContextStore) -> None:
    p1 = ContextPackage(source="ollama", source_type="text", content={"a": 1})
    p2 = ContextPackage(source="ollama", source_type="text", content={"b": 2})
    p3 = ContextPackage(source="openai", source_type="text", content={"c": 3})
    store.store(p1)
    store.store(p2)
    store.store(p3)

    ollama = store.list_by_source("ollama")
    assert len(ollama) == 2
    assert {p.id for p in ollama} == {p1.id, p2.id}

    openai = store.list_by_source("openai")
    assert len(openai) == 1
    assert openai[0].id == p3.id


def test_count(store: SQLiteContextStore) -> None:
    assert store.count() == 0
    store.store(ContextPackage(source="a", source_type="t", content={"x": 1}))
    assert store.count() == 1


def test_verify_integrity(store: SQLiteContextStore) -> None:
    pkg = ContextPackage(source="a", source_type="t", content={"x": 1})
    store.store(pkg)
    assert store.verify_integrity(pkg.id) is True
    assert store.verify_integrity("ctx-missing") is False


def test_context_manager_closes_connection() -> None:
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.unlink(path)
    with SQLiteContextStore(Path(path)) as store:
        store.store(ContextPackage(source="a", source_type="t", content={"x": 1}))
    # Connection should be closed; reopening works
    with SQLiteContextStore(Path(path)) as store:
        assert store.count() == 1


__all__ = []

"""Unit tests for persistence module (Phase 14)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from modelbridge.persistence import (
    CorruptionError,
    MigrationManager,
    PersistenceStore,
    StateDocument,
    StorageError,
    compute_checksum,
    doctor_check,
)
from modelbridge.persistence import StateDocument as SD


class TestChecksum:
    def test_compute_checksum_is_deterministic(self) -> None:
        data = {"key": "value", "number": 42}
        h1 = compute_checksum(data)
        h2 = compute_checksum(data)
        assert h1 == h2
        assert len(h1) == 64  # SHA-256 hex length

    def test_compute_checksum_detects_changes(self) -> None:
        h1 = compute_checksum({"a": 1})
        h2 = compute_checksum({"a": 2})
        assert h1 != h2


class TestStateDocument:
    def test_to_dict_and_from_dict(self) -> None:
        doc = StateDocument(
            version=1,
            data={"key": "value"},
            checksum="abc123",
        )
        d = doc.to_dict()
        assert d["version"] == 1
        assert d["data"] == {"key": "value"}
        assert d["checksum"] == "abc123"
        doc2 = StateDocument.from_dict(d)
        assert doc2.version == 1
        assert doc2.data == {"key": "value"}
        assert doc2.checksum == "abc123"


class TestPersistenceStore:
    def test_save_and_load_round_trip(self, tmp_path: Path) -> None:
        store = PersistenceStore(tmp_path)
        store.save("test", {"key": "value", "number": 42})
        doc = store.load("test")
        assert doc.version == 1
        assert doc.data["key"] == "value"
        assert doc.data["number"] == 42
        assert doc.checksum != ""

    def test_load_nonexistent_raises(self, tmp_path: Path) -> None:
        store = PersistenceStore(tmp_path)
        with pytest.raises(StorageError):
            store.load("nonexistent")

    def test_exists(self, tmp_path: Path) -> None:
        store = PersistenceStore(tmp_path)
        assert store.exists("test") is False
        store.save("test", {"key": "value"})
        assert store.exists("test") is True

    def test_remove(self, tmp_path: Path) -> None:
        store = PersistenceStore(tmp_path)
        store.save("test", {"key": "value"})
        assert store.exists("test") is True
        store.remove("test")
        assert store.exists("test") is False

    def test_list_state(self, tmp_path: Path) -> None:
        store = PersistenceStore(tmp_path)
        assert store.list_state() == []
        store.save("alpha", {"a": 1})
        store.save("beta", {"b": 2})
        assert store.list_state() == ["alpha", "beta"]

    def test_corruption_detection(self, tmp_path: Path) -> None:
        store = PersistenceStore(tmp_path)
        store.save("test", {"key": "value"})
        # Corrupt the file
        path = tmp_path / "test.json"
        path.write_text("{not valid json")
        with pytest.raises(CorruptionError):
            store.load("test")

    def test_checksum_mismatch_detection(self, tmp_path: Path) -> None:
        store = PersistenceStore(tmp_path)
        store.save("test", {"key": "value"})
        # Tamper with the data but not the checksum
        path = tmp_path / "test.json"
        data = json.loads(path.read_text())
        data["data"]["tampered"] = True
        path.write_text(json.dumps(data))
        with pytest.raises(CorruptionError):
            store.load("test")

    def test_verify_integrity(self, tmp_path: Path) -> None:
        store = PersistenceStore(tmp_path)
        store.save("good", {"key": "value"})
        # Corrupt another file
        path = tmp_path / "bad.json"
        path.write_text("{not json")
        result = store.verify_integrity()
        assert result["total"] == 2
        assert result["valid"] == 1
        assert result["corrupted"] == 1
        assert result["details"]["good"]["status"] == "valid"
        assert result["details"]["bad"]["status"] == "corrupted"


class TestMigrationManager:
    def test_register_and_pending(self, tmp_path: Path) -> None:
        manager = MigrationManager(tmp_path)
        assert manager.pending() == []

        def migrate_v1(doc):
            doc.data["migrated"] = True
            return doc

        migration = SD  # Just to avoid unused import warning
        del migration

        manager.register(
            type(
                "Migration",
                (),
                {
                    "version": 1,
                    "description": "Add migrated flag",
                    "migrate": staticmethod(migrate_v1),
                },
            )()
        )
        pending = manager.pending()
        assert len(pending) == 1
        assert pending[0].version == 1

    def test_apply_migration(self, tmp_path: Path) -> None:
        manager = MigrationManager(tmp_path)

        def migrate_v1(doc):
            doc.data["v1_applied"] = True
            return doc

        manager.register(
            type(
                "Migration",
                (),
                {
                    "version": 1,
                    "description": "Add v1_applied flag",
                    "migrate": staticmethod(migrate_v1),
                },
            )()
        )

        doc = StateDocument(version=0, data={"original": True}, checksum="")
        result = manager.apply(doc, tmp_path / "test.json")
        assert result.data["original"] is True
        assert result.data["v1_applied"] is True
        assert result.version == 1

    def test_no_pending_after_apply(self, tmp_path: Path) -> None:
        manager = MigrationManager(tmp_path)

        def migrate_v1(doc):
            doc.data["v1"] = True
            return doc

        manager.register(
            type(
                "Migration",
                (),
                {
                    "version": 1,
                    "description": "v1",
                    "migrate": staticmethod(migrate_v1),
                },
            )()
        )
        manager.apply(
            StateDocument(version=0, data={}, checksum=""),
            tmp_path / "test.json",
        )
        assert manager.pending() == []


class TestDoctorCheck:
    def test_doctor_check_healthy(self, tmp_path: Path) -> None:
        store = PersistenceStore(tmp_path)
        store.save("test", {"key": "value"})
        result = doctor_check(tmp_path)
        assert result["state_dir_exists"] is True
        assert result["overall_status"] == "healthy"
        assert result["integrity"]["corrupted"] == 0
        assert result["integrity"]["missing"] == 0

    def test_doctor_check_nonexistent_dir(self, tmp_path: Path) -> None:
        nonexistent = tmp_path / "does_not_exist_yet"
        assert not nonexistent.exists()
        result = doctor_check(nonexistent)
        # state_dir_exists is checked BEFORE PersistenceStore creates the dir
        assert result["state_dir_exists"] is False
        assert result["overall_status"] == "healthy"

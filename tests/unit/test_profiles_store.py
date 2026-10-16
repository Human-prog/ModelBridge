"""Unit tests for the connection-profile store (Phase 3).

The store is exercised on real files inside ``tmp_path``: persistence across
processes, deterministic ordering, duplicate handling, corruption detection
and the no-secrets guarantee of the on-disk document.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from modelbridge.contracts.profile_v1 import ConnectionProfile, ProfileStoreDocument
from modelbridge.core.errors import (
    DuplicateProfileError,
    ProfileStoreError,
    UnknownProfileError,
)
from modelbridge.core.profiles import ProfileStore
from tests.fixtures.factories import make_profile


def make_store(tmp_path: Path) -> ProfileStore:
    return ProfileStore(tmp_path / "profiles.json")


def make_named(name: str, **overrides: object) -> ConnectionProfile:
    return make_profile(**{"name": name, **overrides})


class TestPersistence:
    def test_missing_store_loads_as_empty(self, tmp_path: Path) -> None:
        assert make_store(tmp_path).load() == []

    def test_saved_profiles_survive_a_new_store_instance(self, tmp_path: Path) -> None:
        store = make_store(tmp_path)
        saved = store.add(make_named("work", credential_ref="vault:work-key"))
        reopened = ProfileStore(tmp_path / "profiles.json")
        loaded = reopened.load()
        assert [profile.name for profile in loaded] == ["work"]
        assert loaded[0] == saved

    def test_saved_profiles_are_ordered_case_insensitively(self, tmp_path: Path) -> None:
        store = make_store(tmp_path)
        for name in ("beta", "Alpha", "gamma"):
            store.add(make_named(name))
        assert store.names() == ("Alpha", "beta", "gamma")

    def test_add_returns_what_was_saved(self, tmp_path: Path) -> None:
        store = make_store(tmp_path)
        saved = store.add(make_named("work"))
        assert saved.name == "work"
        assert saved.profile_id  # assigned identity

    def test_remove_returns_the_profile_and_persists(self, tmp_path: Path) -> None:
        store = make_store(tmp_path)
        store.add(make_named("keep"))
        removed = store.add(make_named("drop"))
        result = store.remove("drop")
        assert result == removed
        assert store.names() == ("keep",)


class TestFailures:
    def test_get_unknown_name_lists_available_profiles(self, tmp_path: Path) -> None:
        store = make_store(tmp_path)
        store.add(make_named("work"))
        with pytest.raises(UnknownProfileError, match="work"):
            store.get("missing")

    def test_remove_unknown_name_raises(self, tmp_path: Path) -> None:
        with pytest.raises(UnknownProfileError):
            make_store(tmp_path).remove("missing")

    def test_add_duplicate_name_raises(self, tmp_path: Path) -> None:
        store = make_store(tmp_path)
        store.add(make_named("work"))
        with pytest.raises(DuplicateProfileError, match="--force"):
            store.add(make_named("work"))

    def test_add_duplicate_with_overwrite_keeps_identity(self, tmp_path: Path) -> None:
        store = make_store(tmp_path)
        original = store.add(make_named("work"))
        replaced = store.add(make_named("work", model_id="other-model"), overwrite=True)
        assert replaced.profile_id == original.profile_id
        assert replaced.created_at == original.created_at
        assert replaced.updated_at >= original.created_at
        assert replaced.model_id == "other-model"
        assert store.get("work").model_id == "other-model"

    def test_corrupt_store_raises_and_is_not_reset(self, tmp_path: Path) -> None:
        store = make_store(tmp_path)
        store.path.parent.mkdir(parents=True, exist_ok=True)
        store.path.write_text("{not json", encoding="utf-8")
        with pytest.raises(ProfileStoreError, match="not a valid profile store"):
            store.load()
        # The file must still be exactly as the user left it.
        assert store.path.read_text(encoding="utf-8") == "{not json"

    def test_duplicate_names_in_the_file_are_rejected(self, tmp_path: Path) -> None:
        store = make_store(tmp_path)
        profile = make_named("dup")
        twin = profile.model_copy(update={"profile_id": "different-id"})
        payload = {
            "schema_version": 1,
            "profiles": [
                profile.model_dump(mode="json"),
                twin.model_dump(mode="json"),
            ],
        }
        store.path.parent.mkdir(parents=True, exist_ok=True)
        store.path.write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(ProfileStoreError, match="duplicate profile name"):
            store.load()

    def test_read_failure_raises_profile_store_error(self, tmp_path: Path) -> None:
        blocker = tmp_path / "blocker"
        blocker.write_text("this file is in the way", encoding="utf-8")
        store = ProfileStore(blocker / "profiles.json")
        with pytest.raises(ProfileStoreError, match="cannot be read"):
            store.load()

    def test_write_failure_raises_profile_store_error(self, tmp_path: Path) -> None:
        blocker = tmp_path / "blocker"
        blocker.write_text("this file is in the way", encoding="utf-8")
        store = ProfileStore(blocker / "profiles.json")
        with pytest.raises(ProfileStoreError, match="cannot be written"):
            store.save([make_named("work")])

    def test_save_rejects_duplicate_names(self, tmp_path: Path) -> None:
        store = make_store(tmp_path)
        profile = make_named("dup")
        with pytest.raises(ProfileStoreError, match="refusing to save"):
            store.save([profile, profile.model_copy(update={"profile_id": "x"})])


class TestDocumentSafety:
    def test_saved_document_is_plain_readable_json(self, tmp_path: Path) -> None:
        store = make_store(tmp_path)
        store.add(make_named("work", credential_ref="vault:ollama"))
        document = json.loads(store.path.read_text(encoding="utf-8"))
        assert document["schema_version"] == 1
        assert isinstance(document["profiles"], list)
        assert document["profiles"][0]["name"] == "work"
        assert document["profiles"][0]["credential_ref"] == "vault:ollama"

    def test_save_leaves_no_temporary_files_behind(self, tmp_path: Path) -> None:
        store = make_store(tmp_path)
        store.add(make_named("work"))
        leftovers = [path.name for path in store.path.parent.iterdir() if ".tmp" in path.name]
        assert leftovers == []

    def test_contract_rejects_secret_looking_credential_ref(self) -> None:
        with pytest.raises(ValidationError, match="raw secret"):
            make_named("work", credential_ref="sk-" + "a1b2c3d4e5f6" * 3)

    def test_store_document_round_trips(self) -> None:
        document = ProfileStoreDocument(profiles=(make_named("one"), make_named("two")))
        restored = ProfileStoreDocument.model_validate_json(document.model_dump_json())
        assert restored == document

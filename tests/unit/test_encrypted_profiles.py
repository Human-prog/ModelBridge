"""Tests for encrypted profile store (Phase MB-2)."""

from __future__ import annotations

from pathlib import Path

import pytest

from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.core.encrypted_profiles import EncryptedProfileStore
from modelbridge.core.errors import ProfileStoreError, UnknownProfileError
from modelbridge.security.aegisforge_adapter import ModelBridgeCrypto

pytestmark = pytest.mark.skipif(
    not ModelBridgeCrypto.available(),
    reason="AEGISFORGE-X not installed",
)


def _make_profile(name: str = "test") -> ConnectionProfile:
    from modelbridge.contracts.provider_v1 import EndpointConfig

    return ConnectionProfile(
        name=name,
        provider_id="ollama",
        model_id="llama3",
        platform_id="windows",
        endpoint=EndpointConfig(base_url="http://localhost:11434"),
    )


def test_encrypted_round_trip(tmp_path: Path) -> None:
    key = ModelBridgeCrypto.generate_master_key()
    store = EncryptedProfileStore(tmp_path / "profiles.json", master_key=key)
    profile = _make_profile("alice")
    store.add(profile)
    loaded = store.load()
    assert len(loaded) == 1
    assert loaded[0].name == "alice"


def test_encrypted_file_is_not_plaintext(tmp_path: Path) -> None:
    key = ModelBridgeCrypto.generate_master_key()
    store = EncryptedProfileStore(tmp_path / "profiles.json", master_key=key)
    store.add(_make_profile("secret-profile"))
    raw = (tmp_path / "profiles.json").read_bytes()
    # Should not contain the profile name in plaintext
    assert b"secret-profile" not in raw
    assert b"localhost" not in raw


def test_wrong_key_rejected(tmp_path: Path) -> None:
    key1 = ModelBridgeCrypto.generate_master_key()
    key2 = ModelBridgeCrypto.generate_master_key()
    store1 = EncryptedProfileStore(tmp_path / "profiles.json", master_key=key1)
    store1.add(_make_profile("test"))
    store2 = EncryptedProfileStore(tmp_path / "profiles.json", master_key=key2)
    # Decryption failures surface through the store's documented error type.
    with pytest.raises(ProfileStoreError, match="cannot decrypt"):
        store2.load()


def test_plaintext_fallback(tmp_path: Path) -> None:
    store = EncryptedProfileStore(tmp_path / "profiles.json", allow_plaintext=True)
    store.add(_make_profile("plain"))
    loaded = store.load()
    assert len(loaded) == 1
    assert loaded[0].name == "plain"
    # File should be plaintext JSON
    raw = (tmp_path / "profiles.json").read_bytes()
    assert b"plain" in raw


def test_migrate_plaintext_to_encrypted(tmp_path: Path) -> None:
    # Create plaintext store
    plain_store = EncryptedProfileStore(tmp_path / "profiles.json", allow_plaintext=True)
    plain_store.add(_make_profile("migrate-me"))
    # Migrate
    key = ModelBridgeCrypto.generate_master_key()
    enc_store = EncryptedProfileStore(tmp_path / "profiles.json", master_key=key)
    migrated = enc_store.migrate_to_encrypted()
    assert migrated is True
    # Data preserved
    loaded = enc_store.load()
    assert len(loaded) == 1
    assert loaded[0].name == "migrate-me"
    # File is now encrypted
    raw = (tmp_path / "profiles.json").read_bytes()
    assert b"migrate-me" not in raw


def test_migrate_already_encrypted_returns_false(tmp_path: Path) -> None:
    key = ModelBridgeCrypto.generate_master_key()
    store = EncryptedProfileStore(tmp_path / "profiles.json", master_key=key)
    store.add(_make_profile("test"))
    assert store.migrate_to_encrypted() is False


def test_remove_profile(tmp_path: Path) -> None:
    key = ModelBridgeCrypto.generate_master_key()
    store = EncryptedProfileStore(tmp_path / "profiles.json", master_key=key)
    store.add(_make_profile("to-remove"))
    store.add(_make_profile("to-keep"))
    assert len(store.load()) == 2
    store.remove("to-remove")
    loaded = store.load()
    assert len(loaded) == 1
    assert loaded[0].name == "to-keep"


def test_get_profile(tmp_path: Path) -> None:
    key = ModelBridgeCrypto.generate_master_key()
    store = EncryptedProfileStore(tmp_path / "profiles.json", master_key=key)
    store.add(_make_profile("find-me"))
    profile = store.get("find-me")
    assert profile.name == "find-me"


def test_get_unknown_raises(tmp_path: Path) -> None:
    key = ModelBridgeCrypto.generate_master_key()
    store = EncryptedProfileStore(tmp_path / "profiles.json", master_key=key)
    store.add(_make_profile("exists"))
    with pytest.raises(UnknownProfileError):
        store.get("nonexistent")


def test_names(tmp_path: Path) -> None:
    key = ModelBridgeCrypto.generate_master_key()
    store = EncryptedProfileStore(tmp_path / "profiles.json", master_key=key)
    store.add(_make_profile("alpha"))
    store.add(_make_profile("beta"))
    assert "alpha" in store.names()
    assert "beta" in store.names()


def test_encrypted_without_key_raises(tmp_path: Path) -> None:
    key = ModelBridgeCrypto.generate_master_key()
    store = EncryptedProfileStore(tmp_path / "profiles.json", master_key=key)
    store.add(_make_profile("test"))
    # Try to read without key
    store2 = EncryptedProfileStore(
        tmp_path / "profiles.json", master_key=None, allow_plaintext=False
    )
    with pytest.raises(ProfileStoreError, match="requires a master key"):
        store2.load()

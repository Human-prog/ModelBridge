"""Unit tests for EncryptedCredentialStore (Phase MB-1: AEGISFORGE-X integration).

Tests defense-in-depth encryption: credential values are encrypted with
AEGISFORGE-X (AES-256-GCM) before being stored in the underlying vault.
"""

from __future__ import annotations

import pytest

from modelbridge.security.aegisforge_adapter import (
    ModelBridgeCrypto,
)
from modelbridge.security.securecore import (
    CredentialNotFoundError,
    EncryptedCredentialStore,
    FallbackCredentialStore,
    VaultUnavailableError,
    create_encrypted_securecore,
)


def _invalid_tag_error() -> type[Exception]:
    """Return AEGISFORGE-X's InvalidTagError (call only when available)."""
    from aegisforge.errors import InvalidTagError

    exc_cls: type[Exception] = InvalidTagError
    return exc_cls


pytestmark = pytest.mark.skipif(
    not ModelBridgeCrypto.available(),
    reason="AEGISFORGE-X not installed",
)


class TestEncryptedCredentialStore:
    """Tests for EncryptedCredentialStore wrapping FallbackCredentialStore."""

    @pytest.fixture
    def crypto(self) -> ModelBridgeCrypto:
        key = ModelBridgeCrypto.generate_master_key()
        return ModelBridgeCrypto(key)

    @pytest.fixture
    def wrapped_store(self) -> FallbackCredentialStore:
        return FallbackCredentialStore()

    @pytest.fixture
    def encrypted_store(
        self, wrapped_store: FallbackCredentialStore, crypto: ModelBridgeCrypto
    ) -> EncryptedCredentialStore:
        return EncryptedCredentialStore(wrapped_store, crypto)

    def test_store_and_retrieve_round_trip(self, encrypted_store: EncryptedCredentialStore) -> None:
        """A credential can be stored and retrieved unchanged."""
        ref = encrypted_store.store_credential("my-secret-api-key")
        assert ref is not None
        assert isinstance(ref, str)
        assert len(ref) > 0

        retrieved = encrypted_store.get_credential(ref)
        assert retrieved == "my-secret-api-key"

    def test_stored_value_is_encrypted(
        self, wrapped_store: FallbackCredentialStore, crypto: ModelBridgeCrypto
    ) -> None:
        """The wrapped vault stores ciphertext, not plaintext."""
        encrypted_store = EncryptedCredentialStore(wrapped_store, crypto)
        ref = encrypted_store.store_credential("super-secret-value")

        # The wrapped store should contain ciphertext (hex-encoded envelope),
        # not the plaintext secret
        raw_stored = wrapped_store.get_credential(ref)
        assert raw_stored != "super-secret-value"
        assert len(raw_stored) > 0  # It's a hex-encoded envelope

        # Decrypting manually should recover the secret
        envelope = bytes.fromhex(raw_stored)
        decrypted = crypto.open_profile(envelope, aad=b"modelbridge:credential")
        assert decrypted.decode("utf-8") == "super-secret-value"

    def test_wrong_key_rejected(self, wrapped_store: FallbackCredentialStore) -> None:
        """A credential stored under one key cannot be read with another."""
        crypto1 = ModelBridgeCrypto(ModelBridgeCrypto.generate_master_key())
        crypto2 = ModelBridgeCrypto(ModelBridgeCrypto.generate_master_key())
        store1 = EncryptedCredentialStore(wrapped_store, crypto1)
        ref = store1.store_credential("my-secret")

        crypto2_store = EncryptedCredentialStore(wrapped_store, crypto2)
        with pytest.raises(_invalid_tag_error()):
            crypto2_store.get_credential(ref)

    def test_tampered_envelope_rejected(
        self,
        wrapped_store: FallbackCredentialStore,
        encrypted_store: EncryptedCredentialStore,
    ) -> None:
        """Tampering with the stored ciphertext is detected."""
        ref = encrypted_store.store_credential("my-secret")

        # Tamper with the stored ciphertext in place (the fallback vault's
        # get is one-shot, so read the raw entry directly without consuming it).
        tampered_bytes = bytearray(bytes.fromhex(wrapped_store._store[ref]))
        tampered_bytes[-5] ^= 0xFF
        wrapped_store._store[ref] = tampered_bytes.hex()

        with pytest.raises(_invalid_tag_error()):
            encrypted_store.get_credential(ref)

    def test_delete_credential(self, encrypted_store: EncryptedCredentialStore) -> None:
        """A credential can be deleted and is no longer retrievable."""
        ref = encrypted_store.store_credential("delete-me")
        assert encrypted_store.get_credential(ref) == "delete-me"

        encrypted_store.delete_credential(ref)
        with pytest.raises(CredentialNotFoundError):
            encrypted_store.get_credential(ref)

    def test_rotate_credential(
        self, wrapped_store: FallbackCredentialStore, crypto: ModelBridgeCrypto
    ) -> None:
        """Rotating a credential produces a new reference and new ciphertext."""
        encrypted_store = EncryptedCredentialStore(wrapped_store, crypto)
        old_ref = encrypted_store.store_credential("old-secret")

        new_ref = encrypted_store.rotate_credential(old_ref, "new-secret")
        assert new_ref != old_ref
        assert encrypted_store.get_credential(new_ref) == "new-secret"

        # Old reference still works (rotation doesn't invalidate it immediately)
        assert encrypted_store.get_credential(old_ref) == "old-secret"

    def test_vault_unavailable_raises(self, crypto: ModelBridgeCrypto) -> None:
        """Operations fail when the underlying vault is unavailable."""
        # Create a store with a vault that reports unavailable
        from modelbridge.security.securecore import CredentialStore

        class BrokenVault(CredentialStore):
            @property
            def vault_available(self) -> bool:
                return False

            def store_credential(self, secret: str, reference: str | None = None) -> str:
                raise VaultUnavailableError("broken")

            def get_credential(self, reference: str) -> str:
                raise VaultUnavailableError("broken")

            def rotate_credential(self, old_reference: str, new_secret: str) -> str:
                raise VaultUnavailableError("broken")

            def delete_credential(self, reference: str) -> None:
                raise VaultUnavailableError("broken")

        store = EncryptedCredentialStore(BrokenVault(), crypto)
        with pytest.raises(VaultUnavailableError):
            store.store_credential("secret")

        with pytest.raises(VaultUnavailableError):
            store.get_credential("any-ref")

        with pytest.raises(VaultUnavailableError):
            store.rotate_credential("old-ref", "new-secret")

        with pytest.raises(VaultUnavailableError):
            store.delete_credential("any-ref")

    def test_store_accepts_secret_pattern(self, encrypted_store: EncryptedCredentialStore) -> None:
        """Values that look like raw secrets are now ACCEPTED at store time (fixed inverted guard)."""
        ref = encrypted_store.store_credential("sk-test1234567890abcdef")
        assert isinstance(ref, str)
        assert len(ref) == 32
        # Verify we can retrieve it
        assert encrypted_store.get_credential(ref) == "sk-test1234567890abcdef"

    def test_create_encrypted_securecore_factory(self) -> None:
        """The factory function creates a working encrypted store."""
        crypto = ModelBridgeCrypto(ModelBridgeCrypto.generate_master_key())
        store = create_encrypted_securecore(crypto=crypto)
        assert isinstance(store, EncryptedCredentialStore)
        assert store.vault_available is True

        ref = store.store_credential("factory-test-secret")
        assert store.get_credential(ref) == "factory-test-secret"


class TestEncryptedCredentialStoreWithKeyringVault:
    """Tests EncryptedCredentialStore wrapping a real KeyringVault."""

    @pytest.fixture
    def crypto(self) -> ModelBridgeCrypto:
        key = ModelBridgeCrypto.generate_master_key()
        return ModelBridgeCrypto(key)

    @pytest.fixture
    def encrypted_store(self, crypto: ModelBridgeCrypto) -> EncryptedCredentialStore:
        from modelbridge.security.securecore import KeyringVault

        wrapped = KeyringVault()
        if not wrapped.vault_available:
            pytest.skip("Keyring vault not available on this system")
        return EncryptedCredentialStore(wrapped, crypto)

    def test_store_and_retrieve_with_keyring(
        self, encrypted_store: EncryptedCredentialStore
    ) -> None:
        """Round-trip works with the real keyring vault."""
        ref = encrypted_store.store_credential("keyring-secret-key")
        assert ref is not None

        retrieved = encrypted_store.get_credential(ref)
        assert retrieved == "keyring-secret-key"

    def test_delete_with_keyring(self, encrypted_store: EncryptedCredentialStore) -> None:
        """Delete works with the real keyring vault."""
        ref = encrypted_store.store_credential("delete-keyring-secret")
        encrypted_store.delete_credential(ref)

        with pytest.raises(CredentialNotFoundError):
            encrypted_store.get_credential(ref)

    def test_rotate_with_keyring(self, encrypted_store: EncryptedCredentialStore) -> None:
        """Rotation works with the real keyring vault."""
        old_ref = encrypted_store.store_credential("rotate-keyring-secret")
        new_ref = encrypted_store.rotate_credential(old_ref, "new-keyring-secret")

        assert new_ref != old_ref
        assert encrypted_store.get_credential(new_ref) == "new-keyring-secret"

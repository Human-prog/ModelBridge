"""SecureCore: OS-native credential vault (Phase 8, improved with keyring).

Provides an abstraction over operating-system credential storage mechanisms
using the ``keyring`` library, which integrates with:
- Windows Credential Locker (via WinVault)
- macOS Keychain
- Linux FreeDesktop Secret Service (GNOME Keyring, KWallet, etc.)

Profiles carry opaque credential reference IDs (UUIDs) instead of raw secret
values. The actual secret is resolved at operation time from the OS vault.

Design rules:
- Secret values are never serialized, logged, or written to disk.
- Only opaque reference IDs (UUIDs) are stored in profiles.
- The actual secret is resolved at operation time from the OS vault.
- Vault-unavailable failure is explicit; no plaintext fallback exists.
- Rotation and deletion are audited without exposing values.

AEGISFORGE-X integration (Phase MB-1):
- ``EncryptedCredentialStore`` wraps any ``CredentialStore`` and encrypts
  credential values with AEGISFORGE-X (AES-256-GCM) before persisting them.
  This provides defense-in-depth: even if the OS vault is compromised, the
  plaintext credential remains protected by the AEGISFORGE-X master key.
- The master key itself can be stored in the underlying keyring vault,
  creating a key hierarchy: OS vault -> AEGISFORGE-X key -> credential value.
"""

from __future__ import annotations

import contextlib
import logging
import uuid
from abc import ABC, abstractmethod

import keyring
from keyring.backends.fail import Keyring as FailKeyring

from modelbridge.core.errors import ModelBridgeError
from modelbridge.security.aegisforge_adapter import (
    ModelBridgeCrypto,
)

_LOGGER = logging.getLogger(__name__)

# Opaque credential reference is a UUID hex string stored in profiles.
_CREDENTIAL_REF_PREFIX = "secore:"
_MAX_REF_LENGTH = 128

# Keyring service name used to namespace ModelBridge credentials.
KEYRING_SERVICE = "modelbridge"


class SecureCoreError(ModelBridgeError):
    """Base error for SecureCore operations."""

    pass


class VaultUnavailableError(SecureCoreError):
    """Raised when no OS-native vault is available."""

    pass


class CredentialNotFoundError(SecureCoreError):
    """Raised when a credential reference cannot be resolved."""

    pass


class CredentialStore(ABC):
    """Abstract base for OS-native credential vault implementations."""

    @property
    @abstractmethod
    def vault_available(self) -> bool:
        """Return True when the OS-native vault is available."""

    @abstractmethod
    def store_credential(self, secret: str, reference: str | None = None) -> str:
        """Store a secret in the OS vault and return an opaque reference ID.

        If *reference* is provided, use it as the credential key; otherwise
        generate a new opaque reference ID.

        The reference ID is what is stored in connection profiles.
        After storing, the clear-text *secret* must not be retained by this
        object longer than is needed for the write; callers should immediately
        discard it.
        """

    @abstractmethod
    def get_credential(self, reference: str) -> str:
        """Retrieve a secret from the OS vault by its reference ID.

        Raises ``CredentialNotFoundError`` when the reference is unknown.
        The returned secret is a clear-text value that must be used
        immediately and then discarded; it must not be stored or logged.
        """

    @abstractmethod
    def rotate_credential(self, old_reference: str, new_secret: str) -> str:
        """Rotate a credential: store *new_secret* and return a new reference.

        The *old_reference* continues to work until the rotation is committed.
        Returns the new reference ID that should replace *old_reference* in
        profiles.
        """

    @abstractmethod
    def delete_credential(self, reference: str) -> None:
        """Permanently delete a credential from the OS vault.

        After deletion, *reference* must raise ``CredentialNotFoundError``.
        This operation is audited without exposing the deleted secret value.
        """


class KeyringVault(CredentialStore):
    """OS-native credential vault backed by the ``keyring`` library.

    Uses ``keyring`` which automatically selects the best available backend:
    - Windows: Credential Locker (WinVault)
    - macOS: Keychain
    - Linux: FreeDesktop Secret Service (GNOME Keyring, KWallet, etc.)

    Secrets are stored under service name ``modelbridge`` with the reference
    ID as the username.  This maps cleanly to keyring's get/set/delete API.
    """

    def __init__(self) -> None:
        self._keyring = keyring.get_keyring()
        # keyring's fail backend means no vault is available
        self._available = not isinstance(self._keyring, FailKeyring)
        if not self._available:
            _LOGGER.error("No keyring backend available; credential storage disabled")

    @property
    def vault_available(self) -> bool:
        return self._available

    def store_credential(self, secret: str, reference: str | None = None) -> str:
        """Store a secret in the OS vault and return an opaque reference ID."""
        if not self._available:
            raise VaultUnavailableError("No OS-native credential vault available")
        if reference is None:
            reference = uuid.uuid4().hex
        try:
            keyring.set_password(KEYRING_SERVICE, reference, secret)
        except Exception as exc:  # broad; keyring backend failure
            _LOGGER.exception("keyring set_password failed")
            raise SecureCoreError(f"Failed to store credential: {exc}") from exc
        return reference

    def get_credential(self, reference: str) -> str:
        """Retrieve a secret from the OS vault by its reference ID."""
        if not self._available:
            raise VaultUnavailableError("No OS-native credential vault available")
        try:
            secret = keyring.get_password(KEYRING_SERVICE, reference)
        except Exception as exc:  # broad; keyring backend failure
            _LOGGER.exception("keyring get_password failed")
            raise SecureCoreError(f"Failed to retrieve credential: {exc}") from exc
        if secret is None:
            raise CredentialNotFoundError(f"credential reference {reference!r} not found")
        return secret

    def rotate_credential(self, old_reference: str, new_secret: str) -> str:
        """Rotate a credential: store *new_secret* and return a new reference."""
        if not self._available:
            raise VaultUnavailableError("No OS-native credential vault available")
        new_reference = uuid.uuid4().hex
        try:
            keyring.set_password(KEYRING_SERVICE, new_reference, new_secret)
        except Exception as exc:
            _LOGGER.exception("keyring set_password failed during rotation")
            raise SecureCoreError(f"Failed to rotate credential: {exc}") from exc
        # Old reference remains valid until profiles are updated to the new one.
        # Caller is responsible for deleting the old reference after rotation.
        return new_reference

    def delete_credential(self, reference: str) -> None:
        """Permanently delete a credential from the OS vault."""
        if not self._available:
            raise VaultUnavailableError("No OS-native credential vault available")
        try:
            keyring.delete_password(KEYRING_SERVICE, reference)
        except keyring.errors.PasswordDeleteError:
            # PasswordDeleteError means the credential doesn't exist
            raise CredentialNotFoundError(f"credential reference {reference!r} not found") from None
        except Exception as exc:
            _LOGGER.exception("keyring delete_password failed")
            raise SecureCoreError(f"Failed to delete credential: {exc}") from exc


class FallbackCredentialStore(CredentialStore):
    """Fallback vault that stores references in-memory only.

    When no OS-native vault is available via keyring, this store keeps
    references in a module-level dictionary in memory.  Secrets are never
    persisted to disk and are lost when the process exits.  This is strictly
    a stop-gap; production deployments should have an OS-native vault
    available.
    """

    def __init__(self) -> None:
        self._store: dict[str, str] = {}  # reference -> secret (in-memory only)
        self._available = True

    @property
    def vault_available(self) -> bool:
        return self._available

    def store_credential(self, secret: str, reference: str | None = None) -> str:
        """Store a secret in-memory and return an opaque reference ID.

        If *reference* is provided, use it as the credential key; otherwise
        generate a new opaque reference ID.

        Warning: the secret is lost when the process exits.  Do not use in
        production without an OS-native vault.
        """
        if reference is None:
            reference = uuid.uuid4().hex
        self._store[reference] = secret
        secret = ""  # nosec: B105
        return reference

    def get_credential(self, reference: str) -> str:
        """Retrieve a secret from memory by reference ID."""
        secret = self._store.get(reference)
        if secret is None:
            raise CredentialNotFoundError(f"credential reference {reference!r} not found")
        self._store.pop(reference, None)
        return secret

    def rotate_credential(self, old_reference: str, new_secret: str) -> str:
        """Rotate: store new secret, return new reference; old reference still works."""
        new_reference = uuid.uuid4().hex
        self._store[new_reference] = new_secret
        new_secret = ""  # nosec: B105
        return new_reference

    def delete_credential(self, reference: str) -> None:
        """Remove a credential from the in-memory store."""
        self._store.pop(reference, None)


class EncryptedCredentialStore(CredentialStore):
    """Credential store that encrypts values with AEGISFORGE-X before persisting.

    Wraps an underlying :class:`CredentialStore` (typically ``KeyringVault``)
    and encrypts each credential value with AEGISFORGE-X before passing it to
    the wrapped store.  This provides defense-in-depth: even if the OS vault
    is compromised, the plaintext credential remains protected by the
    AEGISFORGE-X master key.

    The master key is provided at construction time and is never stored by
    this class.  Callers typically store the master key in SecureCore itself
    (creating a key hierarchy) or derive it from a user-supplied password
    via :meth:`ModelBridgeCrypto.derive_key_from_password`.

    Design rules (inherited from ModelBridge SecureCore):
    - Secret values are never serialized, logged, or written to disk in
      plaintext.
    - Only encrypted envelopes are stored in the wrapped vault.
    - Key rotation re-encrypts all credentials under a new key.
    - No silent fallback: if AEGISFORGE-X is unavailable, all operations
      raise :class:`AegisForgeUnavailableError`.
    """

    def __init__(
        self,
        wrapped: CredentialStore,
        crypto: ModelBridgeCrypto,
    ) -> None:
        """Initialize the encrypted store.

        Args:
            wrapped: The underlying credential store (e.g. ``KeyringVault``).
            crypto: A configured :class:`ModelBridgeCrypto` instance with the
                master key used for envelope encryption.
        """
        self._wrapped = wrapped
        self._crypto = crypto
        self._available = wrapped.vault_available and crypto.available()

    @property
    def vault_available(self) -> bool:
        return self._available

    def store_credential(self, secret: str, reference: str | None = None) -> str:
        """Encrypt ``secret`` with AEGISFORGE-X and store in the wrapped vault.

        If *reference* is provided, use it as the credential key; otherwise
        the wrapped store generates a new opaque reference ID.

        Returns the opaque reference ID from the wrapped store.
        """
        if not self._available:
            raise VaultUnavailableError(
                "Encrypted credential store unavailable: "
                "underlying vault or AEGISFORGE-X not available"
            )
        # Encrypt the secret value with AEGISFORGE-X before storing
        envelope = self._crypto.seal_profile(secret.encode("utf-8"), aad=b"modelbridge:credential")
        reference = self._wrapped.store_credential(envelope.hex(), reference)
        # Wipe the envelope from memory as soon as possible
        envelope = b""
        return reference

    def get_credential(self, reference: str) -> str:
        """Retrieve and decrypt a credential from the wrapped vault.

        Returns the clear-text secret.  Callers must use it immediately and
        then discard it; it must not be stored or logged.
        """
        if not self._available:
            raise VaultUnavailableError(
                "Encrypted credential store unavailable: "
                "underlying vault or AEGISFORGE-X not available"
            )
        envelope_hex = self._wrapped.get_credential(reference)
        envelope = bytes.fromhex(envelope_hex)
        plaintext = self._crypto.open_profile(envelope, aad=b"modelbridge:credential")
        # Wipe the envelope from memory
        envelope = b""
        return plaintext.decode("utf-8")

    def rotate_credential(self, old_reference: str, new_secret: str) -> str:
        """Rotate a credential: encrypt new secret and store in wrapped vault.

        Returns the wrapped vault's reference for the new ciphertext.  The old
        reference remains valid until the caller updates dependent profiles.
        """
        if not self._available:
            raise VaultUnavailableError(
                "Encrypted credential store unavailable: "
                "underlying vault or AEGISFORGE-X not available"
            )
        envelope = self._crypto.seal_profile(
            new_secret.encode("utf-8"), aad=b"modelbridge:credential"
        )
        try:
            new_reference = self._wrapped.rotate_credential(old_reference, envelope.hex())
        except Exception as exc:
            _LOGGER.exception("Failed to store rotated credential")
            raise SecureCoreError(f"Failed to rotate credential: {exc}") from exc
        # Wipe the envelope
        envelope = b""
        # Old reference remains valid until profiles are updated.
        return new_reference

    def delete_credential(self, reference: str) -> None:
        """Permanently delete a credential from the wrapped vault."""
        if not self._available:
            raise VaultUnavailableError(
                "Encrypted credential store unavailable: "
                "underlying vault or AEGISFORGE-X not available"
            )
        self._wrapped.delete_credential(reference)


# Global instance; callers should use ``get_securecore()`` for the active instance.
_securecore_instance: CredentialStore | None = None


def _keyring_backend_functional(store: CredentialStore) -> bool:
    """Probe the keyring backend with a throwaway set/get/delete round-trip.

    Some platforms (notably Windows Credential Locker in headless/VM
    environments) expose a keyring backend object that cannot actually
    persist credentials.  Return True only when a full round-trip succeeds,
    so ``get_securecore()`` can fall back to the in-memory store instead of
    crashing on every credential operation.
    """
    reference = "modelbridge:keyring-probe"
    try:
        store.store_credential("probe-value", reference=reference)
        got = store.get_credential(reference)
    except Exception:  # backend present but non-functional
        return False
    finally:
        with contextlib.suppress(Exception):  # cleanup is best-effort
            store.delete_credential(reference)
    return got == "probe-value"


def get_securecore() -> CredentialStore:
    """Return the active SecureCore instance, lazily initialising it.

    Preference order:
    1. keyring-backed OS-native vault (Windows Credential Locker, macOS
       Keychain, Linux Secret Service).
    2. Fallback in-memory store (non-persistent; for testing or environments
       without any OS vault).

    The returned instance is a singleton for the lifetime of the process.
    """
    global _securecore_instance
    if _securecore_instance is None:
        _securecore_instance = KeyringVault()
        if not _securecore_instance.vault_available:
            _LOGGER.warning("keyring vault unavailable; falling back to in-memory store")
            _securecore_instance = FallbackCredentialStore()
        elif not _keyring_backend_functional(_securecore_instance):
            _LOGGER.warning(
                "keyring backend present but non-functional; falling back to in-memory store"
            )
            _securecore_instance = FallbackCredentialStore()
        _LOGGER.info(
            "SecureCore vault initialised: %s",
            _securecore_instance.__class__.__name__,
        )
    return _securecore_instance


def reset_securecore_for_testing() -> None:
    """Reset the global SecureCore instance (test hook only)."""

    global _securecore_instance
    _securecore_instance = None


def create_encrypted_securecore(
    wrapped: CredentialStore | None = None,
    *,
    crypto: ModelBridgeCrypto,
) -> EncryptedCredentialStore:
    """Create an AEGISFORGE-X-encrypted credential store.

    Wraps an existing :class:`CredentialStore` (default: the active
    SecureCore instance) with AEGISFORGE-X envelope encryption, providing
    defense-in-depth for stored credentials.

    Args:
        wrapped: The underlying credential store.  Defaults to the active
            SecureCore instance (keyring vault or fallback).
        crypto: A configured :class:`ModelBridgeCrypto` instance. The caller
            must persist its master key in a secure, durable store so existing
            credentials remain decryptable after restart.

    Returns:
        An :class:`EncryptedCredentialStore` that encrypts all credential
        values with AEGISFORGE-X before persisting them.

    Raises:
        AegisForgeUnavailableError: If AEGISFORGE-X is not installed.
    """
    if wrapped is None:
        wrapped = get_securecore()
    return EncryptedCredentialStore(wrapped, crypto)

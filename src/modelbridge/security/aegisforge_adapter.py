"""AEGISFORGE-X encryption adapter for ModelBridge (Phase MB-1).

Provides envelope encryption for profile/config data at rest using the
AEGISFORGE-X library.  Uses ``aes-gcm`` mode only — the experimental
``research`` mode is never used for production data.

Design rules (inherited from ModelBridge SecureCore):
- Secret values are never serialized, logged, or written to disk in plaintext.
- Only encrypted envelopes are stored; the master key lives in SecureCore.
- Key rotation re-encrypts all profiles under a new key.
- No silent fallback between modes.

Usage::

    from modelbridge.security.aegisforge_adapter import ModelBridgeCrypto
    from modelbridge.security.securecore import CredentialStore

    crypto = ModelBridgeCrypto(master_key)
    envelope = crypto.seal_profile(profile_bytes, aad=b"profile:alice")
    plaintext = crypto.open_profile(envelope, aad=b"profile:alice")
"""

from __future__ import annotations

from typing import Any

from modelbridge.core.errors import ModelBridgeError

# AEGISFORGE-X is an optional dependency.  Import lazily so ModelBridge
# still works without it installed (encryption features disabled).
try:
    from aegisforge.api import (
        decrypt as _af_decrypt,
    )
    from aegisforge.api import (
        encrypt as _af_encrypt,
    )
    from aegisforge.api import (
        generate_key as _af_generate_key,
    )
    from aegisforge.api import (
        inspect_envelope as _af_inspect,
    )
    from aegisforge.api import (
        validate_key as _af_validate_key,
    )
    from aegisforge.kdf import derive_key as _af_derive_key
    from aegisforge.kdf import generate_salt as _af_gen_salt

    _AEGISFORGE_AVAILABLE = True
except ImportError:
    _AEGISFORGE_AVAILABLE = False


class AegisForgeUnavailableError(ModelBridgeError):
    """Raised when AEGISFORGE-X is not installed but encryption is requested."""


class ModelBridgeCrypto:
    """Production-safe encryption adapter (aes-gcm mode only).

    Wraps the AEGISFORGE-X library for ModelBridge's use cases:
    - Profile/config encryption at rest
    - Key derivation from passwords (Argon2id)
    - Envelope format for cross-platform profile sync

    The experimental "research" mode is never exposed.  Only "aes-gcm"
    (vetted AES-256-GCM via the cryptography library) is used.
    """

    PRODUCTION_MODE = "aes-gcm"

    def __init__(self, master_key: bytes) -> None:
        if not _AEGISFORGE_AVAILABLE:
            raise AegisForgeUnavailableError(
                "AEGISFORGE-X is not installed. Install with: pip install -e <path-to-cipher>"
            )
        if not _af_validate_key(master_key):
            raise ValueError("master key must be 32 bytes")
        self._key = master_key

    @staticmethod
    def available() -> bool:
        """Return True if AEGISFORGE-X is installed."""
        return _AEGISFORGE_AVAILABLE

    @staticmethod
    def generate_master_key() -> bytes:
        """Generate a cryptographically random 256-bit master key."""
        if not _AEGISFORGE_AVAILABLE:
            raise AegisForgeUnavailableError("AEGISFORGE-X is not installed")
        key: bytes = _af_generate_key()
        return key

    def seal_profile(self, data: bytes, aad: bytes = b"") -> bytes:
        """Encrypt and authenticate profile data into a versioned envelope.

        Args:
            data: Raw profile bytes (e.g., JSON-serialized profile).
            aad: Associated data (authenticated but not encrypted).  Use for
                platform/version metadata.

        Returns:
            bytes: Versioned envelope (v1 format).
        """
        envelope: bytes = _af_encrypt(
            data, self._key, associated_data=aad, mode=self.PRODUCTION_MODE
        )
        return envelope

    def open_profile(self, envelope: bytes, aad: bytes = b"") -> bytes:
        """Verify and decrypt a profile envelope.

        Raises:
            InvalidTagError (or subclass) if authentication fails.
            No plaintext is returned on failure.
        """
        plaintext: bytes = _af_decrypt(
            envelope, self._key, associated_data=aad, mode=self.PRODUCTION_MODE
        )
        return plaintext

    def inspect_envelope(self, envelope: bytes) -> dict[str, Any]:
        """Return envelope metadata without decrypting."""
        metadata: dict[str, Any] = _af_inspect(envelope)
        return metadata

    @staticmethod
    def derive_key_from_password(password: bytes, salt: bytes | None = None) -> tuple[bytes, bytes]:
        """Derive a master key from a password using Argon2id.

        Returns (key, salt).  If salt is None, a new random salt is generated.
        The salt must be stored alongside the encrypted data for later
        derivation.
        """
        if not _AEGISFORGE_AVAILABLE:
            raise AegisForgeUnavailableError("AEGISFORGE-X is not installed")
        if salt is None:
            salt = _af_gen_salt()
        key = _af_derive_key(password, salt)
        return key, salt

    def rotate_key(self, new_key: bytes, profiles: list[tuple[bytes, bytes]]) -> list[bytes]:
        """Re-encrypt a list of profile envelopes under a new key.

        Args:
            new_key: New 32-byte master key.
            profiles: List of (envelope, aad) tuples to re-encrypt.

        Returns:
            List of new envelopes encrypted under new_key.

        Note: Callers must update SecureCore with new_key after success.
        """
        if not _af_validate_key(new_key):
            raise ValueError("new key must be 32 bytes")
        result = []
        for env, aad in profiles:
            plaintext = _af_decrypt(env, self._key, associated_data=aad, mode=self.PRODUCTION_MODE)
            new_env = _af_encrypt(
                plaintext, new_key, associated_data=aad, mode=self.PRODUCTION_MODE
            )
            result.append(new_env)
        return result

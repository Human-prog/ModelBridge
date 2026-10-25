"""Encrypted profile store (Phase MB-2).

Provides an encrypted version of the ProfileStore that encrypts profile data
at rest using AEGISFORGE-X (AES-256-GCM). Falls back to plaintext when
allow_plaintext=True for migration/compatibility purposes.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from modelbridge.contracts.profile_v1 import ConnectionProfile, ProfileStoreDocument
from modelbridge.core.errors import (
    DuplicateProfileError,
    ProfileStoreError,
    UnknownProfileError,
)
from modelbridge.core.profiles import _sort_key
from modelbridge.security.aegisforge_adapter import ModelBridgeCrypto
from modelbridge.utils.files import atomic_write_bytes

ENCRYPTED_MAGIC = b"MBENC1:"


class EncryptedProfileStore:
    """Read/write access to saved connection profiles with optional encryption.

    When a master_key is provided, profile data is encrypted at rest using
    AEGISFORGE-X (AES-256-GCM). When allow_plaintext=True, profiles are
    stored in plaintext JSON (for migration/compatibility).

    Safety properties:
    - Writes are atomic (temporary file + os.replace)
    - A corrupt or unreadable store raises ProfileStoreError
    - Name uniqueness is enforced
    - Encrypted files are never stored as plaintext
    """

    def __init__(
        self,
        path: Path,
        master_key: bytes | None = None,
        allow_plaintext: bool = False,
    ) -> None:
        self._path = path
        self._master_key = master_key
        self._allow_plaintext = allow_plaintext
        self._crypto: ModelBridgeCrypto | None = None
        if master_key is not None:
            self._crypto = ModelBridgeCrypto(master_key)

    @property
    def path(self) -> Path:
        return self._path

    def _is_encrypted(self) -> bool:
        """Check if the store file contains encrypted data."""
        if not self._path.exists():
            return False
        try:
            raw = self._path.read_bytes()
            return raw.startswith(ENCRYPTED_MAGIC)
        except OSError:
            return False

    def _read_profiles(self) -> list[ConnectionProfile]:
        """Read profiles from disk, decrypting if necessary."""
        try:
            raw = self._path.read_bytes()
        except FileNotFoundError:
            if self._path.parent.is_file():
                raise ProfileStoreError(
                    f"{self._path}: cannot be read (a file exists where its directory should be)"
                ) from None
            return []
        except OSError as exc:
            raise ProfileStoreError(f"{self._path}: cannot be read ({exc})") from exc

        if not raw:
            return []

        # Check if encrypted
        if raw.startswith(ENCRYPTED_MAGIC):
            if self._crypto is None:
                raise ProfileStoreError(f"{self._path}: encrypted store requires a master key")
            envelope = raw[len(ENCRYPTED_MAGIC) :]
            try:
                plaintext = self._crypto.open_profile(envelope, aad=b"profile-store")
                text = plaintext.decode("utf-8")
            except Exception as exc:
                raise ProfileStoreError(f"{self._path}: cannot decrypt ({exc})") from exc
        else:
            # Plaintext
            if not self._allow_plaintext and self._crypto is not None:
                raise ProfileStoreError(
                    f"{self._path}: store is plaintext but encryption is required"
                )
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ProfileStoreError(f"{self._path}: is not valid UTF-8") from exc

        try:
            document = ProfileStoreDocument.model_validate_json(text)
        except Exception as exc:
            raise ProfileStoreError(f"{self._path}: not a valid profile store ({exc})") from exc
        return list(document.profiles)

    def _write_profiles(self, profiles: list[ConnectionProfile]) -> None:
        """Write profiles to disk, encrypting if a key is provided."""
        ordered = sorted(profiles, key=_sort_key)
        try:
            document = ProfileStoreDocument(profiles=tuple(ordered))
        except Exception as exc:
            raise ProfileStoreError(f"refusing to save an invalid profile store: {exc}") from exc
        payload = (document.model_dump_json(indent=2) + "\n").encode("utf-8")

        if self._crypto is not None:
            envelope = self._crypto.seal_profile(payload, aad=b"profile-store")
            data = ENCRYPTED_MAGIC + envelope
        elif self._allow_plaintext:
            data = payload
        else:
            raise ProfileStoreError("Cannot write: no master key and plaintext not allowed")

        try:
            atomic_write_bytes(self._path, data)
        except OSError as exc:
            raise ProfileStoreError(f"{self._path}: cannot be written ({exc})") from exc

    def load(self) -> list[ConnectionProfile]:
        """Return every saved profile, ordered by name."""
        return sorted(self._read_profiles(), key=_sort_key)

    def save(self, profiles: list[ConnectionProfile]) -> None:
        """Atomically write *profiles* as the store document."""
        self._write_profiles(profiles)

    def add(self, profile: ConnectionProfile, *, overwrite: bool = False) -> ConnectionProfile:
        """Add *profile* to the store and return what was saved."""
        profiles = self.load()
        existing = next((item for item in profiles if item.name == profile.name), None)
        if existing is not None:
            if not overwrite:
                raise DuplicateProfileError(profile.name)
            now = datetime.now(UTC)
            profile = profile.model_copy(
                update={
                    "profile_id": existing.profile_id,
                    "created_at": existing.created_at,
                    "updated_at": max(now, existing.created_at),
                }
            )
            profiles = [item for item in profiles if item.name != profile.name]
        profiles.append(profile)
        self.save(profiles)
        return profile

    def remove(self, name: str) -> ConnectionProfile:
        """Remove the profile named *name* and return it."""
        profiles = self.load()
        removed = next((item for item in profiles if item.name == name), None)
        if removed is None:
            raise UnknownProfileError(name, tuple(item.name for item in profiles))
        self.save([item for item in profiles if item.name != name])
        return removed

    def get(self, name: str) -> ConnectionProfile:
        """Return the profile named *name*."""
        profiles = self.load()
        for profile in profiles:
            if profile.name == name:
                return profile
        raise UnknownProfileError(name, tuple(item.name for item in profiles))

    def names(self) -> tuple[str, ...]:
        """Names of every saved profile, in display order."""
        return tuple(profile.name for profile in self.load())

    def migrate_to_encrypted(self) -> bool:
        """Migrate a plaintext store to encrypted format.

        Returns True if migration occurred, False if already encrypted.
        """
        if self._crypto is None:
            raise ProfileStoreError("Cannot migrate: no master key provided")
        if not self._path.exists():
            return False
        raw = self._path.read_bytes()
        if raw.startswith(ENCRYPTED_MAGIC):
            return False
        # Read plaintext
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise ProfileStoreError(f"{self._path}: is not valid UTF-8") from None
        try:
            document = ProfileStoreDocument.model_validate_json(text)
        except Exception as exc:
            raise ProfileStoreError(f"{self._path}: not a valid profile store ({exc})") from exc
        # Write encrypted
        self._write_profiles(list(document.profiles))
        return True

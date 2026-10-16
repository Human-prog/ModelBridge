"""Connection-profile store (Phase 3).

Saved profiles live in a single versioned JSON document at
``<config_dir>/profiles.json`` (format decision: 0004):  The document is
user-visible, diffable and trivially backable-up; it never contains credential
values - profiles carry ``credential_ref`` references only (contract:
``contracts/profile_v1.py``).

Safety properties:

* writes are atomic (temporary file + ``os.replace`` through
  :func:`modelbridge.utils.files.atomic_write_bytes`), so a crash never leaves
  a half-written store;
* a corrupt or unreadable store raises :class:`ProfileStoreError` instead of
  being silently reset or overwritten;
* name uniqueness is enforced both when loading and when saving, including
  against hand-edited files;
* profiles are returned in a deterministic order (case-insensitive name).
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from modelbridge.contracts.profile_v1 import ConnectionProfile, ProfileStoreDocument
from modelbridge.core.errors import (
    DuplicateProfileError,
    ProfileStoreError,
    UnknownProfileError,
)
from modelbridge.utils.files import atomic_write_bytes


class ProfileStore:
    """Read/write access to the saved connection profiles."""

    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def path(self) -> Path:
        """Location of the store file (created on first save)."""
        return self._path

    def load(self) -> list[ConnectionProfile]:
        """Return every saved profile, ordered by name.

        Raises:
            ProfileStoreError: when the file exists but cannot be read or does
                not validate as a profile store; a broken store is never
                treated as empty and never rewritten implicitly.
        """
        try:
            text = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            if self._path.parent.is_file():
                raise ProfileStoreError(
                    f"{self._path}: cannot be read (a file exists where its directory should be)"
                ) from None
            return []
        except OSError as exc:
            raise ProfileStoreError(f"{self._path}: cannot be read ({exc})") from exc
        except UnicodeDecodeError as exc:
            raise ProfileStoreError(f"{self._path}: is not valid UTF-8") from exc
        try:
            document = ProfileStoreDocument.model_validate_json(text)
        except ValidationError as exc:
            errors = exc.errors()
            first = errors[0]["msg"] if errors else "validation failed"
            raise ProfileStoreError(
                f"{self._path}: not a valid profile store ({exc.error_count()} validation "
                f"error(s); first: {first}); fix the file by hand or move it away to start "
                "from empty"
            ) from exc
        return sorted(document.profiles, key=_sort_key)

    def save(self, profiles: list[ConnectionProfile]) -> None:
        """Atomically write *profiles* as the store document.

        Raises:
            ProfileStoreError: for duplicate names or write failures.
        """
        ordered = sorted(profiles, key=_sort_key)
        try:
            document = ProfileStoreDocument(profiles=tuple(ordered))
        except ValidationError as exc:
            raise ProfileStoreError(f"refusing to save an invalid profile store: {exc}") from exc
        payload = (document.model_dump_json(indent=2) + "\n").encode("utf-8")
        try:
            atomic_write_bytes(self._path, payload)
        except OSError as exc:
            raise ProfileStoreError(f"{self._path}: cannot be written ({exc})") from exc

    def get(self, name: str) -> ConnectionProfile:
        """Return the profile named *name*.

        Raises:
            UnknownProfileError: when no saved profile has that name.
            ProfileStoreError: when the store cannot be read.
        """
        profiles = self.load()
        for profile in profiles:
            if profile.name == name:
                return profile
        raise UnknownProfileError(name, tuple(profile.name for profile in profiles))

    def add(self, profile: ConnectionProfile, *, overwrite: bool = False) -> ConnectionProfile:
        """Add *profile* to the store and return what was saved.

        With ``overwrite=True`` an existing profile with the same name is
        replaced while keeping its identity (``profile_id`` and ``created_at``):
        references to the profile in audit records stay valid.

        Raises:
            DuplicateProfileError: when the name exists and *overwrite* is False.
            ProfileStoreError: when the store cannot be read or written.
        """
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
        """Remove the profile named *name* and return it.

        Raises:
            UnknownProfileError: when no saved profile has that name.
            ProfileStoreError: when the store cannot be read or written.
        """
        profiles = self.load()
        removed = next((item for item in profiles if item.name == name), None)
        if removed is None:
            raise UnknownProfileError(name, tuple(item.name for item in profiles))
        self.save([item for item in profiles if item.name != name])
        return removed

    def names(self) -> tuple[str, ...]:
        """Names of every saved profile, in display order."""
        return tuple(profile.name for profile in self.load())


def _sort_key(profile: ConnectionProfile) -> tuple[str, str]:
    return (profile.name.casefold(), profile.name)

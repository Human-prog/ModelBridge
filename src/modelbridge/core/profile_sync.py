"""Cross-platform profile sync (Phase MB-3).

Synchronizes connection profiles across platforms (Windows, macOS, Linux)
using AEGISFORGE-X envelopes.  Profiles are serialized as JSON, encrypted
with a shared master key, and exchanged as versioned envelopes.

Design:
- Each sync payload is a versioned envelope (v1 format) containing a
  JSON-serialized list of profiles.
- Associated data carries sync metadata (platform, version, timestamp).
- The envelope format is the same across all platforms (Python, Node.js,
  and future Rust/Swift/Kotlin ports).
- Conflict resolution: last-write-wins based on updated_at timestamp,
  with explicit conflict reporting.
- No silent downgrade: unknown envelope versions are rejected.
"""

from __future__ import annotations

import contextlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.security.aegisforge_adapter import ModelBridgeCrypto

SYNC_AAD_TAG = b"modelbridge-profile-sync-v1"
SYNC_SCHEMA_VERSION = 1


@dataclass
class SyncPayload:
    """A sync payload containing profiles and metadata."""

    profiles: list[ConnectionProfile]
    platform: str
    app_version: str
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))
    schema_version: int = SYNC_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "platform": self.platform,
            "app_version": self.app_version,
            "timestamp": self.timestamp.isoformat(),
            "profiles": [p.model_dump(mode="json") for p in self.profiles],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SyncPayload:
        profiles = [ConnectionProfile.model_validate(p) for p in data.get("profiles", [])]
        return cls(
            profiles=profiles,
            platform=data.get("platform", "unknown"),
            app_version=data.get("app_version", "0.0.0"),
            timestamp=datetime.fromisoformat(data["timestamp"])
            if "timestamp" in data
            else datetime.now(UTC),
            schema_version=data.get("schema_version", 1),
        )


@dataclass
class SyncResult:
    """Result of a sync operation."""

    imported: int = 0
    updated: int = 0
    skipped: int = 0
    conflicts: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    merged_profiles: list[ConnectionProfile] = field(default_factory=list)


class ProfileSync:
    """Cross-platform profile synchronization using AEGISFORGE-X envelopes."""

    def __init__(
        self, master_key: bytes, platform: str = "windows", app_version: str = "0.6.0"
    ) -> None:
        self._master_key = master_key
        self._platform = platform
        self._app_version = app_version
        self._crypto = None
        with contextlib.suppress(Exception):
            self._crypto = ModelBridgeCrypto(master_key)

    @property
    def available(self) -> bool:
        return self._crypto is not None

    def export_profiles(self, profiles: list[ConnectionProfile]) -> bytes:
        """Export profiles as an encrypted sync payload (envelope).

        Returns a versioned envelope that can be transferred to another
        platform and imported with ``import_profiles``.
        """
        if self._crypto is None:
            raise RuntimeError("AEGISFORGE-X is not available")

        payload = SyncPayload(
            profiles=profiles,
            platform=self._platform,
            app_version=self._app_version,
        )
        data = json.dumps(payload.to_dict(), sort_keys=True).encode("utf-8")
        aad = SYNC_AAD_TAG + b":" + self._platform.encode("utf-8")
        return self._crypto.seal_profile(data, aad=aad)

    def import_profiles(
        self, envelope: bytes, existing: list[ConnectionProfile] | None = None
    ) -> SyncResult:
        """Import profiles from an encrypted sync payload.

        Merges imported profiles with existing ones using last-write-wins
        based on ``updated_at`` timestamp.

        Args:
            envelope: Encrypted sync payload (from ``export_profiles``).
            existing: Current local profiles (for conflict resolution).

        Returns:
            SyncResult with counts of imported/updated/skipped/conflicts.
        """
        if self._crypto is None:
            raise RuntimeError("AEGISFORGE-X is not available")

        existing = existing or []
        result = SyncResult()

        try:
            plaintext = None
            # The sender's AAD includes their platform; try common platforms.
            for platform_name in ["windows", "macos", "linux", "android", "ios"]:
                with contextlib.suppress(Exception):
                    aad_candidate = SYNC_AAD_TAG + b":" + platform_name.encode("utf-8")
                    plaintext = self._crypto.open_profile(envelope, aad=aad_candidate)
                    break

            if plaintext is None:
                result.errors.append("could not decrypt envelope (AAD mismatch)")
                return result

            data = json.loads(plaintext.decode("utf-8"))
            payload = SyncPayload.from_dict(data)

            # Validate schema version
            if payload.schema_version != SYNC_SCHEMA_VERSION:
                result.errors.append(
                    f"unsupported sync schema version {payload.schema_version} (expected {SYNC_SCHEMA_VERSION})"
                )
                return result

            # Merge profiles
            existing_by_name = {p.name: p for p in existing}
            for imported in payload.profiles:
                if imported.name in existing_by_name:
                    local = existing_by_name[imported.name]
                    if imported.updated_at > local.updated_at:
                        result.updated += 1
                    else:
                        result.skipped += 1
                        result.conflicts.append(
                            f"profile '{imported.name}': local is newer, skipped imported"
                        )
                        continue
                else:
                    result.imported += 1
                existing_by_name[imported.name] = imported

            # Return merged list
            result.merged_profiles = list(existing_by_name.values())

        except Exception as exc:
            result.errors.append(str(exc))

        return result

    def inspect_payload(self, envelope: bytes) -> dict[str, Any]:
        """Inspect a sync payload envelope without decrypting."""
        from modelbridge.security.aegisforge_adapter import ModelBridgeCrypto

        return ModelBridgeCrypto(self._master_key).inspect_envelope(envelope)

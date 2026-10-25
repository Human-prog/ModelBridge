"""Tests for cross-platform profile sync (Phase MB-3)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.core.profile_sync import ProfileSync, SyncPayload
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


def test_export_import_round_trip() -> None:
    key = ModelBridgeCrypto.generate_master_key()
    sync = ProfileSync(key, platform="windows")
    profiles = [_make_profile("alice"), _make_profile("bob")]
    envelope = sync.export_profiles(profiles)
    result = sync.import_profiles(envelope, existing=[])
    assert result.imported == 2
    assert result.updated == 0
    assert result.skipped == 0
    assert len(result.merged_profiles) == 2


def test_import_updates_newer() -> None:
    key = ModelBridgeCrypto.generate_master_key()
    sync = ProfileSync(key, platform="windows")
    old_profile = _make_profile("alice")
    new_profile = _make_profile("alice")
    # Make new profile newer
    new_profile = new_profile.model_copy(
        update={"updated_at": datetime.now(UTC) + timedelta(hours=1)}
    )
    envelope = sync.export_profiles([new_profile])
    result = sync.import_profiles(envelope, existing=[old_profile])
    assert result.updated == 1
    assert result.imported == 0


def test_import_skips_older() -> None:
    key = ModelBridgeCrypto.generate_master_key()
    sync = ProfileSync(key, platform="windows")
    old_profile = _make_profile("alice")
    past = datetime.now(UTC) - timedelta(hours=2)
    older = old_profile.model_copy(
        update={"created_at": past, "updated_at": past + timedelta(hours=1)}
    )
    envelope = sync.export_profiles([older])
    result = sync.import_profiles(envelope, existing=[old_profile])
    assert result.skipped == 1
    assert result.updated == 0
    assert len(result.conflicts) == 1


def test_wrong_key_rejected() -> None:
    key1 = ModelBridgeCrypto.generate_master_key()
    key2 = ModelBridgeCrypto.generate_master_key()
    sync1 = ProfileSync(key1, platform="windows")
    sync2 = ProfileSync(key2, platform="windows")
    envelope = sync1.export_profiles([_make_profile("test")])
    result = sync2.import_profiles(envelope, existing=[])
    assert len(result.errors) > 0


def test_tampered_envelope_rejected() -> None:
    key = ModelBridgeCrypto.generate_master_key()
    sync = ProfileSync(key, platform="windows")
    envelope = bytearray(sync.export_profiles([_make_profile("test")]))
    envelope[-5] ^= 0xFF
    result = sync.import_profiles(bytes(envelope), existing=[])
    assert len(result.errors) > 0


def test_inspect_payload() -> None:
    key = ModelBridgeCrypto.generate_master_key()
    sync = ProfileSync(key, platform="windows")
    envelope = sync.export_profiles([_make_profile("test")])
    info = sync.inspect_payload(envelope)
    assert info["version"] == 1
    assert info["algorithm"] == 2  # AES-GCM


def test_sync_payload_serialization() -> None:
    profiles = [_make_profile("a"), _make_profile("b")]
    payload = SyncPayload(profiles=profiles, platform="macos", app_version="1.0.0")
    data = payload.to_dict()
    restored = SyncPayload.from_dict(data)
    assert len(restored.profiles) == 2
    assert restored.platform == "macos"
    assert restored.app_version == "1.0.0"


def test_empty_profiles() -> None:
    key = ModelBridgeCrypto.generate_master_key()
    sync = ProfileSync(key, platform="linux")
    envelope = sync.export_profiles([])
    result = sync.import_profiles(envelope, existing=[])
    assert result.imported == 0
    assert result.updated == 0
    assert result.skipped == 0


def test_cross_platform_aad() -> None:
    # Export from windows, import on macos (AAD includes platform)
    key = ModelBridgeCrypto.generate_master_key()
    sync_win = ProfileSync(key, platform="windows")
    sync_mac = ProfileSync(key, platform="macos")
    envelope = sync_win.export_profiles([_make_profile("cross")])
    # The import tries multiple platforms, so it should succeed
    result = sync_mac.import_profiles(envelope, existing=[])
    assert result.imported == 1 or result.updated == 1 or result.skipped == 1
    assert len(result.errors) == 0

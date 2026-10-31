"""Tests for the AEGISFORGE-X encryption adapter (Phase MB-1)."""

from __future__ import annotations

import pytest

from modelbridge.security.aegisforge_adapter import (
    ModelBridgeCrypto,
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


def test_generate_master_key() -> None:
    key = ModelBridgeCrypto.generate_master_key()
    assert len(key) == 32


def test_seal_open_round_trip() -> None:
    key = ModelBridgeCrypto.generate_master_key()
    crypto = ModelBridgeCrypto(key)
    data = b'{"profile": "test", "endpoint": "http://localhost:11434"}'
    aad = b"profile:alice"
    envelope = crypto.seal_profile(data, aad=aad)
    recovered = crypto.open_profile(envelope, aad=aad)
    assert recovered == data


def test_wrong_key_rejected() -> None:
    key1 = ModelBridgeCrypto.generate_master_key()
    key2 = ModelBridgeCrypto.generate_master_key()
    crypto1 = ModelBridgeCrypto(key1)
    crypto2 = ModelBridgeCrypto(key2)
    envelope = crypto1.seal_profile(b"secret")
    with pytest.raises(_invalid_tag_error()):
        crypto2.open_profile(envelope)


def test_tampered_envelope_rejected() -> None:
    key = ModelBridgeCrypto.generate_master_key()
    crypto = ModelBridgeCrypto(key)
    envelope = bytearray(crypto.seal_profile(b"secret"))
    envelope[-5] ^= 0xFF
    with pytest.raises(_invalid_tag_error()):
        crypto.open_profile(bytes(envelope))


def test_wrong_aad_rejected() -> None:
    key = ModelBridgeCrypto.generate_master_key()
    crypto = ModelBridgeCrypto(key)
    envelope = crypto.seal_profile(b"secret", aad=b"original")
    with pytest.raises(_invalid_tag_error()):
        crypto.open_profile(envelope, aad=b"altered")


def test_inspect_envelope() -> None:
    key = ModelBridgeCrypto.generate_master_key()
    crypto = ModelBridgeCrypto(key)
    envelope = crypto.seal_profile(b"secret")
    info = crypto.inspect_envelope(envelope)
    assert info["version"] == 1
    assert info["algorithm"] == 2  # AES-GCM


def test_derive_key_from_password() -> None:
    key, salt = ModelBridgeCrypto.derive_key_from_password(b"test-password")
    assert len(key) == 32
    assert len(salt) == 16
    # Same password + salt = same key
    key2, _ = ModelBridgeCrypto.derive_key_from_password(b"test-password", salt=salt)
    assert key == key2


def test_rotate_key() -> None:
    old_key = ModelBridgeCrypto.generate_master_key()
    new_key = ModelBridgeCrypto.generate_master_key()
    crypto_old = ModelBridgeCrypto(old_key)
    profiles = [
        (crypto_old.seal_profile(b"profile1", aad=b"p1"), b"p1"),
        (crypto_old.seal_profile(b"profile2", aad=b"p2"), b"p2"),
    ]
    # rotate_key uses self._key as the OLD key
    new_envelopes = crypto_old.rotate_key(new_key, profiles)
    assert len(new_envelopes) == 2
    # Verify new envelopes open under new key
    crypto_new = ModelBridgeCrypto(new_key)
    assert crypto_new.open_profile(new_envelopes[0], aad=b"p1") == b"profile1"
    assert crypto_new.open_profile(new_envelopes[1], aad=b"p2") == b"profile2"
    # Old key should no longer open new envelopes
    with pytest.raises(_invalid_tag_error()):
        crypto_old.open_profile(new_envelopes[0], aad=b"p1")


def test_invalid_key_rejected() -> None:
    with pytest.raises(ValueError, match="master key must be 32 bytes"):
        ModelBridgeCrypto(b"short")


def test_available() -> None:
    assert ModelBridgeCrypto.available() is True

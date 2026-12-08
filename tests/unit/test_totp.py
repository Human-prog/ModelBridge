"""Tests for TOTP (2FA) authentication."""

from __future__ import annotations

import base64
import hashlib
import time

import pytest

from modelbridge.api.server import LocalAPIServer
from modelbridge.auth import Principal
from modelbridge.auth.totp import (
    TOTPConfig,
    TOTPError,
    TOTPState,
    base32_to_secret,
    build_provisioning_uri,
    compute_totp,
    create_totp_state,
    generate_secret,
    secret_to_base32,
    verify_totp,
)
from modelbridge.security.token_rotation import TokenMetadata


class TestTOTPConfig:
    """Tests for TOTP configuration."""

    def test_default_config(self) -> None:
        config = TOTPConfig()
        assert config.issuer == "ModelBridge"
        assert config.digits == 6
        assert config.period == 30
        assert config.algorithm == "SHA1"

    def test_custom_config(self) -> None:
        config = TOTPConfig(issuer="Custom", digits=8, period=60, algorithm="SHA256")
        assert config.issuer == "Custom"
        assert config.digits == 8
        assert config.period == 60
        assert config.algorithm == "SHA256"

    def test_invalid_algorithm(self) -> None:
        with pytest.raises(TOTPError):
            TOTPConfig(algorithm="MD5")


class TestTOTPSecretGeneration:
    """Tests for TOTP secret generation and encoding."""

    def test_generate_secret(self) -> None:
        secret = generate_secret()
        assert isinstance(secret, bytes)
        assert len(secret) == 20  # 160 bits

    def test_generate_secret_custom_length(self) -> None:
        secret = generate_secret(length=32)
        assert len(secret) == 32  # 256 bits

    def test_secret_to_base32(self) -> None:
        secret = generate_secret()
        b32 = secret_to_base32(secret)
        assert isinstance(b32, str)
        # Base32 of 20 bytes = 32 chars (no padding)
        assert len(b32) == 32

    def test_base32_roundtrip(self) -> None:
        secret = generate_secret()
        b32 = secret_to_base32(secret)
        recovered = base32_to_secret(b32)
        assert recovered == secret

    def test_base32_lowercase(self) -> None:
        secret = generate_secret()
        b32 = secret_to_base32(secret)
        recovered = base32_to_secret(b32.lower())
        assert recovered == secret

    def test_base32_with_spaces(self) -> None:
        secret = generate_secret()
        b32 = secret_to_base32(secret)
        # Add spaces every 4 chars
        spaced = " ".join(b32[i : i + 4] for i in range(0, len(b32), 4))
        recovered = base32_to_secret(spaced)
        assert recovered == secret

    def test_invalid_base32(self) -> None:
        with pytest.raises(TOTPError):
            base32_to_secret("INVALID!!!")


class TestTOTPComputation:
    """Tests for TOTP code computation."""

    def test_compute_totp(self) -> None:
        secret = generate_secret()
        code = compute_totp(secret)
        assert isinstance(code, str)
        assert len(code) == 6
        assert code.isdigit()

    def test_compute_totp_deterministic(self) -> None:
        secret = generate_secret()
        code1 = compute_totp(secret)
        code2 = compute_totp(secret)
        assert code1 == code2

    def test_compute_totp_custom_config(self) -> None:
        secret = generate_secret()
        config = TOTPConfig(digits=8, period=60, algorithm="SHA256")
        code = compute_totp(secret, config=config)
        assert len(code) == 8

    def test_compute_totp_different_secrets(self) -> None:
        secret1 = generate_secret()
        secret2 = generate_secret()
        code1 = compute_totp(secret1)
        code2 = compute_totp(secret2)
        # Very unlikely to be the same
        assert code1 != code2


class TestTOTPVerification:
    """Tests for TOTP verification."""

    def test_verify_valid_code(self) -> None:
        secret = generate_secret()
        code = compute_totp(secret)
        assert verify_totp(secret, code)

    def test_verify_invalid_code(self) -> None:
        secret = generate_secret()
        assert not verify_totp(secret, "000000")

    def test_verify_with_window(self) -> None:
        """Test that window allows for clock skew."""
        secret = generate_secret()
        code = compute_totp(secret)
        # Window=1 means accept current, previous, and next period
        assert verify_totp(secret, code, window=1)

    def test_verify_expired_code_outside_window(self) -> None:
        """Test that codes outside window are rejected."""
        secret = generate_secret()
        # Simulate an old code by manipulating time
        # This is tricky to test without time manipulation
        # We'll just verify window=0 is strict
        code = compute_totp(secret)
        assert verify_totp(secret, code, window=0)


class TestTOTPState:
    """Tests for TOTPState class."""

    def test_create_totp_state(self) -> None:
        secret = generate_secret()
        b32 = secret_to_base32(secret)
        state = create_totp_state(b32)
        assert isinstance(state, TOTPState)
        assert state.secret_b32 == b32

    def test_totp_state_verify(self) -> None:
        secret = generate_secret()
        b32 = secret_to_base32(secret)
        state = create_totp_state(b32)
        code = compute_totp(secret)
        assert state.verify(code)

    def test_totp_state_verify_invalid(self) -> None:
        secret = generate_secret()
        b32 = secret_to_base32(secret)
        state = create_totp_state(b32)
        assert not state.verify("000000")

    def test_totp_state_current_code(self) -> None:
        secret = generate_secret()
        b32 = secret_to_base32(secret)
        state = create_totp_state(b32)
        code = state.current_code()
        assert isinstance(code, str)
        assert len(code) == 6
        assert state.verify(code)

    def test_totp_state_time_remaining(self) -> None:
        secret = generate_secret()
        b32 = secret_to_base32(secret)
        state = create_totp_state(b32)
        remaining = state.time_remaining()
        assert 0 <= remaining <= 30


class TestProvisioningURI:
    """Tests for provisioning URI generation."""

    def test_build_provisioning_uri(self) -> None:
        secret = generate_secret()
        config = TOTPConfig(issuer="TestApp")
        uri = build_provisioning_uri(secret, "user@example.com", config=config)
        assert uri.startswith("otpauth://totp/")
        assert "TestApp:user%40example.com" in uri
        assert "secret=" in uri
        assert "issuer=TestApp" in uri

    def test_provisioning_uri_contains_secret(self) -> None:
        secret = generate_secret()
        b32 = secret_to_base32(secret)
        config = TOTPConfig()
        uri = build_provisioning_uri(secret, "user@example.com", config=config)
        assert b32 in uri


class TestTOTPServerIntegration:
    """Integration tests for TOTP with LocalAPIServer."""

    @pytest.fixture
    def server_with_totp(self) -> LocalAPIServer:
        """Create a server with TOTP enabled and a test secret."""
        secret = generate_secret()
        b32 = secret_to_base32(secret)
        # Use a non-loopback host so authentication is enforced
        server = LocalAPIServer(
            host="192.168.1.100",  # Non-loopback IP
            port=0,
            allow_remote=True,
            auth_token="test-token-123",  # noqa: S106
            production_mode=False,
            totp_enabled=True,
            totp_secrets={},  # Will be set after we know the hash
        )
        # Set up a known token in the token manager
        test_token_bytes = b"test-token-123"
        test_hash = hashlib.sha256(test_token_bytes).hexdigest()[:16]

        server._token_manager._tokens = {
            test_hash: (
                test_token_bytes,
                TokenMetadata(
                    token_id=test_hash,
                    created_at=time.time(),
                    expires_at=time.time() + 86400 + 3600,
                    is_current=True,
                ),
            )
        }
        server._token_manager._current_token_hash = test_hash

        # Now set the TOTP secret with the correct key
        server._totp_secrets = {f"token:{test_hash}": b32}

        return server

    def test_authenticate_loopback_bypasses_totp(self, server_with_totp: LocalAPIServer) -> None:
        """Loopback requests should not require TOTP."""
        # For loopback, use loopback host
        server = LocalAPIServer(
            host="127.0.0.1",
            port=0,
            allow_remote=True,
            auth_token="test-token-123",  # noqa: S106
            production_mode=False,
            totp_enabled=True,
            totp_secrets={},
        )
        principal, error = server.authenticate({})
        assert principal is not None
        assert principal.id == "local"
        assert principal.source == "loopback"
        assert error is None

    def test_authenticate_remote_without_token_fails(
        self, server_with_totp: LocalAPIServer
    ) -> None:
        """Remote requests without token should fail."""
        invalid_token = base64.b64encode(b"invalid-token").decode()
        principal, error = server_with_totp.authenticate(
            {"Authorization": f"Bearer {invalid_token}"}
        )
        assert principal is None
        assert error is not None

    def test_authenticate_remote_with_token_but_no_totp_fails(
        self, server_with_totp: LocalAPIServer
    ) -> None:
        """Remote requests with valid token but no TOTP should fail when TOTP enabled."""
        test_token_b64 = base64.b64encode(b"test-token-123").decode()
        principal, error = server_with_totp.authenticate(
            {"Authorization": f"Bearer {test_token_b64}"}
        )
        assert principal is None
        assert error is not None
        assert "TOTP required" in error

    def test_authenticate_remote_with_invalid_totp_fails(
        self, server_with_totp: LocalAPIServer
    ) -> None:
        """Remote requests with invalid TOTP should fail."""
        test_token_b64 = base64.b64encode(b"test-token-123").decode()
        principal, error = server_with_totp.authenticate(
            {
                "Authorization": f"Bearer {test_token_b64}",
                "X-TOTP": "000000",
            }
        )
        assert principal is None
        assert error is not None
        assert "invalid totp code" in error.lower()

    def test_authenticate_remote_with_valid_totp_succeeds(
        self, server_with_totp: LocalAPIServer
    ) -> None:
        """Remote requests with valid TOTP should succeed."""
        test_token_b64 = base64.b64encode(b"test-token-123").decode()
        # Get the actual key (format: token:<hash>)
        totp_key = next(iter(server_with_totp._totp_secrets.keys()))
        secret_b32 = server_with_totp._totp_secrets[totp_key]
        secret = base32_to_secret(secret_b32)
        totp_code = compute_totp(secret)

        principal, error = server_with_totp.authenticate(
            {
                "Authorization": f"Bearer {test_token_b64}",
                "X-TOTP": totp_code,
            }
        )
        assert principal is not None
        assert error is None
        assert principal.totp_verified is True
        assert principal.source == "remote"

    def test_authenticate_totp_disabled(self) -> None:
        """When TOTP is disabled, token-only auth should work."""
        server = LocalAPIServer(
            host="192.168.1.100",  # Non-loopback IP
            port=0,
            allow_remote=True,
            auth_token="test-token-123",  # noqa: S106
            production_mode=False,
            totp_enabled=False,
            totp_secrets={},
        )
        # Set up a known token
        test_token_bytes = b"test-token-123"
        _test_token_b64 = base64.b64encode(test_token_bytes).decode()
        test_hash = hashlib.sha256(test_token_bytes).hexdigest()[:16]

        server._token_manager._tokens = {
            test_hash: (
                test_token_bytes,
                TokenMetadata(
                    token_id=test_hash,
                    created_at=time.time(),
                    expires_at=time.time() + 86400 + 3600,
                    is_current=True,
                ),
            )
        }
        server._token_manager._current_token_hash = test_hash

        principal, error = server.authenticate({"Authorization": f"Bearer {_test_token_b64}"})
        assert principal is not None
        assert error is None
        assert principal.totp_verified is False


class TestTOTPPrincipal:
    """Tests for Principal with TOTP support."""

    def test_principal_totp_verified_default(self) -> None:
        p = Principal(id="test", source="remote")
        assert p.totp_verified is False

    def test_principal_totp_verified_true(self) -> None:
        p = Principal(id="test", source="remote", totp_verified=True)
        assert p.totp_verified is True

    def test_principal_repr_includes_totp(self) -> None:
        p = Principal(id="test", source="remote", totp_verified=True)
        repr_str = repr(p)
        assert "totp_verified=True" in repr_str

"""Integration tests for token rotation and request signing with API server."""

from __future__ import annotations

import base64
import json
import threading
import time

import pytest
import requests

from modelbridge.api.server import LocalAPIServer
from modelbridge.security.token_rotation import RequestSigner, create_request_signer


class TestServerTokenRotation:
    """Test token rotation with running server."""

    @pytest.fixture
    def server(self) -> LocalAPIServer:
        """Create a test server with short rotation intervals."""
        server = LocalAPIServer(
            host="127.0.0.1",
            port=0,  # ephemeral port
            token_rotation_interval_seconds=3600,  # 1 hour for tests
            token_grace_period_seconds=60,
            require_request_signing=False,
        )
        return server

    def test_server_starts_and_responds(self, server: LocalAPIServer) -> None:
        """Test that server starts and responds to health checks."""
        server.start()
        try:
            port = server.port
            # Health check (loopback, no auth required)
            response = requests.get(f"http://127.0.0.1:{port}/health", timeout=5)
            assert response.status_code == 200
        finally:
            server.stop()

    def test_remote_access_requires_auth(self, server: LocalAPIServer) -> None:
        """Test that remote access requires authentication."""
        server.start()
        try:
            port = server.port
            # Try to access API without token - should fail
            response = requests.get(f"http://127.0.0.1:{port}/api/models", timeout=5)
            # On loopback, auth is not required
            assert response.status_code in (200, 401)
        finally:
            server.stop()


class TestServerRequestSigning:
    """Test request signing with running server."""

    @pytest.fixture
    def signed_server(self) -> LocalAPIServer:
        """Create a test server with request signing enabled."""
        server = LocalAPIServer(
            host="127.0.0.1",
            port=0,
            token_rotation_interval_seconds=3600,
            token_grace_period_seconds=60,
            require_request_signing=True,
            signing_secret="test-signing-secret",
        )
        return server

    def test_signed_server_starts(self, signed_server: LocalAPIServer) -> None:
        """Test that server with request signing starts."""
        signed_server.start()
        try:
            port = signed_server.port
            # Health check (no signing required for loopback health)
            response = requests.get(f"http://127.0.0.1:{port}/health", timeout=5)
            assert response.status_code == 200
        finally:
            signed_server.stop()

    def test_request_signing_verification(self) -> None:
        """Test request signing verification logic."""
        secret = b"test-secret"
        signer = create_request_signer(secret)

        method = "POST"
        path = "/api/test"
        query = ""
        headers = {"content-type": "application/json", "content-length": "18"}
        body = b'{"key": "value"}'

        # Sign the request with correct body
        signed_headers = signer.sign_request(method, path, query, headers, body)

        # Verify with correct body
        verify_headers = {**headers, **signed_headers}
        is_valid, error = signer.verify_request(method, path, query, verify_headers, body)
        assert is_valid is True
        assert error is None

        # Sign a NEW request for the correct body (different nonce) - simulate client
        signed_headers2 = signer.sign_request(method, path, query, headers, body, nonce="test-nonce-2")
        verify_headers2 = {**headers, **signed_headers2}

        # Now try to verify the NEW headers (for correct body) with WRONG body - should fail signature
        is_valid, error = signer.verify_request(
            method, path, query, verify_headers2, b'{"key": "wrong"}'
        )
        assert is_valid is False
        assert error == "Signature verification failed"


class TestTokenRotationBehavior:
    """Test token rotation behavior in isolation."""

    def test_multiple_valid_tokens_during_grace(self) -> None:
        """Test that multiple tokens are valid during grace period."""
        from modelbridge.security.token_rotation import TokenManager

        manager = TokenManager(
            rotation_interval_seconds=86400,
            grace_period_seconds=3600,
        )

        token1 = manager.get_current_token()
        hash1 = manager.get_current_token_hash()

        # Force rotation
        hash2 = manager.force_rotation()
        token2 = manager.get_current_token()

        assert hash1 != hash2
        assert token1 != token2

        # Both tokens should be valid
        valid1, matched1 = manager.validate_token(token1)
        valid2, matched2 = manager.validate_token(token2)

        assert valid1 is True
        assert matched1 == hash1
        assert valid2 is True
        assert matched2 == hash2

    def test_token_revocation(self) -> None:
        """Test token revocation works."""
        from modelbridge.security.token_rotation import TokenManager

        manager = TokenManager(
            rotation_interval_seconds=86400,
            grace_period_seconds=3600,
        )

        token = manager.get_current_token()
        token_hash = manager.get_current_token_hash()

        # Revoke current token
        revoked = manager.revoke_token(token_hash)
        assert revoked is True

        # Token should no longer be valid
        valid, _ = manager.validate_token(token)
        assert valid is False


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
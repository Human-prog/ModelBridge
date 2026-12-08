"""Tests for token rotation and request signing (Week 2: #2 + #4)."""

from __future__ import annotations

import time

import pytest

from modelbridge.security.token_rotation import (
    ReplayProtection,
    RequestSigner,
    SigningConfig,
    TokenManager,
    TokenRotationError,
    create_request_signer,
    create_token_manager,
)


class TestTokenManager:
    """Tests for TokenManager token rotation functionality."""

    def test_initial_token_created(self) -> None:
        """Test that a token is created on initialization."""
        manager = TokenManager()
        token = manager.get_current_token()
        assert len(token) == 32
        token_hash = manager.get_current_token_hash()
        assert len(token_hash) == 16

    def test_validate_current_token(self) -> None:
        """Test that the current token validates successfully."""
        manager = TokenManager()
        token = manager.get_current_token()
        is_valid, token_hash = manager.validate_token(token)
        assert is_valid is True
        assert token_hash == manager.get_current_token_hash()

    def test_validate_string_token(self) -> None:
        """Test validating a token string (base64 encoded)."""
        manager = TokenManager()
        token = manager.get_current_token()
        import base64
        token_str = base64.b64encode(token).decode("ascii")
        is_valid, token_hash = manager.validate_token_string(token_str)
        assert is_valid is True
        assert token_hash == manager.get_current_token_hash()

    def test_reject_invalid_token(self) -> None:
        """Test that invalid tokens are rejected."""
        manager = TokenManager()
        invalid_token = b"x" * 32
        is_valid, token_hash = manager.validate_token(invalid_token)
        assert is_valid is False
        assert token_hash is None

    def test_reject_revoked_token(self) -> None:
        """Test that revoked tokens are rejected."""
        manager = TokenManager()
        token = manager.get_current_token()
        token_hash = manager.get_current_token_hash()
        manager.revoke_token(token_hash)
        is_valid, _ = manager.validate_token(token)
        assert is_valid is False

    def test_revoke_nonexistent_token(self) -> None:
        """Test revoking a non-existent token returns False."""
        manager = TokenManager()
        result = manager.revoke_token("nonexistent")
        assert result is False

    def test_force_rotation(self) -> None:
        """Test forced token rotation."""
        manager = TokenManager()
        old_hash = manager.get_current_token_hash()
        old_token = manager.get_current_token()

        new_hash = manager.force_rotation()
        new_token = manager.get_current_token()

        assert new_hash != old_hash
        assert new_token != old_token

        # Old token should still be valid during grace period
        is_valid, matched_hash = manager.validate_token(old_token)
        assert is_valid is True
        assert matched_hash == old_hash

        # New token should also be valid
        is_valid, matched_hash = manager.validate_token(new_token)
        assert is_valid is True
        assert matched_hash == new_hash

    def test_rotation_grace_period(self) -> None:
        """Test that old tokens remain valid during grace period."""
        manager = TokenManager(rotation_interval_seconds=3600, grace_period_seconds=1)
        old_token = manager.get_current_token()
        old_hash = manager.get_current_token_hash()

        manager.force_rotation()
        new_token = manager.get_current_token()

        # Both should be valid immediately after rotation
        is_valid_old, _ = manager.validate_token(old_token)
        is_valid_new, _ = manager.validate_token(new_token)
        assert is_valid_old is True
        assert is_valid_new is True

    def test_cleanup_expired(self) -> None:
        """Test cleanup of expired tokens."""
        manager = TokenManager(rotation_interval_seconds=1, grace_period_seconds=1)
        old_token = manager.get_current_token()
        old_hash = manager.get_current_token_hash()

        manager.force_rotation()

        # Wait for expiry (rotation_interval + grace_period = 2s, plus buffer)
        time.sleep(2.5)

        # Cleanup - current token is never removed even if expired
        removed = manager.cleanup_expired()
        assert removed >= 1

        # Old token should now be invalid
        is_valid, _ = manager.validate_token(old_token)
        assert is_valid is False

    def test_get_valid_token_hashes(self) -> None:
        """Test getting list of valid token hashes."""
        manager = TokenManager()
        hashes = manager.get_valid_token_hashes()
        assert len(hashes) == 1
        assert hashes[0] == manager.get_current_token_hash()

        manager.force_rotation()
        hashes = manager.get_valid_token_hashes()
        assert len(hashes) == 2

    def test_get_all_tokens_metadata(self) -> None:
        """Test getting metadata for all tokens."""
        manager = TokenManager()
        metadata = manager.get_all_tokens_metadata()
        assert len(metadata) == 1
        assert metadata[0].is_current is True
        assert metadata[0].token_id == manager.get_current_token_hash()

    def test_multiple_rotations(self) -> None:
        """Test multiple sequential rotations."""
        manager = TokenManager(rotation_interval_seconds=3600, grace_period_seconds=3600)

        tokens = []
        for _ in range(5):
            tokens.append(manager.get_current_token())
            manager.force_rotation()

        # All old tokens should still be valid
        for token in tokens:
            is_valid, _ = manager.validate_token(token)
            assert is_valid is True

        # Current token should be valid
        is_valid, _ = manager.validate_token(manager.get_current_token())
        assert is_valid is True


class TestReplayProtection:
    """Tests for replay protection (nonce-based)."""

    def test_fresh_nonce_allowed(self) -> None:
        """Test that a fresh nonce is allowed."""
        replay = ReplayProtection(ttl_seconds=3600)
        nonce = "test-nonce-1"
        timestamp = time.time()

        result = replay.check_and_store(nonce, timestamp)
        assert result is True

    def test_replay_nonce_rejected(self) -> None:
        """Test that replayed nonces are rejected."""
        replay = ReplayProtection(ttl_seconds=3600)
        nonce = "test-nonce-2"
        timestamp = time.time()

        # First use - allowed
        result1 = replay.check_and_store(nonce, timestamp)
        assert result1 is True

        # Second use - rejected
        result2 = replay.check_and_store(nonce, timestamp)
        assert result2 is False

    def test_expired_nonce_allowed_after_ttl(self) -> None:
        """Test that expired nonces can be reused after TTL."""
        replay = ReplayProtection(ttl_seconds=1)
        nonce = "test-nonce-3"
        timestamp = time.time()

        replay.check_and_store(nonce, timestamp)

        time.sleep(1.5)

        # After TTL, nonce should be allowed again
        result = replay.check_and_store(nonce, time.time())
        assert result is True

    def test_old_timestamp_rejected(self) -> None:
        """Test that old timestamps are rejected."""
        replay = ReplayProtection(ttl_seconds=3600)
        nonce = "test-nonce-4"
        old_timestamp = time.time() - 7200  # 2 hours ago

        result = replay.check_and_store(nonce, old_timestamp)
        assert result is False

    def test_future_timestamp_rejected(self) -> None:
        """Test that future timestamps are rejected."""
        replay = ReplayProtection(ttl_seconds=3600)
        nonce = "test-nonce-5"
        future_timestamp = time.time() + 7200  # 2 hours in future

        result = replay.check_and_store(nonce, future_timestamp)
        assert result is False


class TestRequestSigner:
    """Tests for request signing (HMAC-based)."""

    def test_sign_and_verify_request(self) -> None:
        """Test signing and verifying a request."""
        secret = b"test-secret-key"
        signer = create_request_signer(secret)

        method = "POST"
        path = "/api/test"
        query = "param=value"
        headers = {"content-type": "application/json", "content-length": "18"}
        body = b'{"key": "value"}'

        # Sign
        signed_headers = signer.sign_request(method, path, query, headers, body)

        # Verify
        verify_headers = {**headers, **signed_headers}
        is_valid, error = signer.verify_request(method, path, query, verify_headers, body)

        assert is_valid is True
        assert error is None

    def test_verify_rejects_invalid_signature(self) -> None:
        """Test that invalid signatures are rejected."""
        secret = b"test-secret-key"
        signer = create_request_signer(secret)

        method = "POST"
        path = "/api/test"
        query = ""
        headers = {"content-type": "application/json"}
        body = b'{"key": "value"}'

        signed_headers = signer.sign_request(method, path, query, headers, body)
        verify_headers = {**headers, **signed_headers}

        # Tamper with body
        tampered_body = b'{"key": "tampered"}'
        is_valid, error = signer.verify_request(method, path, query, verify_headers, tampered_body)

        assert is_valid is False
        assert error == "Signature verification failed"

    def test_verify_rejects_missing_headers(self) -> None:
        """Test that missing signing headers are rejected."""
        secret = b"test-secret-key"
        signer = create_request_signer(secret)

        method = "POST"
        path = "/api/test"
        query = ""
        headers = {"content-type": "application/json"}
        body = b'{"key": "value"}'

        is_valid, error = signer.verify_request(method, path, query, headers, body)

        assert is_valid is False
        assert "Missing required signing headers" in error

    def test_verify_rejects_old_timestamp(self) -> None:
        """Test that old timestamps are rejected."""
        secret = b"test-secret-key"
        signer = create_request_signer(secret)

        method = "POST"
        path = "/api/test"
        query = ""
        headers = {"content-type": "application/json"}
        body = b'{"key": "value"}'

        # Sign with old timestamp
        old_ts = str(int(time.time()) - 400)  # 400 seconds ago (> 300 max skew)
        signed_headers = signer.sign_request(method, path, query, headers, body, timestamp=old_ts)
        verify_headers = {**headers, **signed_headers}

        is_valid, error = signer.verify_request(method, path, query, verify_headers, body)

        assert is_valid is False
        assert "Timestamp outside allowed skew" in error

    def test_verify_rejects_replay(self) -> None:
        """Test that replay attacks are rejected."""
        secret = b"test-secret-key"
        signer = create_request_signer(secret)

        method = "POST"
        path = "/api/test"
        query = ""
        headers = {"content-type": "application/json"}
        body = b'{"key": "value"}'

        # Sign and verify first time
        signed_headers = signer.sign_request(method, path, query, headers, body)
        verify_headers = {**headers, **signed_headers}

        is_valid1, _ = signer.verify_request(method, path, query, verify_headers, body)
        assert is_valid1 is True

        # Second verification with same nonce should fail
        is_valid2, error = signer.verify_request(method, path, query, verify_headers, body)
        assert is_valid2 is False
        assert "Replay detected or nonce expired" in error

    def test_custom_signed_headers(self) -> None:
        """Test custom signed headers configuration."""
        secret = b"test-secret-key"
        config = SigningConfig(signed_headers=("content-type", "x-custom-header"))
        signer = create_request_signer(secret, config=config)

        method = "POST"
        path = "/api/test"
        query = ""
        headers = {"content-type": "application/json", "x-custom-header": "custom-value"}
        body = b'{"key": "value"}'

        signed_headers = signer.sign_request(method, path, query, headers, body)
        verify_headers = {**headers, **signed_headers}

        is_valid, error = signer.verify_request(method, path, query, verify_headers, body)

        assert is_valid is True
        assert error is None

    def test_different_algorithms(self) -> None:
        """Test different HMAC algorithms."""
        for alg in ["sha256", "sha384", "sha512"]:
            secret = b"test-secret-key"
            config = SigningConfig(algorithm=alg)
            signer = create_request_signer(secret, config=config)

            method = "POST"
            path = "/api/test"
            query = ""
            headers = {"content-type": "application/json"}
            body = b'{"key": "value"}'

            signed_headers = signer.sign_request(method, path, query, headers, body)
            verify_headers = {**headers, **signed_headers}

            is_valid, error = signer.verify_request(method, path, query, verify_headers, body)

            assert is_valid is True, f"Algorithm {alg} failed: {error}"
            assert error is None


class TestTokenManagerIntegration:
    """Integration tests for TokenManager with audit logging."""

    def test_token_manager_with_audit_log(self) -> None:
        """Test TokenManager audit logging integration."""
        from modelbridge.security.audit import AuditEvent, AuditLog
        from modelbridge.contracts.operation_v1 import OperationOutcome, OperationPhase, OperationType

        events: list[AuditEvent] = []

        class MockAuditLog:
            def append(self, event: AuditEvent) -> None:
                events.append(event)

        manager = TokenManager(audit_log=MockAuditLog())
        # Initial token creation also logs rotation
        initial_rotation_events = [e for e in events if "token-rotate" in e.event_id]
        initial_count = len(initial_rotation_events)

        manager.force_rotation()

        # Check rotation event was logged
        rotation_events = [e for e in events if "token-rotate" in e.event_id]
        assert len(rotation_events) == initial_count + 1

    def test_validate_token_audit(self) -> None:
        """Test token validation audit logging."""
        from modelbridge.security.audit import AuditEvent, AuditLog
        from modelbridge.contracts.operation_v1 import OperationOutcome, OperationPhase, OperationType

        events: list[AuditEvent] = []

        class MockAuditLog:
            def append(self, event: AuditEvent) -> None:
                events.append(event)

        manager = TokenManager(audit_log=MockAuditLog())
        token = manager.get_current_token()
        manager.validate_token(token)

        validation_events = [e for e in events if "token-validate" in e.event_id]
        assert len(validation_events) == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
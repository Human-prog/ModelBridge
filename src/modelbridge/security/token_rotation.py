"""Token rotation and request signing for reduced blast radius.

This module provides:
- TokenManager: manages token rotation with grace periods
- RequestSigner: HMAC-based request signing with replay protection
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from dataclasses import dataclass

from modelbridge.contracts.operation_v1 import (
    OperationOutcome,
    OperationPhase,
    OperationType,
)
from modelbridge.security.audit import AuditEvent, AuditLog
from modelbridge.security.securecore import SecureCoreError


@dataclass(frozen=True)
class TokenMetadata:
    """Metadata for a single token in the rotation set."""

    token_id: str  # short identifier (first 16 chars of SHA256)
    created_at: float  # Unix timestamp
    expires_at: float | None  # Unix timestamp, None = no expiry
    is_current: bool = False
    is_revoked: bool = False


class TokenRotationError(SecureCoreError):
    """Raised when token rotation operations fail."""


class TokenManager:
    """Manages a rotating set of bearer tokens with grace periods.

    Supports multiple valid tokens simultaneously to enable zero-downtime rotation.
    Tokens are identified by a short SHA256 hash (16 chars) for audit logging
    without exposing the actual token material.
    """

    def __init__(
        self,
        audit_log: AuditLog | None = None,
        rotation_interval_seconds: int = 86400,  # 24 hours
        grace_period_seconds: int = 3600,  # 1 hour
        token_length: int = 32,
    ) -> None:
        self._audit_log = audit_log
        self._rotation_interval = rotation_interval_seconds
        self._grace_period = grace_period_seconds
        self._token_length = token_length
        self._lock = threading.RLock()

        # Token storage: token_hash -> (token_bytes, metadata)
        self._tokens: dict[str, tuple[bytes, TokenMetadata]] = {}
        self._current_token_hash: str | None = None

        # Generate initial token
        self._rotate_token()

    def _generate_token(self) -> bytes:
        """Generate a new cryptographically secure token."""
        return secrets.token_bytes(self._token_length)

    def _hash_token(self, token: bytes) -> str:
        """Return short hash for token identification."""
        return hashlib.sha256(token).hexdigest()[:16]

    def _rotate_token(self) -> str:
        """Generate a new token and mark it as current. Returns the new token hash."""
        now = time.time()
        new_token = self._generate_token()
        new_hash = self._hash_token(new_token)

        metadata = TokenMetadata(
            token_id=new_hash,
            created_at=now,
            expires_at=now + self._rotation_interval + self._grace_period,
            is_current=True,
        )

        with self._lock:
            # Mark previous current as non-current (but still valid during grace period)
            if self._current_token_hash and self._current_token_hash in self._tokens:
                old_token, old_meta = self._tokens[self._current_token_hash]
                self._tokens[self._current_token_hash] = (
                    old_token,
                    TokenMetadata(
                        token_id=old_meta.token_id,
                        created_at=old_meta.created_at,
                        expires_at=old_meta.expires_at,
                        is_current=False,
                        is_revoked=old_meta.is_revoked,
                    ),
                )

            self._tokens[new_hash] = (new_token, metadata)
            self._current_token_hash = new_hash

            if self._audit_log:
                event = AuditEvent(
                    event_id=f"token-rotate-{new_hash}",
                    operation_id=f"token-rotate-{new_hash}",
                    operation_type=OperationType.CONFIGURATION_APPLY,
                    outcome=OperationOutcome.SUCCESS,
                    phase_reached=OperationPhase.COMPLETE,
                    provider_id="token-manager",
                    model_id="",
                    message=f"Token rotated: {new_hash}",
                    app_version="1.0.0",
                )
                self._audit_log.append(event)

        return new_hash

    def get_current_token(self) -> bytes:
        """Get the current active token (for configuring clients)."""
        with self._lock:
            if self._current_token_hash and self._current_token_hash in self._tokens:
                return self._tokens[self._current_token_hash][0]
            # Should never happen - _rotate_token called in __init__
            new_hash = self._rotate_token()
            return self._tokens[new_hash][0]

    def get_current_token_hash(self) -> str:
        """Get the hash identifier of the current token."""
        with self._lock:
            return self._current_token_hash or ""

    def validate_token(self, token: bytes) -> tuple[bool, str | None]:
        """Validate a token against the rotation set.

        Returns (is_valid, token_hash) where token_hash identifies which token matched.
        """
        token_hash = self._hash_token(token)
        now = time.time()

        with self._lock:
            if token_hash not in self._tokens:
                return False, None

            stored_token, metadata = self._tokens[token_hash]

            # Check revocation
            if metadata.is_revoked:
                return False, None

            # Check expiry
            if metadata.expires_at and now > metadata.expires_at:
                return False, None

            # Constant-time comparison
            if not hmac.compare_digest(stored_token, token):
                return False, None

            # Audit successful validation
            if self._audit_log:
                event = AuditEvent(
                    event_id=f"token-validate-{token_hash}",
                    operation_id=f"token-validate-{token_hash}",
                    operation_type=OperationType.CONFIGURATION_VALIDATE,
                    outcome=OperationOutcome.SUCCESS,
                    phase_reached=OperationPhase.COMPLETE,
                    provider_id="token-manager",
                    model_id="",
                    message=f"Token validated: {token_hash} (current={metadata.is_current})",
                    app_version="1.0.0",
                )
                self._audit_log.append(event)

            return True, token_hash

    def validate_token_string(self, token: str) -> tuple[bool, str | None]:
        """Validate a token string (base64 encoded)."""
        try:
            import base64

            token_bytes = base64.b64decode(token)
        except Exception:
            return False, None
        return self.validate_token(token_bytes)

    def revoke_token(self, token_hash: str) -> bool:
        """Revoke a specific token by its hash identifier."""
        with self._lock:
            if token_hash not in self._tokens:
                return False

            token, metadata = self._tokens[token_hash]
            self._tokens[token_hash] = (
                token,
                TokenMetadata(
                    token_id=metadata.token_id,
                    created_at=metadata.created_at,
                    expires_at=metadata.expires_at,
                    is_current=metadata.is_current,
                    is_revoked=True,
                ),
            )

            if self._audit_log:
                event = AuditEvent(
                    event_id=f"token-revoke-{token_hash}",
                    operation_id=f"token-revoke-{token_hash}",
                    operation_type=OperationType.CONFIGURATION_APPLY,
                    outcome=OperationOutcome.SUCCESS,
                    phase_reached=OperationPhase.COMPLETE,
                    provider_id="token-manager",
                    model_id="",
                    message=f"Token revoked: {token_hash}",
                    app_version="1.0.0",
                )
                self._audit_log.append(event)

            return True

    def cleanup_expired(self) -> int:
        """Remove expired and revoked tokens. Returns count removed."""
        now = time.time()
        removed = 0

        with self._lock:
            to_remove = [
                h
                for h, (_, meta) in self._tokens.items()
                if meta.is_revoked or (meta.expires_at and now > meta.expires_at)
            ]
            for h in to_remove:
                # Don't remove the current token even if expired (shouldn't happen)
                if h != self._current_token_hash:
                    del self._tokens[h]
                    removed += 1

        return removed

    def force_rotation(self) -> str:
        """Force immediate token rotation. Returns new token hash."""
        with self._lock:
            return self._rotate_token()

    def get_all_tokens_metadata(self) -> list[TokenMetadata]:
        """Get metadata for all tokens (for monitoring/debugging)."""
        with self._lock:
            return [meta for _, meta in self._tokens.values()]

    def get_valid_token_hashes(self) -> list[str]:
        """Get list of currently valid token hashes."""
        now = time.time()
        with self._lock:
            return [
                meta.token_id
                for _, meta in self._tokens.values()
                if not meta.is_revoked and (meta.expires_at is None or now <= meta.expires_at)
            ]


@dataclass
class SigningConfig:
    """Configuration for request signing."""

    # HMAC algorithm (SHA256, SHA384, SHA512)
    algorithm: str = "sha256"
    # Header names
    signature_header: str = "X-Signature"
    timestamp_header: str = "X-Timestamp"
    nonce_header: str = "X-Nonce"
    # Replay protection
    max_timestamp_skew_seconds: int = 300  # 5 minutes
    nonce_ttl_seconds: int = 3600  # 1 hour
    nonce_store_path: str | None = None  # persist nonces across restarts
    # Required signed headers (in order)
    signed_headers: tuple[str, ...] = ("content-type", "content-length", "x-timestamp", "x-nonce")


class ReplayProtection:
    """Nonce-based replay protection with TTL and disk persistence."""

    def __init__(self, ttl_seconds: int = 3600, store_path: str | None = None) -> None:
        self._ttl = ttl_seconds
        self._store_path = store_path
        self._nonces: dict[str, float] = {}  # nonce -> timestamp
        self._lock = threading.Lock()
        self._load()

    def _load(self) -> None:
        """Load persisted nonces from disk (best-effort)."""
        if not self._store_path:
            return
        try:
            with open(self._store_path, encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                self._nonces = {str(k): float(v) for k, v in data.items()}
        except (FileNotFoundError, json.JSONDecodeError, OSError, ValueError):
            self._nonces = {}

    def _save(self) -> None:
        """Persist current nonces to disk (best-effort, atomic)."""
        if not self._store_path:
            return
        try:
            os.makedirs(os.path.dirname(self._store_path) or ".", exist_ok=True)
            tmp = self._store_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self._nonces, fh)
            os.replace(tmp, self._store_path)
        except OSError:
            pass

    def check_and_store(self, nonce: str, timestamp: float) -> bool:
        """Check if nonce is fresh and store it. Returns True if allowed."""
        now = time.time()

        # Check timestamp freshness first
        if abs(now - timestamp) > self._ttl:
            return False

        with self._lock:
            # Clean expired nonces
            cutoff = now - self._ttl
            self._nonces = {n: t for n, t in self._nonces.items() if t > cutoff}

            # Check and store
            if nonce in self._nonces:
                return False

            self._nonces[nonce] = timestamp
            self._save()
            return True


class RequestSigner:
    """HMAC-based request signing with replay protection.

    Signing process:
    1. Canonicalize request: method + path + query + signed headers + body hash
    2. Create signing string: timestamp + nonce + canonicalized request
    3. HMAC-SHA256(signing_string, secret_key) -> signature
    4. Verify: recompute and constant-time compare
    """

    def __init__(
        self,
        secret_key: bytes,
        config: SigningConfig | None = None,
        replay_protection: ReplayProtection | None = None,
    ) -> None:
        self._secret_key = secret_key
        self._config = config or SigningConfig()
        self._replay = replay_protection or ReplayProtection(
            self._config.nonce_ttl_seconds, self._config.nonce_store_path
        )

    def _get_algorithm(self) -> str:
        """Return hashlib algorithm name."""
        return self._config.algorithm.lower().replace("-", "")

    def _hash_body(self, body: bytes) -> str:
        """Return hex digest of request body."""
        return hashlib.sha256(body).hexdigest()

    def _canonicalize_request(
        self,
        method: str,
        path: str,
        query: str,
        headers: dict[str, str],
        body: bytes,
    ) -> str:
        """Create canonical request string for signing."""
        parts = [
            method.upper(),
            path,
            query,
        ]

        # Signed headers in defined order
        for header_name in self._config.signed_headers:
            value = headers.get(header_name, "")
            parts.append(f"{header_name.lower()}:{value.strip()}")

        # Body hash
        parts.append(self._hash_body(body))

        return "\n".join(parts)

    def _create_signing_string(
        self,
        timestamp: str,
        nonce: str,
        canonical_request: str,
    ) -> str:
        """Create the string to be signed."""
        return f"{timestamp}\n{nonce}\n{canonical_request}"

    def _compute_signature(self, signing_string: str) -> str:
        """Compute HMAC signature."""
        alg = self._get_algorithm()
        signature = hmac.new(self._secret_key, signing_string.encode("utf-8"), alg).hexdigest()
        return f"{alg}={signature}"

    def sign_request(
        self,
        method: str,
        path: str,
        query: str,
        headers: dict[str, str],
        body: bytes,
        timestamp: str | None = None,
        nonce: str | None = None,
    ) -> dict[str, str]:
        """Sign a request and return headers to add.

        Returns dict with signature, timestamp, and nonce headers.
        """
        ts = timestamp or str(int(time.time()))
        nc = nonce or secrets.token_urlsafe(16)

        canonical = self._canonicalize_request(method, path, query, headers, body)
        signing_string = self._create_signing_string(ts, nc, canonical)
        signature = self._compute_signature(signing_string)

        return {
            self._config.signature_header: signature,
            self._config.timestamp_header: ts,
            self._config.nonce_header: nc,
        }

    def verify_request(
        self,
        method: str,
        path: str,
        query: str,
        headers: dict[str, str],
        body: bytes,
    ) -> tuple[bool, str | None]:
        """Verify a signed request.

        Returns (is_valid, error_message).
        """
        # Extract signing headers
        signature = headers.get(self._config.signature_header, "")
        timestamp_str = headers.get(self._config.timestamp_header, "")
        nonce = headers.get(self._config.nonce_header, "")

        if not signature or not timestamp_str or not nonce:
            return False, "Missing required signing headers"

        # Verify timestamp freshness
        try:
            timestamp = int(timestamp_str)
        except ValueError:
            return False, "Invalid timestamp format"

        now = time.time()
        if abs(now - timestamp) > self._config.max_timestamp_skew_seconds:
            return False, "Timestamp outside allowed skew"

        # Verify nonce (replay protection)
        if not self._replay.check_and_store(nonce, timestamp):
            return False, "Replay detected or nonce expired"

        # Recompute signature
        canonical = self._canonicalize_request(method, path, query, headers, body)
        signing_string = self._create_signing_string(timestamp_str, nonce, canonical)
        expected_signature = self._compute_signature(signing_string)

        # Constant-time comparison
        if not hmac.compare_digest(signature, expected_signature):
            return False, "Signature verification failed"

        return True, None


def create_token_manager(
    audit_log: AuditLog | None = None,
    rotation_interval_seconds: int = 86400,
    grace_period_seconds: int = 3600,
) -> TokenManager:
    """Factory function for TokenManager."""
    return TokenManager(
        audit_log=audit_log,
        rotation_interval_seconds=rotation_interval_seconds,
        grace_period_seconds=grace_period_seconds,
    )


def create_request_signer(
    secret_key: bytes,
    config: SigningConfig | None = None,
) -> RequestSigner:
    """Factory function for RequestSigner."""
    return RequestSigner(secret_key=secret_key, config=config)

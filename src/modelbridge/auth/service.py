"""Authentication service for signup, login, verification, and session management.

Phase 1: Local password-based authentication integrated with the existing
JSON persistence layer and SecureCore credential model.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from modelbridge.auth.account import (
    _ENTERPRISE_PLAN,
    _FREE_PLAN,
    _LOCKOUT_SECONDS,
    _MAX_LOGIN_ATTEMPTS,
    _PRO_PLAN,
    Account,
    AccountAlreadyExistsError,
    can_use_feature,
    create_account,
    verify_password,
)
from modelbridge.communication.email import (
    create_password_reset_token,
    create_verification_token,
    is_token_valid,
    send_password_reset_email,
    send_verification_email,
)
from modelbridge.config.paths import resolve_paths
from modelbridge.core.errors import NotFoundError
from modelbridge.persistence.storage import StorageEngine

_LOGGER = logging.getLogger(__name__)

# Session signing secret for HMAC verification of session tokens.
# Derived from MODELBRIDGE_SESSION_SECRET env var; falls back to a
# generated key at import time (sessions invalidate on restart when unset).
_SESSION_SIGNING_SECRET: bytes = os.environ.get("MODELBRIDGE_SESSION_SECRET", "").encode("utf-8")
if not _SESSION_SIGNING_SECRET:
    _SESSION_SIGNING_SECRET = base64.urlsafe_b64encode(os.urandom(32))


def _sign_session_token(payload: bytes) -> str:
    """Return an HMAC-SHA256 signature hex digest for *payload*."""
    return hmac.new(_SESSION_SIGNING_SECRET, payload, hashlib.sha256).hexdigest()


def _parse_utc(value: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp as a timezone-aware UTC datetime."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _token_digest(token: str) -> str:
    """SHA-256 digest for an opaque token (matches communication.email)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


_PASSWORD_RESET_COLLECTION = "password_resets"  # noqa: S105
_EMAIL_VERIFICATION_COLLECTION = "email_verifications"
_SESSION_COLLECTION = "sessions"
_TOKEN_TTL_HOURS = 24

# Per-IP login budget for the HTTP login endpoint.  Failures consume the
# budget; successful logins do not.  Mirrors the HTTP handler's expectations
# (RateLimitError is mapped to 429 by the API server).
_MAX_LOGIN_IP_ATTEMPTS = 10
_IP_WINDOW_SECONDS = 300


class RateLimitError(Exception):
    """Raised when a client exceeds its per-IP login attempt budget."""


class AuthService:
    """Local authentication service with password-based accounts."""

    def __init__(self, storage_engine: StorageEngine | None = None) -> None:
        self._paths = resolve_paths()
        self._storage = storage_engine or StorageEngine(state_dir=self._paths.storage_dir)
        self._ip_attempts: dict[str, list[float]] = {}
        self._ip_attempts_lock = threading.Lock()

    @property
    def rate_limit_retry_after(self) -> int:
        """Seconds to wait before another login attempt is accepted."""
        return _IP_WINDOW_SECONDS

    def _ip_rate_limit_remaining(self, client_ip: str, max_attempts: int) -> bool:
        """Return True when client_ip has budget left in the current window."""
        with self._ip_attempts_lock:
            now = time.monotonic()
            window_start = now - _IP_WINDOW_SECONDS
            attempts = [t for t in self._ip_attempts.get(client_ip, []) if t > window_start]
            self._ip_attempts[client_ip] = attempts
            return len(attempts) < max_attempts

    def _record_ip_attempt(self, client_ip: str) -> None:
        """Record one failed login attempt for client_ip."""
        with self._ip_attempts_lock:
            now = time.monotonic()
            window_start = now - _IP_WINDOW_SECONDS
            attempts = [t for t in self._ip_attempts.get(client_ip, []) if t > window_start]
            attempts.append(now)
            self._ip_attempts[client_ip] = attempts

    # ---- Account management ----

    def signup(
        self, email: str, password: str, business_ids: list[str] | None = None
    ) -> tuple[Account, str]:
        """Create a new user account.

        Args:
            email: User's email address (unique identifier).
            password: Clear-text password (hashed immediately).

        Returns:
            Tuple of (Account instance, verification_token).

        Raises:
            AccountAlreadyExistsError: If email already registered.
            AccountError: If account creation fails.
        """
        # Check if account already exists
        existing = self._find_account_by_email(email)
        if existing is not None:
            # Do not echo the submitted address or reveal account existence.
            raise AccountAlreadyExistsError("unable to create account with those details")

        # Create the account
        account = create_account(email, password, business_ids=business_ids)

        # Persist the account
        storage_account = account.to_storage_dict()
        self._storage.upsert_account(storage_account)

        # Generate email verification token
        verification_token = self._generate_verification_token(email, account_id=account.id)

        _LOGGER.info("New account signed up: %s", email)

        return account, verification_token[0]

    def _find_account_by_email(self, email: str) -> Account | None:
        """Find an account by email address."""
        try:
            accounts = self._storage.list_accounts()
            for acc_data in accounts:
                acc = Account.model_validate_storage(acc_data)
                if acc.email == email.lower().strip():
                    return acc
            return None
        except Exception as exc:
            _LOGGER.warning("Failed to lookup account by email: %s", exc)
            return None

    def _purge_token_records(self, collection: str, account_id: str) -> None:
        """Delete all outstanding token records for an account."""
        for record in self._storage.list_records(collection):
            if record.get("account_id") == account_id:
                record_id = record.get("id")
                if isinstance(record_id, str):
                    self._storage.delete_record(collection, record_id)

    def _generate_verification_token(
        self, email: str, *, account_id: str | None = None
    ) -> tuple[str, str]:
        """Generate and persist a time-limited, single-use verification token."""
        token, token_hash = create_verification_token(email)
        if account_id:
            self._purge_token_records(_EMAIL_VERIFICATION_COLLECTION, account_id)
            now = datetime.now(UTC)
            self._storage.write_record(
                _EMAIL_VERIFICATION_COLLECTION,
                token_hash,
                {
                    "account_id": account_id,
                    "token_hash": token_hash,
                    "created_at": now.isoformat(),
                    "expires_at": (now + timedelta(hours=_TOKEN_TTL_HOURS)).isoformat(),
                },
            )
        # Fire-and-forget: send the verification email
        try:
            verification_link = f"{self._paths.web_url}/auth/verify?token={token}"
            send_verification_email(email, verification_link)
        except Exception:
            # Never fail signup because of email delivery
            _LOGGER.warning("Failed to send verification email to %s", email)
        return token, token_hash

    def verify_email(self, token: str, token_hash: str | None = None) -> bool:
        """Verify a user's email address using a persisted single-use token.

        The token hash and expiry are stored server-side; only the SHA-256
        hash of the presented token is compared (constant time) and the
        record is deleted on success so a token cannot be replayed.
        """
        if not token:
            return False
        try:
            computed_hash = _token_digest(token)
            if token_hash is not None and not is_token_valid(token_hash, token):
                _LOGGER.warning("Invalid verification token: hash mismatch")
                return False
            record = self._storage.read_record(_EMAIL_VERIFICATION_COLLECTION, computed_hash)
            if record is None:
                _LOGGER.warning("Invalid verification token")
                return False
            if not hmac.compare_digest(str(record.get("token_hash", "")), computed_hash):
                return False
            expires_at = _parse_utc(record.get("expires_at"))
            if expires_at is None or datetime.now(UTC) > expires_at:
                self._storage.delete_record(_EMAIL_VERIFICATION_COLLECTION, computed_hash)
                _LOGGER.warning("Verification token expired")
                return False
            account_id = record.get("account_id")
            account = self._find_account_by_id(str(account_id)) if account_id else None
            if account is None:
                self._storage.delete_record(_EMAIL_VERIFICATION_COLLECTION, computed_hash)
                return False
            # Single-use: consume before mutating the account.
            self._storage.delete_record(_EMAIL_VERIFICATION_COLLECTION, computed_hash)
            account.is_verified = True
            account.login_attempts = 0
            account.locked_until = None
            self._storage.upsert_account(account.to_storage_dict())
            _LOGGER.info("Email verified for account: %s", account.email)
            return True
        except Exception as exc:
            _LOGGER.error("Email verification failed: %s", exc)
            return False

    # ---- Authentication ----

    def login(
        self,
        email: str,
        password: str,
        client_ip: str | None = None,
    ) -> tuple[Account | None, str | None]:
        """Authenticate a user and return account + session token.

        Args:
            email: User's email address.
            password: Clear-text password.
            client_ip: Optional client IP for the per-IP login budget.

        Returns:
            Tuple of (Account, session_token) on success,
            (None, error_message) on failure.  Raises RateLimitError when
            the client IP has exhausted its attempt budget.
        """
        if client_ip is not None and not self._ip_rate_limit_remaining(
            client_ip, _MAX_LOGIN_IP_ATTEMPTS
        ):
            raise RateLimitError("Too many login attempts; please try again later")

        account = self._find_account_by_email(email)
        if account is None:
            if client_ip is not None:
                self._record_ip_attempt(client_ip)
            return None, "Invalid email or password"

        # Check if account is locked
        if self.is_account_locked(account.login_attempts, account.locked_until):
            if client_ip is not None:
                self._record_ip_attempt(client_ip)
            return None, "Account locked due to too many failed login attempts. Try again later."

        # Verify password
        if not verify_password(password, account.password_hash):
            # Increment login attempts
            account.login_attempts += 1

            # Check if we need to lock the account
            if account.login_attempts >= _MAX_LOGIN_ATTEMPTS:
                account.locked_until = self.compute_lockout_until()

            # Persist updated attempt count
            storage_account = account.to_storage_dict()
            self._storage.upsert_account(storage_account)

            if client_ip is not None:
                self._record_ip_attempt(client_ip)

            return None, "Invalid email or password"

        # Login successful - reset attempts
        account.login_attempts = 0
        account.locked_until = None
        account.last_login = datetime.now(UTC)

        # Persist updated account
        storage_account = account.to_storage_dict()
        self._storage.upsert_account(storage_account)

        # Generate session token
        session_token = self._generate_session_token(account)

        _LOGGER.info("User logged in: %s", account.email)

        return account, session_token

    @staticmethod
    def is_account_locked(login_attempts: int, locked_until: datetime | str | None) -> bool:
        """Check if an account is currently locked out."""
        if login_attempts < _MAX_LOGIN_ATTEMPTS:
            return False
        if locked_until is None:
            return False
        if isinstance(locked_until, str):
            locked_until = _parse_utc(locked_until)
        if locked_until is None:
            return False
        return datetime.now(UTC) < locked_until

    @staticmethod
    def compute_lockout_until() -> datetime | None:
        """Compute the lockout expiration time after max attempts reached."""
        return datetime.now(UTC) + timedelta(seconds=_LOCKOUT_SECONDS)

    def _generate_session_token(self, account: Account) -> str:
        """Generate a persisted, time-limited, HMAC-signed session token."""
        now = datetime.now(UTC)
        expires_at = now + timedelta(hours=12)
        jti = secrets.token_urlsafe(16)
        token_data = {
            "account_id": account.id,
            "email": account.email,
            "issued_at": now.isoformat(),
            "expires_at": expires_at.isoformat(),
            "verified": account.is_verified,
            "jti": jti,
        }
        payload = json.dumps(token_data, sort_keys=True).encode("utf-8")
        sig = _sign_session_token(payload)
        token_data["sig"] = sig
        self._storage.write_record(
            _SESSION_COLLECTION,
            jti,
            {
                "account_id": account.id,
                "created_at": now.isoformat(),
                "expires_at": expires_at.isoformat(),
                "revoked": False,
            },
        )
        return base64.urlsafe_b64encode(json.dumps(token_data).encode("utf-8")).decode("utf-8")

    @staticmethod
    def _decode_session_claims(token: str) -> dict[str, Any] | None:
        """Verify a session token signature and return its claims, else None."""
        try:
            decoded = base64.urlsafe_b64decode(token.encode("utf-8")).decode("utf-8")
            data = json.loads(decoded)
            if not isinstance(data, dict):
                return None
            sig = data.pop("sig", None)
            if not sig or not isinstance(sig, str):
                _LOGGER.warning("Session token missing signature")
                return None
            payload = json.dumps(data, sort_keys=True).encode("utf-8")
            expected = _sign_session_token(payload)
            if not hmac.compare_digest(sig, expected):
                _LOGGER.warning("Session token signature mismatch")
                return None
            return data
        except Exception:
            return None

    def validate_session(self, token: str) -> Account | None:
        """Validate a session token and return the associated account.

        The token must carry a valid HMAC signature, be unexpired, and match
        a non-revoked server-side session record (enabling revocation).
        """
        try:
            data = self._decode_session_claims(token)
            if data is None:
                return None
            expires_at = _parse_utc(data.get("expires_at"))
            if expires_at is None or datetime.now(UTC) > expires_at:
                _LOGGER.warning("Session token expired")
                return None
            jti = data.get("jti")
            account_id = data.get("account_id")
            if not isinstance(jti, str) or not isinstance(account_id, str):
                return None
            session_record = self._storage.read_record(_SESSION_COLLECTION, jti)
            if session_record is None or session_record.get("revoked"):
                return None
            if session_record.get("account_id") != account_id:
                return None
            session_expiry = _parse_utc(session_record.get("expires_at"))
            if session_expiry is not None and datetime.now(UTC) > session_expiry:
                return None
            account = self._find_account_by_id(account_id)
            if account is None or not account.is_verified:
                return None
            return account
        except Exception as exc:
            _LOGGER.warning("Session validation failed: %s", exc)
            return None

    def revoke_session(self, token: str) -> bool:
        """Revoke a single session token. Returns True if a session was revoked."""
        data = self._decode_session_claims(token)
        if data is None:
            return False
        jti = data.get("jti")
        if not isinstance(jti, str):
            return False
        record = self._storage.read_record(_SESSION_COLLECTION, jti)
        if record is None:
            return False
        record["revoked"] = True
        self._storage.write_record(_SESSION_COLLECTION, jti, record)
        return True

    def revoke_all_sessions(self, account_id: str) -> int:
        """Revoke every active session for an account. Returns count revoked."""
        count = 0
        for record in self._storage.list_records(_SESSION_COLLECTION):
            if record.get("account_id") != account_id or record.get("revoked"):
                continue
            jti = record.get("id")
            if not isinstance(jti, str):
                continue
            stored = self._storage.read_record(_SESSION_COLLECTION, jti)
            if stored is None:
                continue
            stored["revoked"] = True
            self._storage.write_record(_SESSION_COLLECTION, jti, stored)
            count += 1
        return count

    def _find_account_by_id(self, account_id: str) -> Account | None:
        """Find an account by its internal ID."""
        try:
            accounts = self._storage.list_accounts()
            for acc_data in accounts:
                acc = Account.model_validate_storage(acc_data)
                if acc.id == account_id:
                    return acc
            return None
        except Exception as exc:
            _LOGGER.warning("Failed to lookup account by ID: %s", exc)
            return None

    # ---- Password reset ----

    def request_password_reset(self, email: str) -> tuple[str | None, str | None]:
        """Request a password reset link.

        Args:
            email: User's email address.

        Returns:
            Tuple of (reset_token, error_message) on success/failure.
            On success the reset_token is emailed to the user; on failure
            (account not found) both values are None (fail-closed).
        """
        account = self._find_account_by_email(email)
        if account is None:
            # Don't reveal whether account exists (fail-closed)
            return None, "Invalid email or password"

        # Generate reset token and persist only its hash with an expiry.
        token, token_hash = create_password_reset_token(account)
        self._purge_token_records(_PASSWORD_RESET_COLLECTION, account.id)
        now = datetime.now(UTC)
        self._storage.write_record(
            _PASSWORD_RESET_COLLECTION,
            token_hash,
            {
                "account_id": account.id,
                "token_hash": token_hash,
                "created_at": now.isoformat(),
                "expires_at": (now + timedelta(hours=_TOKEN_TTL_HOURS)).isoformat(),
            },
        )
        _LOGGER.info("Password reset requested for: %s", email)

        # Fire-and-forget: send the password-reset email
        try:
            reset_link = f"{self._paths.web_url}/auth/reset-password?token={token}"
            send_password_reset_email(email, reset_link)
        except Exception:
            # Never fail the flow because of email delivery
            _LOGGER.warning("Failed to send password-reset email to %s", email)

        return token, None

    def _generate_password_reset_token(self, account: Account) -> tuple[str, str]:
        """Generate a time-limited password reset token.

        Returns ``(token, token_hash)``.  The token_hash should be persisted
        for single-use validation during the reset flow.

        The token is valid for 24 hours from issuance.
        """
        token, token_hash = create_password_reset_token(account)
        return token, token_hash

    def reset_password(self, token: str, new_password: str, token_hash: str | None = None) -> bool:
        """Reset password using a persisted, single-use reset token.

        The account is updated in place so identity, plan, status, trial,
        cancellation state, and business memberships are preserved.  All
        existing sessions for the account are revoked on success.
        """
        if not token or not new_password:
            return False
        try:
            computed_hash = _token_digest(token)
            if token_hash is not None and not is_token_valid(token_hash, token):
                _LOGGER.warning("Password reset failed: hash mismatch")
                return False
            record = self._storage.read_record(_PASSWORD_RESET_COLLECTION, computed_hash)
            if record is None:
                _LOGGER.warning("Password reset failed: unknown token")
                return False
            if not hmac.compare_digest(str(record.get("token_hash", "")), computed_hash):
                return False
            expires_at = _parse_utc(record.get("expires_at"))
            if expires_at is None or datetime.now(UTC) > expires_at:
                self._storage.delete_record(_PASSWORD_RESET_COLLECTION, computed_hash)
                _LOGGER.warning("Password reset token expired")
                return False
            account_id = record.get("account_id")
            account = self._find_account_by_id(str(account_id)) if account_id else None
            if account is None:
                self._storage.delete_record(_PASSWORD_RESET_COLLECTION, computed_hash)
                return False

            replacement = create_account(account.email, new_password)
            # Update the existing account in place (preserve id/plan/status/etc).
            account.password_hash = replacement.password_hash
            account.login_attempts = 0
            account.locked_until = None
            self._storage.upsert_account(account.to_storage_dict())
            # Single-use: consume the token only after the account update succeeds.
            self._storage.delete_record(_PASSWORD_RESET_COLLECTION, computed_hash)
            self.revoke_all_sessions(account.id)
            _LOGGER.info("Password reset completed for account: %s", account.id)
            return True
        except Exception as exc:
            _LOGGER.error("Password reset failed: %s", exc)
            return False

    # ---- Billing & Subscription ---

    def update_plan(self, email: str, new_plan: str) -> Account:
        """Update a user's subscription plan.

        Args:
            email: User's email address.
            new_plan: New plan name (free, pro, enterprise).

        Returns:
            Updated Account instance.

        Raises:
            AccountNotFoundError: If the account doesn't exist.
            ValueError: If the plan name is invalid.
        """
        if new_plan not in [_FREE_PLAN, _PRO_PLAN, _ENTERPRISE_PLAN]:
            raise ValueError(
                f"Invalid plan: {new_plan}. Must be one of: {_FREE_PLAN}, {_PRO_PLAN}, {_ENTERPRISE_PLAN}"
            )

        account = self._find_account_by_email(email)
        if account is None:
            raise NotFoundError(f"Account not found: {email}")

        # Update the plan and status
        account.plan = new_plan
        account.status = "active"
        # Clear trial ends if moving to a paid plan
        if new_plan != _FREE_PLAN:
            account.trial_ends_at = None

        # Persist the updated account
        storage_account = account.to_storage_dict()
        self._storage.upsert_account(storage_account)

        _LOGGER.info("Plan updated for %s: %s -> %s", email, account.plan, new_plan)
        return account

    def get_plan(self, email: str) -> dict[str, Any] | None:
        """Get a user's current subscription plan and status.

        Args:
            email: User's email address.

        Returns:
            Dictionary with plan details, or None if account not found.
        """
        account = self._find_account_by_email(email)
        if account is None:
            return None

        return {
            "email": account.email,
            "plan": account.plan or _FREE_PLAN,
            "status": account.status or "active",
            "trial_ends_at": account.trial_ends_at,
            "can_use_feature": lambda feature: can_use_feature(account.plan, feature),
        }

    def check_feature_access(self, email: str, feature: str) -> bool:
        """Check if a user can access a feature based on their plan.

        Phase 4: Feature-gated access based on subscription plan.

        Args:
            email: User's email address.
            feature: The feature name to check.

        Returns:
            True if the user's plan has access to the feature.
        """
        account = self._find_account_by_email(email)
        if account is None:
            return False

        return can_use_feature(account.plan, feature)

    def start_trial(self, email: str) -> Account:
        """Start a trial period for a user account.

        Phase 4: Trial period management.

        Args:
            email: User's email address.

        Returns:
            Updated Account instance with trial started.

        Raises:
            AccountNotFoundError: If the account doesn't exist.
        """
        account = self._find_account_by_email(email)
        if account is None:
            raise NotFoundError(f"Account not found: {email}")

        from datetime import UTC, datetime

        # Set trial to end in 14 days
        trial_ends = (datetime.now(UTC) + timedelta(days=14)).isoformat()
        account.trial_ends_at = trial_ends
        account.status = "trial"

        # Persist the updated account
        storage_account = account.to_storage_dict()
        self._storage.upsert_account(storage_account)

        _LOGGER.info("Trial started for %s, ends at %s", email, trial_ends)
        return account


def authenticate(token: str) -> bool:
    """Authenticate a user using an SSO token.

    Args:
        token: The SSO authentication token.

    Returns:
        True if authentication succeeds, False otherwise.

    Note:
        Phase 2 does not yet integrate a real SSO identity provider.
        This function deliberately rejects every token until SSO is wired up,
        so it never silently accepts an attacker-supplied bearer token.
    """
    # Fail-closed: SSO is not yet implemented; reject all tokens.
    _LOGGER.warning("SSO authentication attempted but SSO integration is not yet implemented")
    return False

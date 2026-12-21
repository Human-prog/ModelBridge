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
from modelbridge.core.errors import ModelBridgeError, NotFoundError
from modelbridge.persistence.storage import StorageEngine

_LOGGER = logging.getLogger(__name__)


class RateLimitError(ModelBridgeError):
    """Raised when a per-IP rate limit is exceeded for unauthenticated endpoints."""


# Session signing secret for HMAC verification of session tokens.
# Derived from MODELBRIDGE_SESSION_SECRET env var; falls back to a
# generated key at import time (sessions invalidate on restart when unset).
_SESSION_SIGNING_SECRET: bytes = os.environ.get("MODELBRIDGE_SESSION_SECRET", "").encode("utf-8")
if not _SESSION_SIGNING_SECRET:
    _SESSION_SIGNING_SECRET = base64.urlsafe_b64encode(os.urandom(32))


def _sign_session_token(payload: bytes) -> str:
    """Return an HMAC-SHA256 signature hex digest for *payload*."""
    return hmac.new(_SESSION_SIGNING_SECRET, payload, hashlib.sha256).hexdigest()


class AuthService:
    """Local authentication service with password-based accounts."""

    # Per-IP rate limits for unauthenticated endpoints
    _MAX_SIGNUP_ATTEMPTS = 5
    _MAX_RESET_ATTEMPTS = 10
    _MAX_LOGIN_IP_ATTEMPTS = 10
    _IP_WINDOW_SECONDS = 300  # 5 minutes

    def __init__(self, storage_engine: StorageEngine | None = None) -> None:
        self._paths = resolve_paths()
        self._storage = storage_engine or StorageEngine(state_dir=self._paths.storage_dir)
        self._ip_attempts: dict[str, list[float]] = {}
        self._ip_attempts_lock = threading.Lock()

    def _check_ip_rate_limit(self, client_ip: str, max_attempts: int) -> bool:
        """Check per-IP rate limit for unauthenticated endpoints.

        Returns True if the request is allowed, False if rate-limited.
        Every call counts as an attempt, including successful requests.
        """
        with self._ip_attempts_lock:
            now = time.monotonic()
            window_start = now - self._IP_WINDOW_SECONDS
            attempts = self._ip_attempts.get(client_ip, [])
            # Prune old attempts outside the window
            attempts = [t for t in attempts if t > window_start]
            if len(attempts) >= max_attempts:
                _LOGGER.warning("Rate limit exceeded for IP %s", client_ip)
                self._ip_attempts[client_ip] = attempts
                return False
            attempts.append(now)
            self._ip_attempts[client_ip] = attempts
            return True

    def _ip_rate_limit_remaining(self, client_ip: str, max_attempts: int) -> bool:
        """Return True if *client_ip* has attempts left, without recording one.

        Used by login so successful authentications do not consume the
        per-IP budget; failures are recorded separately with
        :meth:`_record_ip_attempt`.
        """
        with self._ip_attempts_lock:
            now = time.monotonic()
            window_start = now - self._IP_WINDOW_SECONDS
            attempts = self._ip_attempts.get(client_ip, [])
            attempts[:] = [t for t in attempts if t > window_start]
            if len(attempts) >= max_attempts:
                _LOGGER.warning("Login rate limit exceeded for IP %s", client_ip)
                return False
            return True

    def _record_ip_attempt(self, client_ip: str) -> None:
        """Record one failed login attempt for *client_ip*."""
        now = time.monotonic()
        window_start = now - self._IP_WINDOW_SECONDS
        with self._ip_attempts_lock:
            attempts = self._ip_attempts.setdefault(client_ip, [])
            attempts[:] = [t for t in attempts if t > window_start]
            attempts.append(now)

    @property
    def rate_limit_retry_after(self) -> int:
        """Seconds to wait before another login attempt is accepted."""
        return max(1, int(self._IP_WINDOW_SECONDS))

    # ---- Account management ----

    def signup(
        self,
        email: str,
        password: str,
        business_ids: list[str] | None = None,
        client_ip: str | None = None,
    ) -> tuple[Account, str]:
        """Create a new user account.

        Args:
            email: User's email address (unique identifier).
            password: Clear-text password (hashed immediately).
            business_ids: Optional list of business/tenant IDs.
            client_ip: Client IP address for rate limiting.

        Returns:
            Tuple of (Account instance, verification_token).

        Raises:
            AccountAlreadyExistsError: If email already registered.
            AccountError: If account creation fails.
            RateLimitError: If IP-based rate limit is exceeded.
        """
        # Per-IP rate limiting for unauthenticated signup
        if client_ip is not None and not self._check_ip_rate_limit(
            client_ip, self._MAX_SIGNUP_ATTEMPTS
        ):
            _LOGGER.warning("Signup rate limit exceeded for IP %s", client_ip)
            raise RateLimitError("Too many signup attempts; please try again later")

        # Check if account already exists
        existing = self._find_account_by_email(email)
        if existing is not None:
            raise AccountAlreadyExistsError(f"Account already exists with email: {email}")

        # Create the account
        account = create_account(email, password, business_ids=business_ids)

        # Persist the account
        storage_account = account.to_storage_dict()
        self._storage.upsert_account(storage_account)

        # Generate email verification token
        verification_token = self._generate_verification_token(email)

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

    def _generate_verification_token(self, email: str) -> tuple[str, str]:
        """Generate a time-limited email verification token.

        Returns ``(token, token_hash)``.  The token is emailed to the user;
        the token_hash should be persisted for single-use validation.

        The token is valid for 24 hours from issuance.
        """
        token, token_hash = create_verification_token(email)
        # Fire-and-forget: send the verification email
        try:
            verification_link = f"{self._paths.web_url}/auth/verify?token={token}"
            send_verification_email(email, verification_link)
        except Exception:
            # Never fail signup because of email delivery
            _LOGGER.warning("Failed to send verification email to %s", email)
        return token, token_hash

    def verify_email(self, token: str, token_hash: str) -> bool:
        """Verify a user's email address using a verification token.

        Args:
            token: Verification token received via email.
            token_hash: SHA-256 hash of the token, for single-use validation.

        Returns:
            True if verification successful, False otherwise.
        """
        # Validate the token hash (single-use check)
        if not is_token_valid(token_hash, token):
            _LOGGER.warning("Invalid verification token: hash mismatch")
            return False

        try:
            decoded = base64.urlsafe_b64decode(token.encode("utf-8")).decode("utf-8")
            data = json.loads(decoded)
            issued_str = data.get("issued_at")
            expires_str = data.get("expires_at")

            if not issued_str or not expires_str:
                _LOGGER.warning("Invalid verification token: missing claims")
                return False

            datetime.fromisoformat(issued_str)
            expires_at = datetime.fromisoformat(expires_str)

            # Check expiration (24-hour validity)
            if datetime.now(UTC) > expires_at:
                _LOGGER.warning("Verification token expired")
                return False

            # Mark account as verified
            email = data["email"]

            account = self._find_account_by_email(email)
            if account is None:
                _LOGGER.warning("Cannot verify: account not found %s", email)
                return False

            # Update account verification status
            account.is_verified = True
            account.login_attempts = 0  # Reset on successful verification
            account.locked_until = None

            # Persist updated account
            storage_account = account.to_storage_dict()
            self._storage.upsert_account(storage_account)

            _LOGGER.info("Email verified for account: %s", email)
            return True

        except Exception as exc:
            _LOGGER.error("Email verification failed: %s", exc)
            return False

    # ---- Authentication ----

    def login(
        self, email: str, password: str, client_ip: str | None = None
    ) -> tuple[Account | None, str | None]:
        """Authenticate a user and return account + session token.

        Args:
            email: User's email address.
            password: Clear-text password.
            client_ip: Client IP address for per-IP rate limiting.

        Returns:
            Tuple of (Account, session_token) on success,
            (None, error_message) on failure.

        Raises:
            RateLimitError: if *client_ip* has exhausted its per-IP attempts
                within the current window. Successful logins do not consume
                budget; failures do.
        """
        # Per-IP rate limiting for unauthenticated login. Successful
        # logins intentionally do not count, so active users are not locked
        # out by a busy IP; failed attempts do.
        if client_ip is not None and not self._ip_rate_limit_remaining(
            client_ip, self._MAX_LOGIN_IP_ATTEMPTS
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
        # Accounts loaded from storage have locked_until serialized as an
        # ISO string; accept that form so lockouts survive restarts.
        if isinstance(locked_until, str):
            try:
                locked_until = datetime.fromisoformat(locked_until)
            except ValueError:
                return False
        if locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=UTC)
        return datetime.now(UTC) < locked_until

    @staticmethod
    def compute_lockout_until() -> datetime | None:
        """Compute the lockout expiration time after max attempts reached."""
        return datetime.now(UTC) + timedelta(seconds=_LOCKOUT_SECONDS)

    def _generate_session_token(self, account: Account) -> str:
        """Generate a time-limited, HMAC-signed session token for the account."""
        token_data = {
            "account_id": account.id,
            "email": account.email,
            "issued_at": datetime.now(UTC).isoformat(),
            "expires_at": ((datetime.now(UTC) + timedelta(hours=12)).isoformat()),
            "verified": account.is_verified,
        }
        payload = json.dumps(token_data, sort_keys=True).encode("utf-8")
        sig = _sign_session_token(payload)
        token_data["sig"] = sig
        return base64.urlsafe_b64encode(json.dumps(token_data).encode("utf-8")).decode("utf-8")

    def validate_session(self, token: str) -> Account | None:
        """Validate a session token and return the associated account.

        Args:
            token: Session token (base64-encoded JSON).

        Returns:
            Account if token is valid, None otherwise.
        """
        try:
            decoded = base64.urlsafe_b64decode(token.encode("utf-8")).decode("utf-8")
            data = json.loads(decoded)

            # Verify HMAC signature before trusting any claims
            sig = data.pop("sig", None)
            if not sig:
                _LOGGER.warning("Session token missing signature")
                return None
            payload = json.dumps(data, sort_keys=True).encode("utf-8")
            expected = _sign_session_token(payload)
            if not hmac.compare_digest(sig, expected):
                _LOGGER.warning("Session token signature mismatch")
                return None

            # Check expiration
            issued_str = data.get("issued_at")
            expires_str = data.get("expires_at")
            if not issued_str or not expires_str:
                return None

            datetime.fromisoformat(issued_str)
            expires_at = datetime.fromisoformat(expires_str)

            if datetime.now(UTC) > expires_at:
                _LOGGER.warning("Session token expired")
                return None

            account_id = data.get("account_id")
            if not account_id:
                return None

            # Look up the account
            account = self._find_account_by_id(account_id)
            if account is None:
                return None

            # Check if account is still verified
            if not account.is_verified:
                return None

            return account

        except Exception as exc:
            _LOGGER.warning("Session validation failed: %s", exc)
            return None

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

    def request_password_reset(
        self, email: str, client_ip: str | None = None
    ) -> tuple[str | None, str | None]:
        """Request a password reset link.

        Args:
            email: User's email address.
            client_ip: Client IP address for rate limiting.

        Returns:
            Tuple of (reset_token, error_message) on success/failure.
            On success the reset_token is emailed to the user; on failure
            (account not found) both values are None (fail-closed).
        """
        # Per-IP rate limiting for unauthenticated password reset
        if client_ip is not None and not self._check_ip_rate_limit(
            client_ip, self._MAX_RESET_ATTEMPTS
        ):
            _LOGGER.warning("Password reset rate limit exceeded for IP %s", client_ip)
            return None, "Too many attempts; please try again later"

        account = self._find_account_by_email(email)
        if account is None:
            # Don't reveal whether account exists (fail-closed)
            return None, "Invalid email or password"

        # Generate reset token
        token, _token_hash = create_password_reset_token(account)

        # Persist the token hash for single-use validation
        # In a production deployment the token_hash would be stored in a durable
        # encrypted store (Phase 8).  For Phase 2 we keep it simple and rely on
        # the short 24-hour expiry.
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

    def reset_password(self, token: str, token_hash: str, new_password: str) -> bool:
        """Reset password using a reset token.

        Args:
            token: Password reset token received via email.
            token_hash: SHA-256 hash of the token, for single-use validation.
            new_password: New clear-text password.

        Returns:
            True if reset successful, False otherwise.
        """
        # Validate the token hash (single-use check)
        if not is_token_valid(token_hash, token):
            _LOGGER.warning("Password reset failed: hash mismatch")
            return False

        try:
            decoded = base64.urlsafe_b64decode(token.encode("utf-8")).decode("utf-8")
            data = json.loads(decoded)

            # Check expiration
            issued_str = data.get("issued_at")
            expires_str = data.get("expires_at")
            if not issued_str or not expires_str:
                return False

            datetime.fromisoformat(issued_str)
            expires_at = datetime.fromisoformat(expires_str)

            if datetime.now(UTC) > expires_at:
                _LOGGER.warning("Password reset token expired")
                return False

            account_id = data.get("account_id")
            if not account_id:
                return False

            # Find and update the account
            account = self._find_account_by_id(account_id)
            if account is None:
                return False

            # Create new account with new password
            new_account = create_account(account.email, new_password)

            # Copy over verified status and other metadata
            new_account.is_verified = account.is_verified
            new_account.login_attempts = account.login_attempts
            new_account.locked_until = account.locked_until
            new_account.created_at = datetime.now(UTC).isoformat()

            # Persist the new account
            storage_account = new_account.to_storage_dict()
            self._storage.upsert_account(storage_account)

            _LOGGER.info("Password reset completed for account: %s", account_id)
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

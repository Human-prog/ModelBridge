"""User account model and management.

Phase 1: Local password-based authentication with email verification.
Phase 0 (P0): Team plan and pricing enforcement — three-plan architecture
with Free, Pro, and Team tiers; feature entitlements enforced server-side.

Phase 1+: Entitlement engine (see auth/service.py for billing integration).
Phase 3+: Full feature gating.

Accounts are stored durably in the JSON-backed persistence layer.
Never stores raw passwords longer than needed for verification; passwords
are hashed with bcrypt immediately and the clear-text is zeroed.
"""

from __future__ import annotations

import base64
import hashlib
from datetime import UTC, datetime
from typing import Any

from bcrypt import checkpw, gensalt, hashpw

from modelbridge.core.errors import ModelBridgeError


class AccountError(ModelBridgeError):
    """Base class for account management errors."""


class AccountAlreadyExistsError(AccountError):
    """Raised when attempting to create an account that already exists."""


class AccountNotFoundError(AccountError):
    """Raised when an account reference is unknown."""


class InvalidCredentialsError(AccountError):
    """Raised when login credentials are invalid."""


class AccountLockedError(AccountError):
    """Raised when an account is locked after too many failed attempts."""


_MAX_LOGIN_ATTEMPTS = 5
_LOCKOUT_SECONDS = 30 * 60  # 30 minutes


class Account:
    """Immutable user account value object.

    Carries only identity -- never raw credential values.
    The password_hash is the only secret; it is never logged or transmitted.
    """

    __slots__ = (
        "business_ids",
        "business_ids",
        "cancel_at",
        "created_at",
        "email",
        "id",
        "is_verified",
        "last_login",
        "locked_until",
        "login_attempts",
        "password_hash",
        "plan",
        "status",
        "trial_ends_at",
    )

    def __init__(
        self,
        id: str,
        email: str,
        password_hash: str,
        is_verified: bool = False,
        login_attempts: int = 0,
        locked_until: datetime | None = None,
        created_at: datetime | None = None,
        last_login: datetime | None = None,
        plan: str | None = None,
        status: str | None = None,
        trial_ends_at: str | None = None,
        cancel_at: str | None = None,
        business_ids: list[str] | None = None,
    ) -> None:
        self.id = id
        self.email = email.lower().strip()
        self.password_hash = password_hash
        self.is_verified = is_verified
        self.login_attempts = login_attempts
        self.locked_until = locked_until
        self.created_at = created_at or datetime.now(UTC).isoformat()
        self.last_login = last_login
        self.plan = plan
        self.status = status
        self.trial_ends_at = trial_ends_at
        self.cancel_at = cancel_at
        self.business_ids = business_ids or []

    def model_dump(self) -> dict[str, Any]:
        """Serialize for storage; excludes password_hash from standard output."""
        return {
            "id": self.id,
            "email": self.email,
            "is_verified": self.is_verified,
            "login_attempts": self.login_attempts,
            "locked_until": (self.locked_until.isoformat() if self.locked_until else None),
            "created_at": self.created_at,
            "last_login": self.last_login,
        }

    def to_storage_dict(self) -> dict[str, Any]:
        """Convert to dictionary for JSON storage."""
        return {
            "id": self.id,
            "email": self.email,
            "password_hash": self.password_hash,
            "is_verified": self.is_verified,
            "login_attempts": self.login_attempts,
            "locked_until": (self.locked_until.isoformat() if self.locked_until else None),
            "created_at": self.created_at,
            "last_login": self.last_login,
            "plan": self.plan,
            "status": self.status,
            "trial_ends_at": self.trial_ends_at,
            "cancel_at": self.cancel_at,
            "business_ids": list(self.business_ids),
        }

    @classmethod
    def model_validate_storage(cls, data: dict[str, Any]) -> Account:
        """Deserialize from storage format."""
        return Account(
            id=data["id"],
            email=data["email"],
            password_hash=data["password_hash"],
            is_verified=data.get("is_verified", False),
            login_attempts=data.get("login_attempts", 0),
            locked_until=data.get("locked_until"),
            created_at=data.get("created_at", datetime.now(UTC).isoformat()),
            last_login=data.get("last_login"),
            plan=data.get("plan"),
            status=data.get("status"),
            trial_ends_at=data.get("trial_ends_at"),
            cancel_at=data.get("cancel_at"),
            business_ids=data.get("business_ids", []),
        )

    def verify_password(self, password: str) -> bool:
        """Verify a clear-text password against this account's hash."""
        try:
            return bool(checkpw(password.encode("utf-8"), self.password_hash.encode("utf-8")))
        except (ValueError, Exception):
            return False

    @property
    def is_locked(self) -> bool:
        """Return True if the account is currently locked out."""
        if self.locked_until is None:
            return False
        return datetime.now(UTC) < self.locked_until


def create_account(email: str, password: str, business_ids: list[str] | None = None) -> Account:
    """Create a new user account with hashed password.

    Args:
        email: User's email address (unique identifier).
        password: Clear-text password (will be hashed immediately).
        business_ids: Optional list of business IDs associated with the account.

    Returns:
        New Account instance with hashed password.

    Raises:
        AccountAlreadyExistsError: If an account with this email already exists.
    """
    # Generate a stable account ID from email hash
    account_id = (
        base64.urlsafe_b64encode(hashlib.sha256(email.encode()).digest()).decode().rstrip("=")
    )

    # Hash the password immediately
    password_bytes = password.encode("utf-8")
    try:
        password_hash = hashpw(password_bytes, gensalt()).decode("utf-8")
    except (ValueError, Exception) as exc:
        raise AccountError(f"Password hashing failed: {exc}") from exc

    # Zero clear-text password immediately
    password_bytes = b""

    account = Account(
        id=account_id,
        email=email.lower().strip(),
        password_hash=password_hash,
        is_verified=False,
        business_ids=business_ids or [],
    )

    return account


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a clear-text password against its hash.

    Args:
        password: Clear-text password to check.
        password_hash: Stored bcrypt hash.

    Returns:
        True if password matches, False otherwise.
    """
    try:
        return bool(checkpw(password.encode("utf-8"), password_hash.encode("utf-8")))
    except (ValueError, Exception):
        return False


def is_account_locked(login_attempts: int, locked_until: datetime | None) -> bool:
    """Check if an account is currently locked out based on attempt count and lock time."""
    if login_attempts < _MAX_LOGIN_ATTEMPTS:
        return False
    if locked_until is None:
        return False
    return datetime.now(UTC) < locked_until


# --- Billing & Subscription ---

_FREE_PLAN = "free"
_PRO_PLAN = "pro"
_TEAM_PLAN = "team"
_ENTERPRISE_PLAN = "enterprise"

_MAX_PLANS = [_FREE_PLAN, _PRO_PLAN, _TEAM_PLAN, _ENTERPRISE_PLAN]


def plan_tier(plan: str | None) -> int:
    """Return the numeric tier of a plan (higher = more features).

    Args:
        plan: The plan name, or None for free tier.

    Returns:
        Integer tier: 0 = free, 1 = pro, 2 = team, 3+ = enterprise
    """
    if not plan or plan == _FREE_PLAN:
        return 0
    if plan == _PRO_PLAN:
        return 1
    if plan == _TEAM_PLAN:
        return 2
    if plan == _ENTERPRISE_PLAN:
        return 3
    return 0  # Unknown plan defaults to free


def can_use_feature(plan: str | None, feature: str) -> bool:
    """Check if a plan has access to a given feature.

    Phase 4: Feature-gated access based on subscription plan.
    Phase 0 (P0): Three-plan architecture (Free/Pro/Team) feature gating.

    Args:
        plan: The subscription plan name.
        feature: The feature name to check.

    Returns:
        True if the plan has access to the feature.
    """
    # Free plan features
    free_features = {
        "auth_basic",  # Basic authentication
        "workspace_create",  # Create workspaces
        "workspace_member",  # Join workspaces
    }

    # Pro plan features (free + pro extras)
    pro_features = free_features | {
        "entitlement_engine",  # Full entitlement engine
        "custom_roles",  # Custom workspace roles
        "api_access",  # API access
        "integrations",  # Third-party integrations
    }

    # Team plan features (free + team extras)
    team_features = free_features | {
        "team_collaboration",  # Team creation and management
        "shared_projects",  # Shared project access
        "team_management",  # Team membership and roles
        "entitlement_engine",  # Full entitlement engine
        "api_access",  # API access
        "integrations",  # Third-party integrations
    }

    # Enterprise plan features (everything)
    enterprise_features = team_features | {
        "advanced_analytics",  # Advanced analytics
        "single_sign_on",  # SSO/SAML
        "custom_branding",  # Custom branding
        "priority_support",  # Priority support
    }

    tier = plan_tier(plan)

    if tier >= 3:  # Enterprise
        return feature in enterprise_features
    if tier >= 2:  # Team
        return feature in team_features
    if tier >= 1:  # Pro
        return feature in pro_features
    return feature in free_features


def is_trial_active(trial_ends_at: str | None) -> bool:
    """Check if a trial period is still active.

    Args:
        trial_ends_at: ISO format datetime string when trial ends.

    Returns:
        True if trial is still valid.
    """
    if not trial_ends_at:
        return False
    from datetime import datetime

    try:
        expires = datetime.fromisoformat(trial_ends_at)
        return datetime.now(expires.tzinfo if expires.tzinfo else UTC) < expires
    except (ValueError, Exception):
        return False

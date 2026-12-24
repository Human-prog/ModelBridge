"""Email transport service for account communication.

Phase 2 (P2): Email delivery for verification, password resets, and account notifications.

Supports SMTP transport via configuration. All credentials use environment variables
or an approved secrets mechanism; never hardcoded.

Token security:
- Tokens are unpredictable (cryptographically generated).
- Tokens have expiration times.
- Tokens are single-use and invalidated after use.
- Tokens are never exposed in logs or application data.
- Fail-closed: do not reveal whether an account exists.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import smtplib
import uuid
from email.message import EmailMessage

from modelbridge.auth.account import Account

_LOGGER = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

#: Default SMTP host (can be overridden via environment variable)
SMTP_HOST = os.environ.get("MODELBRIDGE_SMTP_HOST", "localhost")

#: Default SMTP port (can be overridden via environment variable)
SMTP_PORT = int(os.environ.get("MODELBRIDGE_SMTP_PORT", "25"))

#: Default SMTP username (can be overridden via environment variable)
SMTP_USER = os.environ.get("MODELBRIDGE_SMTP_USER", None)

#: Default SMTP password (can be overridden via environment variable)
SMTP_PASSWORD = os.environ.get("MODELBRIDGE_SMTP_PASSWORD", None)

#: Default from address for outgoing emails
DEFAULT_FROM_ADDRESS = os.environ.get(
    "MODELBRIDGE_DEFAULT_FROM_ADDRESS", "no-reply@modelbridge.local"
)

#: Whether email sending is enabled (default: True for production, False for test)
EMAIL_ENABLED = os.environ.get("MODELBRIDGE_EMAIL_ENABLED", "1") not in ("0", "false", "False")


# ---------------------------------------------------------------------------
# Token generation
# ---------------------------------------------------------------------------


def _generate_token() -> str:
    """Generate a cryptographically unpredictable token.

    Returns a base64-encoded 32-byte token.
    """
    raw = uuid.uuid4().bytes + os.urandom(16)
    return base64.urlsafe_b64encode(raw).decode("utf-8").rstrip("=")


def _hash_token(token: str) -> str:
    """Hash a token for secure storage comparison.

    Uses SHA-256; the hash is what's stored, never the plaintext token.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Email sending
# ---------------------------------------------------------------------------


def _send_smtp(email: str, subject: str, body: str, from_address: str | None = None) -> None:
    """Send an email via SMTP.

    Raises :class:`smtplib.SMTPException` on delivery failure.
    The caller should catch and log; never expose raw credential values.
    """
    if not EMAIL_ENABLED:
        _LOGGER.info(
            "Email sending disabled; would send: %s -> %s: %s",
            from_address or "(auto)",
            email,
            subject,
        )
        return

    msg = EmailMessage()
    msg["From"] = from_address or DEFAULT_FROM_ADDRESS
    msg["To"] = email
    msg["Subject"] = subject
    msg.set_content(body)

    try:
        host = SMTP_HOST
        port = SMTP_PORT
        user = SMTP_USER
        password = SMTP_PASSWORD

        if user and password:
            with smtplib.SMTP(host, port) as server:
                server.starttls()
                server.login(user, password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port) as server:
                server.send_message(msg)

        _LOGGER.info("Email sent: %s -> %s", msg["From"], email)
    except Exception as exc:
        _LOGGER.error("Failed to send email to %s: %s", email, exc)
        raise


def send_email(email: str, subject: str, body: str, from_address: str | None = None) -> None:
    """Send an email to the specified recipient.

    Wraps ``_send_smtp``; intended for use by the authentication and billing
    services.  Delivery failures are logged; the application continues in
    degraded mode (e.g., unverified accounts can still function if the operator
    chooses to allow it).
    """
    _send_smtp(email, subject, body, from_address)


# ---------------------------------------------------------------------------
# Verification & Password-Reset Tokens
# ---------------------------------------------------------------------------

# In a production deployment these would be stored in a durable, encrypted store
# (e.g., OS vault via SecureCore, Phase 8).  For Phase 2 the tokens are
# short-lived (24 h) and single-use; the service layer handles invalidation.

# Key naming convention (for documentation; actual storage is service-specific):
#   verification:<account_id> -> token_hash
#   password_reset:<account_id> -> token_hash


def create_verification_token(email: str) -> tuple[str, str]:
    """Create a verification token for the given email.

    Returns ``(token, token_hash)``.  The token_hash is what should be persisted
    (hashed for security) and the token itself is what is emailed to the user.

    The token is valid for 24 hours from issuance.
    """
    token = _generate_token()
    token_hash = _hash_token(token)
    _LOGGER.info("Created verification token for %s", email)
    return token, token_hash


def create_password_reset_token(account: Account) -> tuple[str, str]:
    """Create a password-reset token for the given account.

    Returns ``(token, token_hash)``.  The token_hash is what should be persisted
    (hashed for security) and the token itself is what is emailed to the user.

    The token is valid for 24 hours from issuance.
    """
    token = _generate_token()
    token_hash = _hash_token(token)
    _LOGGER.info("Created password-reset token for account %s", account.id)
    return token, token_hash


def is_token_valid(token_hash: str, token: str) -> bool:
    """Verify a token against its stored hash.

    Returns True if the token matches the hash, False otherwise.
    Used to check single-use token validity after the user clicks a link.
    """
    if not token_hash:
        return False
    return hmac.compare_digest(_hash_token(token), token_hash)


# ---------------------------------------------------------------------------
# Email Templates
# ---------------------------------------------------------------------------

VERIFICATION_TEMPLATE = """\
Hello!

Welcome to ModelBridge. Please verify your email address by clicking the link below:

{verification_link}

This link will expire in 24 hours.

If you did not sign up for ModelBridge, you can safely ignore this email.

-- The ModelBridge Team

(This is an automated message; please do not reply.)
"""

PASSWORD_RESET_TEMPLATE = """  # noqa: S105  # nosec: B105
Hello!

You requested a password reset for your ModelBridge account. Please use the link below to set a new password:

{reset_link}

This link will expire in 24 hours.

If you did not request a password reset, you can safely ignore this email.

-- The ModelBridge Team

(This is an automated message; please do not reply.)
"""  # noqa: S105

INVITATION_TEMPLATE = """\
Hello!

You have been invited to join a ModelBridge workspace. To accept the invitation, please click the link below:

{invitation_link}

This link will expire in 48 hours.

If you believe you received this email in error, please contact the workspace owner.

-- The ModelBridge Team

(This is an automated message; please do not reply.)
"""

SUBSCRIPTION_CONFIRMATION_TEMPLATE = """\
Hello!

Your ModelBridge subscription has been confirmed. You now have access to {plan_name} features.

Your subscription will renew automatically on {renewal_date}.

If you have any questions, please contact support.

-- The ModelBridge Team

(This is an automated message; please do not reply.)
"""

PAYMENT_FAILURE_TEMPLATE = """\
Hello!

We attempted to process your ModelBridge subscription payment but it failed.
Please update your payment method to continue uninterrupted service.

Update your payment at: {payment_url}

This message was sent to: {email}

-- The ModelBridge Team

(This is an automated message; please do not reply.)
"""

SUBSCRIPTION_CANCELLATION_TEMPLATE = """\
Hello!

Your ModelBridge subscription has been canceled. You will continue to have access
until the end of your current billing period.

If you change your mind, you can resubscribe at any time.

-- The ModelBridge Team

(This is an automated message; please do not reply.)
"""

TEAM_INVITATION_TEMPLATE = """\
Hello!

You have been invited to join a ModelBridge team. To accept the invitation, please
click the link below:

{invitation_link}

This link will expire in 48 hours.

If you believe you received this email in error, please contact the inviter.

-- The ModelBridge Team

(This is an automated message; please do not reply.)
"""

# ---------------------------------------------------------------------------
# Public API used by AuthService
# ---------------------------------------------------------------------------


def send_verification_email(
    email: str, verification_link: str, from_address: str | None = None
) -> None:
    """Send a verification email to the user.

    Args:
        email: User's email address.
        verification_link: Full URL the user should click to verify.
        from_address: Optional override for the sender address.
    """
    body = VERIFICATION_TEMPLATE.format(verification_link=verification_link)
    send_email(email, "Verify your ModelBridge account", body, from_address)


def send_password_reset_email(email: str, reset_link: str, from_address: str | None = None) -> None:
    """Send a password-reset email to the user.

    Args:
        email: User's email address.
        reset_link: Full URL the user should click to reset their password.
        from_address: Optional override for the sender address.
    """
    body = PASSWORD_RESET_TEMPLATE.format(reset_link=reset_link)
    send_email(email, "Reset your ModelBridge password", body, from_address)


def send_invitation_email(
    email: str, invitation_link: str, from_address: str | None = None
) -> None:
    """Send a workspace invitation email to the user.

    Args:
        email: User's email address.
        invitation_link: Full URL the user should click to accept the invitation.
        from_address: Optional override for the sender address.
    """
    body = INVITATION_TEMPLATE.format(invitation_link=invitation_link)
    send_email(email, "You have been invited to a ModelBridge workspace", body, from_address)


def send_subscription_confirmation_email(
    email: str, plan_name: str, renewal_date: str, from_address: str | None = None
) -> None:
    """Send a subscription confirmation email to the user.

    Args:
        email: User's email address.
        plan_name: Name of the subscribed plan (e.g. "Pro").
        renewal_date: ISO-format date the subscription renews.
        from_address: Optional override for the sender address.
    """
    body = SUBSCRIPTION_CONFIRMATION_TEMPLATE.format(plan_name=plan_name, renewal_date=renewal_date)
    send_email(email, "Your ModelBridge subscription is confirmed", body, from_address)


def send_payment_failure_email(
    email: str, payment_url: str, from_address: str | None = None
) -> None:
    """Send a payment-failure notification email to the user.

    Args:
        email: User's email address.
        payment_url: URL where the user can update their payment method.
        from_address: Optional override for the sender address.
    """
    body = PAYMENT_FAILURE_TEMPLATE.format(email=email, payment_url=payment_url)
    send_email(email, "Payment failed - ModelBridge subscription", body, from_address)


def send_subscription_cancellation_email(email: str, from_address: str | None = None) -> None:
    """Send a subscription-cancellation notification email to the user.

    Args:
        email: User's email address.
        from_address: Optional override for the sender address.
    """
    body = SUBSCRIPTION_CANCELLATION_TEMPLATE
    send_email(email, "Your ModelBridge subscription has been canceled", body, from_address)


def send_team_invitation_email(
    email: str, invitation_link: str, from_address: str | None = None
) -> None:
    """Send a team invitation email to the user.

    Args:
        email: User's email address.
        invitation_link: Full URL the user should click to accept the team invitation.
        from_address: Optional override for the sender address.
    """
    body = TEAM_INVITATION_TEMPLATE.format(invitation_link=invitation_link)
    send_email(email, "You have been invited to a ModelBridge team", body, from_address)

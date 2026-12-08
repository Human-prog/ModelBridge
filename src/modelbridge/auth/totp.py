"""TOTP (Time-based One-Time Password) support for 2FA.

Implements RFC 6238 TOTP using HMAC-SHA1 (standard for authenticator apps).
Compatible with Google Authenticator, Authy, 1Password, Microsoft Authenticator, etc.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from typing import Final

# Standard TOTP parameters (RFC 6238)
DEFAULT_DIGITS: Final[int] = 6
DEFAULT_PERIOD: Final[int] = 30  # seconds
DEFAULT_ALGORITHM: Final[str] = "SHA1"  # Required for authenticator app compatibility
DEFAULT_ISSUER: Final[str] = "ModelBridge"

SUPPORTED_ALGORITHMS: Final[frozenset[str]] = frozenset({"SHA1", "SHA256", "SHA512"})


@dataclass(frozen=True)
class TOTPConfig:
    """Configuration for TOTP generation and validation."""

    digits: int = DEFAULT_DIGITS
    period: int = DEFAULT_PERIOD
    algorithm: str = DEFAULT_ALGORITHM
    issuer: str = DEFAULT_ISSUER

    def __post_init__(self) -> None:
        if self.algorithm.upper() not in SUPPORTED_ALGORITHMS:
            raise TOTPError(f"Unsupported algorithm: {self.algorithm}")
        # Normalize algorithm name
        object.__setattr__(self, "algorithm", self.algorithm.upper())


class TOTPError(Exception):
    """Raised when TOTP operations fail."""


def generate_secret(length: int = 20) -> bytes:
    """Generate a cryptographically secure TOTP secret.

    Args:
        length: Secret length in bytes (default 20 = 160 bits, RFC 6238 minimum).

    Returns:
        Random secret bytes.
    """
    return secrets.token_bytes(length)


def secret_to_base32(secret: bytes) -> str:
    """Encode secret as Base32 string (RFC 4648, no padding)."""
    return base64.b32encode(secret).decode("ascii").rstrip("=")


def base32_to_secret(b32: str) -> bytes:
    """Decode Base32 string to secret bytes.

    Accepts padded or unpadded Base32, with or without spaces, case-insensitive.
    """
    # Remove spaces and convert to uppercase
    cleaned = b32.replace(" ", "").replace("\t", "").replace("\n", "").upper()
    # Add padding if needed
    padding = "=" * ((8 - len(cleaned) % 8) % 8)
    try:
        return base64.b32decode(cleaned + padding)
    except Exception as e:
        raise TOTPError(f"Invalid Base32 secret: {e}") from e


def compute_totp(
    secret: bytes,
    *,
    timestamp: int | None = None,
    config: TOTPConfig | None = None,
) -> str:
    """Compute TOTP code for a given secret and timestamp.

    Args:
        secret: The shared secret bytes.
        timestamp: Unix timestamp (default: current time).
        config: TOTP configuration (digits, period, algorithm).

    Returns:
        TOTP code as zero-padded string.
    """
    if config is None:
        config = TOTPConfig()

    if timestamp is None:
        timestamp = int(time.time())

    # Counter = timestamp // period
    counter = timestamp // config.period
    counter_bytes = counter.to_bytes(8, "big")

    # HMAC using configured algorithm
    alg = config.algorithm.lower().replace("-", "")
    if alg == "sha1":
        hash_func = hashlib.sha1
    elif alg == "sha256":
        hash_func = hashlib.sha256
    elif alg == "sha512":
        hash_func = hashlib.sha512
    else:
        raise TOTPError(f"Unsupported algorithm: {config.algorithm}")

    hmac_digest = hmac.new(secret, counter_bytes, hash_func).digest()

    # Dynamic truncation (RFC 4226)
    offset = hmac_digest[-1] & 0x0F
    truncated = (
        ((hmac_digest[offset] & 0x7F) << 24)
        | ((hmac_digest[offset + 1] & 0xFF) << 16)
        | ((hmac_digest[offset + 2] & 0xFF) << 8)
        | (hmac_digest[offset + 3] & 0xFF)
    )

    # Modulo 10^digits
    code = truncated % (10**config.digits)
    return f"{code:0{config.digits}d}"


def verify_totp(
    secret: bytes,
    code: str,
    *,
    timestamp: int | None = None,
    config: TOTPConfig | None = None,
    window: int = 1,
) -> bool:
    """Verify a TOTP code against the secret.

    Args:
        secret: The shared secret bytes.
        code: The TOTP code to verify.
        timestamp: Unix timestamp (default: current time).
        config: TOTP configuration.
        window: Number of periods to check before/after current (default: 1 = ±30s).
                Allows for clock skew.

    Returns:
        True if code is valid within the window.
    """
    if config is None:
        config = TOTPConfig()

    if timestamp is None:
        timestamp = int(time.time())

    # Check current and adjacent periods for clock skew tolerance
    for delta in range(-window, window + 1):
        check_time = timestamp + (delta * config.period)
        expected = compute_totp(secret, timestamp=check_time, config=config)
        if hmac.compare_digest(expected, code):
            return True

    return False


def build_provisioning_uri(
    secret: bytes,
    account_name: str,
    *,
    config: TOTPConfig | None = None,
) -> str:
    """Build otpauth:// URI for QR code provisioning.

    Args:
        secret: The shared secret bytes.
        account_name: User/account identifier (e.g., email or username).
        config: TOTP configuration.

    Returns:
        otpauth:// URI string.
    """
    if config is None:
        config = TOTPConfig()

    secret_b32 = secret_to_base32(secret)
    params = [
        f"secret={secret_b32}",
        f"issuer={config.issuer}",
        f"algorithm={config.algorithm}",
        f"digits={config.digits}",
        f"period={config.period}",
    ]
    # URL-encode account name and issuer
    from urllib.parse import quote

    label = f"{quote(config.issuer)}:{quote(account_name)}"
    return f"otpauth://totp/{label}?{'&'.join(params)}"


@dataclass
class TOTPState:
    """Runtime state for a TOTP-enabled principal."""

    secret: bytes
    config: TOTPConfig
    last_verified_counter: int = -1  # Prevent replay within same period

    @property
    def secret_b32(self) -> str:
        """Base32-encoded secret for display/QR codes."""
        return secret_to_base32(self.secret)

    def verify(self, code: str, *, timestamp: int | None = None, window: int = 1) -> bool:
        """Verify a TOTP code with replay protection."""
        if timestamp is None:
            timestamp = int(time.time())

        config = self.config
        counter = timestamp // config.period

        # Check current and adjacent periods
        for delta in range(-window, window + 1):
            check_counter = counter + delta
            check_time = check_counter * config.period
            expected = compute_totp(self.secret, timestamp=check_time, config=config)
            if hmac.compare_digest(expected, code):
                # Replay protection: reject if same or earlier counter already used
                if check_counter <= self.last_verified_counter:
                    return False
                self.last_verified_counter = check_counter
                return True

        return False

    def current_code(self, *, timestamp: int | None = None) -> str:
        """Get the current TOTP code."""
        if timestamp is None:
            timestamp = int(time.time())
        return compute_totp(self.secret, timestamp=timestamp, config=self.config)

    def time_remaining(self, *, timestamp: int | None = None) -> int:
        """Seconds until the current TOTP code expires."""
        if timestamp is None:
            timestamp = int(time.time())
        return self.config.period - (timestamp % self.config.period)


def create_totp_state(secret: bytes | str, *, config: TOTPConfig | None = None) -> TOTPState:
    """Create a TOTPState from a secret (bytes or Base32 string)."""
    if isinstance(secret, str):
        secret = base32_to_secret(secret)
    return TOTPState(secret=secret, config=config or TOTPConfig())

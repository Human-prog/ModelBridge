"""Authentication principal model, credential resolution, and 2FA support.

This module defines the ``Principal`` value object used to represent the
authenticated identity of an API request, and the logic used to derive that
principal exclusively from validated authentication credentials.

Design decisions:
* A principal carries only identity -- never credentials, secrets, or tokens.
* The principal is resolved per-request and attached to the request handler
  instance; no global mutable principal state is introduced.
* Loopback requests are authenticated as a single ``local`` principal (the
  existing loopback trust model is preserved unchanged).
* Remote requests require a valid bearer token; the principal identifier is a
  salted hash of the token, never the token itself.
* When 2FA is enabled, remote principals carry a ``totp_verified`` flag.
* Invalid or missing credentials resolve to ``None`` -- fail-closed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from modelbridge.auth.oidc import (
    IDTokenClaims,
    OIDCClient,
    OIDCConfig,
    OIDCError,
    OIDCProviderRegistry,
    PKCEState,
    TokenResponse,
)
from modelbridge.auth.totp import (
    TOTPConfig,
    TOTPError,
    TOTPState,
    build_provisioning_uri,
    compute_totp,
    create_totp_state,
    generate_secret,
    secret_to_base32,
    verify_totp,
)
from modelbridge.auth.webauthn import (
    AuthenticationState,
    RegistrationState,
    WebAuthnConfig,
    WebAuthnCredential,
    WebAuthnError,
    WebAuthnManager,
    WebAuthnUser,
    principal_from_webauthn_user,
)
from modelbridge.permissions import Scope

__all__ = [
    "AuthenticationState",
    "IDTokenClaims",
    "OIDCClient",
    "OIDCConfig",
    "OIDCError",
    "OIDCProviderRegistry",
    "PKCEState",
    "Principal",
    "RegistrationState",
    "TOTPConfig",
    "TOTPError",
    "TOTPState",
    "TokenResponse",
    "WebAuthnConfig",
    "WebAuthnCredential",
    "WebAuthnError",
    "WebAuthnManager",
    "WebAuthnUser",
    "build_provisioning_uri",
    "compute_totp",
    "create_totp_state",
    "generate_secret",
    "principal_from_webauthn_user",
    "secret_to_base32",
    "verify_totp",
]


@dataclass(frozen=True)
class Principal:
    """Authenticated identity of a single API request.

    ``id`` is a stable, non-secret identifier derived from validated
    credentials.  ``source`` describes how the principal was established
    (``loopback``, ``remote``, ``mtls``, ``oidc``, ``webauthn``).
    ``totp_verified`` indicates whether the second factor (TOTP) was
    successfully validated for this request.
    ``metadata`` carries additional context (OIDC claims, WebAuthn info, etc).
    No credential material is stored here.
    """

    id: str
    source: str  # "loopback" | "remote" | "mtls" | "oidc" | "webauthn"
    totp_verified: bool = False
    metadata: dict[str, Any] | None = None
    scopes: set[Scope] = field(default_factory=set)
    roles: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        if self.metadata is None:
            object.__setattr__(self, "metadata", {})

    def has_scope(self, scope: Scope) -> bool:
        """Return True if the principal holds the given scope."""
        return scope in self.scopes

    def has_all_scopes(self, scopes: set[Scope]) -> bool:
        """Return True if the principal holds every scope in the given set."""
        return scopes.issubset(self.scopes)

    def __repr__(self) -> str:
        return (
            f"Principal(id={self.id!r}, source={self.source!r}, "
            f"totp_verified={self.totp_verified!r}, scopes={sorted(s.value for s in self.scopes)!r}, "
            f"metadata={self.metadata!r})"
        )

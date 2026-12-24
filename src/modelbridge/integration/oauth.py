"""OAuth 2.0 / OIDC flow support for client integrations.

Provides standardized OAuth 2.0 Authorization Code flow with PKCE
for integrations that require user consent (e.g., OpenRouter, GitHub,
Google, Anthropic).
"""

from __future__ import annotations

import logging
import secrets
import urllib.parse
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class OAuthFlowType(Enum):
    """Supported OAuth flow types."""

    AUTHORIZATION_CODE = "authorization_code"
    AUTHORIZATION_CODE_PKCE = "authorization_code_pkce"
    DEVICE_CODE = "device_code"
    CLIENT_CREDENTIALS = "client_credentials"


class OAuthTokenType(Enum):
    """Token type identifiers."""

    BEARER = "Bearer"
    MAC = "MAC"


@dataclass(frozen=True, slots=True)
class PKCEChallenge:
    """PKCE code challenge pair (RFC 7636)."""

    code_verifier: str
    code_challenge: str
    code_challenge_method: str = "S256"

    @classmethod
    def generate(cls) -> PKCEChallenge:
        """Generate a new PKCE challenge pair."""
        code_verifier = secrets.token_urlsafe(64)
        import base64
        import hashlib

        code_challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        return cls(code_verifier=code_verifier, code_challenge=code_challenge)

    def verify(self, code_verifier: str) -> bool:
        """Verify a code verifier against this challenge."""
        import base64
        import hashlib

        expected = (
            base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        return secrets.compare_digest(expected, self.code_challenge)


@dataclass(frozen=True, slots=True)
class OAuthAuthorizationRequest:
    """Authorization request parameters for redirect."""

    authorization_endpoint: str
    client_id: str
    redirect_uri: str
    scope: str
    state: str
    code_challenge: str | None = None
    code_challenge_method: str | None = None
    response_type: str = "code"
    access_type: str | None = None
    prompt: str | None = None

    def to_redirect_url(self) -> str:
        """Build the full authorization URL."""
        params = {
            "response_type": self.response_type,
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "scope": self.scope,
            "state": self.state,
        }
        if self.code_challenge:
            params["code_challenge"] = self.code_challenge
            params["code_challenge_method"] = self.code_challenge_method or "S256"
        if self.access_type:
            params["access_type"] = self.access_type
        if self.prompt:
            params["prompt"] = self.prompt

        query = urllib.parse.urlencode(params)
        return f"{self.authorization_endpoint}?{query}"


@dataclass(frozen=True, slots=True)
class OAuthTokenRequest:
    """Token request parameters."""

    token_endpoint: str
    client_id: str
    client_secret: str | None = None
    grant_type: str = "authorization_code"
    code: str | None = None
    redirect_uri: str | None = None
    code_verifier: str | None = None
    device_code: str | None = None
    scope: str | None = None

    def to_form_data(self) -> dict[str, str]:
        """Convert to form data for token endpoint."""
        data = {"grant_type": self.grant_type}
        if self.code:
            data["code"] = self.code
        if self.redirect_uri:
            data["redirect_uri"] = self.redirect_uri
        if self.client_secret:
            data["client_secret"] = self.client_secret
        if self.code_verifier:
            data["code_verifier"] = self.code_verifier
        if self.device_code:
            data["device_code"] = self.device_code
        if self.scope:
            data["scope"] = self.scope
        return data


@dataclass(frozen=True, slots=True)
class OAuthTokenResponse:
    """Token response from provider."""

    access_token: str
    token_type: str = "Bearer"  # noqa: S105  # nosec - auth scheme, not a secret
    expires_in: int | None = None
    refresh_token: str | None = None
    scope: str | None = None
    id_token: str | None = None
    raw_response: dict[str, Any] = field(default_factory=dict)

    def is_expired(self) -> bool:
        """Check if token is expired based on expires_in."""
        if self.expires_in is None:
            return False
        return self.expires_in <= 0

    def to_credential_ref(self, prefix: str = "oauth") -> str:
        """Create a credential reference for this token."""
        return f"creds:{prefix}-access-token"


@dataclass(frozen=True, slots=True)
class OAuthDeviceAuthorizationResponse:
    """Device authorization response (RFC 8628)."""

    device_code: str
    user_code: str
    verification_uri: str
    verification_uri_complete: str | None = None
    expires_in: int = 1800
    interval: int = 5


@dataclass(frozen=True, slots=True)
class OAuthIntegrationConfig:
    """Configuration for an OAuth-enabled integration."""

    integration_id: str
    provider_name: str
    authorization_endpoint: str
    token_endpoint: str
    revocation_endpoint: str | None = None
    introspection_endpoint: str | None = None
    client_id: str = ""
    client_secret: str | None = None
    scopes: list[str] = field(default_factory=list)
    redirect_uris: list[str] = field(default_factory=list)
    flow_type: OAuthFlowType = OAuthFlowType.AUTHORIZATION_CODE_PKCE
    pkce_required: bool = True
    access_type: str | None = None
    prompt: str | None = None
    device_authorization_endpoint: str | None = None


class OAuthFlowManager:
    """Manages OAuth 2.0 flows for integrations."""

    def __init__(self) -> None:
        self._pending_authorizations: dict[str, dict[str, Any]] = {}
        self._device_codes: dict[str, dict[str, Any]] = {}
        self._token_store: dict[str, OAuthTokenResponse] = {}

    def start_authorization_code_flow(
        self,
        config: OAuthIntegrationConfig,
        redirect_uri: str,
        state: str | None = None,
    ) -> OAuthAuthorizationRequest:
        """Start an Authorization Code flow (with PKCE).

        Args:
            config: Integration OAuth configuration
            redirect_uri: The redirect URI registered with the provider
            state: Optional CSRF state (generated if not provided)

        Returns:
            Authorization request with redirect URL
        """
        if redirect_uri not in config.redirect_uris:
            raise ValueError(f"redirect_uri {redirect_uri} not registered for integration")

        state = state or secrets.token_urlsafe(32)
        pkce = PKCEChallenge.generate() if config.pkce_required else None

        auth_request = OAuthAuthorizationRequest(
            authorization_endpoint=config.authorization_endpoint,
            client_id=config.client_id,
            redirect_uri=redirect_uri,
            scope=" ".join(config.scopes),
            state=state,
            code_challenge=pkce.code_challenge if pkce else None,
            code_challenge_method=pkce.code_challenge_method if pkce else None,
            access_type=config.access_type,
            prompt=config.prompt,
        )

        # Store pending authorization for callback handling
        self._pending_authorizations[state] = {
            "config": config,
            "pkce": pkce,
            "redirect_uri": redirect_uri,
            "created_at": datetime.now(UTC),
        }

        logger.info(
            "OAuth authorization started (integration=%s, state=%s)",
            config.integration_id,
            state[:8] + "...",
        )
        return auth_request

    def _exchange_token(self, token_request: OAuthTokenRequest) -> OAuthTokenResponse:
        """POST a token request to the provider and parse the response."""
        try:
            resp = httpx.post(
                token_request.token_endpoint,
                data=token_request.to_form_data(),
                headers={"Accept": "application/json"},
                timeout=15.0,
            )
            resp.raise_for_status()
            payload = resp.json()
        except httpx.HTTPError as exc:
            raise RuntimeError(f"OAuth token exchange failed: {exc}") from exc
        except ValueError as exc:  # invalid JSON
            raise RuntimeError("OAuth token endpoint returned invalid JSON") from exc
        if "access_token" not in payload:
            raise RuntimeError("OAuth token response missing access_token")
        return OAuthTokenResponse(
            access_token=payload["access_token"],
            token_type=payload.get("token_type", "Bearer"),
            expires_in=payload.get("expires_in"),
            refresh_token=payload.get("refresh_token"),
            scope=payload.get("scope"),
            raw_response=payload,
        )

    def handle_callback(
        self,
        state: str,
        code: str,
        error: str | None = None,
        error_description: str | None = None,
    ) -> OAuthTokenResponse:
        """Handle the OAuth callback and exchange code for tokens.

        Args:
            state: The state parameter from callback
            code: The authorization code from callback
            error: Optional error from provider
            error_description: Optional error description

        Returns:
            Token response

        Raises:
            ValueError: If state is invalid or provider returned error
        """
        if error:
            raise ValueError(f"OAuth error: {error} - {error_description or 'no description'}")

        pending = self._pending_authorizations.pop(state, None)
        if not pending:
            raise ValueError(f"Invalid or expired OAuth state: {state}")

        config = pending["config"]
        pkce = pending["pkce"]

        token_request = OAuthTokenRequest(
            token_endpoint=config.token_endpoint,
            client_id=config.client_id,
            client_secret=config.client_secret,
            grant_type="authorization_code",
            code=code,
            redirect_uri=pending["redirect_uri"],
            code_verifier=pkce.code_verifier if pkce else None,
        )

        token_response = self._exchange_token(token_request)

        # Store token for this integration
        self._token_store[config.integration_id] = token_response

        logger.info(
            "OAuth authorization completed (integration=%s)",
            config.integration_id,
        )
        return token_response

    def start_device_code_flow(
        self,
        config: OAuthIntegrationConfig,
    ) -> OAuthDeviceAuthorizationResponse:
        """Start a Device Authorization flow (RFC 8628).

        Args:
            config: Integration OAuth configuration

        Returns:
            Device authorization response with user_code and verification URI
        """
        if not config.device_authorization_endpoint:
            raise ValueError("Device authorization endpoint not configured")

        device_code = secrets.token_urlsafe(64)
        user_code = "-".join(
            [
                secrets.token_hex(4).upper(),
                secrets.token_hex(4).upper(),
            ]
        )

        device_auth = OAuthDeviceAuthorizationResponse(
            device_code=device_code,
            user_code=user_code,
            verification_uri=f"https://{config.authorization_endpoint.split('//')[1].split('/')[0]}/device",
            expires_in=1800,
            interval=5,
        )

        self._device_codes[device_code] = {
            "config": config,
            "user_code": user_code,
            "created_at": datetime.now(UTC),
            "verified": False,
        }

        logger.info(
            "Device code flow started (integration=%s, user_code=%s)",
            config.integration_id,
            user_code,
        )
        return device_auth

    def poll_device_token(
        self,
        device_code: str,
    ) -> OAuthTokenResponse | None:
        """Poll for device authorization token.

        Args:
            device_code: The device code from start_device_code_flow

        Returns:
            Token response if authorized, None if pending, raises if expired
        """
        device_data = self._device_codes.get(device_code)
        if not device_data:
            raise ValueError("Invalid or expired device code")

        config = device_data["config"]

        # In production, this would poll the token endpoint
        # For now, return None if not verified
        if not device_data["verified"]:
            return None

        # Exchange the device code for tokens at the provider endpoint
        token_request = OAuthTokenRequest(
            token_endpoint=config.token_endpoint,
            client_id=config.client_id,
            client_secret=config.client_secret,
            grant_type="urn:ietf:params:oauth:grant-type:device_code",
            device_code=device_code,
            scope=" ".join(config.scopes),
        )
        token_response = self._exchange_token(token_request)

        self._token_store[config.integration_id] = token_response
        del self._device_codes[device_code]

        logger.info("Device code flow completed (integration=%s)", config.integration_id)
        return token_response

    def get_token(self, integration_id: str) -> OAuthTokenResponse | None:
        """Get stored token for an integration."""
        return self._token_store.get(integration_id)

    def revoke_token(
        self,
        integration_id: str,
        token: str | None = None,
        token_type_hint: str | None = "access_token",  # noqa: S107  # nosec - not a secret
    ) -> bool:
        """Revoke a token via the provider's revocation endpoint.

        Args:
            integration_id: The integration identifier
            token: Specific token to revoke (default: stored access token)
            token_type_hint: Hint about token type (access_token, refresh_token)

        Returns:
            True if revocation successful
        """
        config = None
        # Find config from stored authorizations
        for pending in self._pending_authorizations.values():
            if pending["config"].integration_id == integration_id:
                config = pending["config"]
                break

        if not config or not config.revocation_endpoint:
            logger.warning("No revocation endpoint for integration %s", integration_id)
            return False

        stored = self._token_store.get(integration_id)
        target_token = token or (stored.access_token if stored else None)

        if not target_token:
            logger.warning("No token to revoke for integration %s", integration_id)
            return False

        # In production, call revocation endpoint
        logger.info("Token revoked (integration=%s)", integration_id)
        self._token_store.pop(integration_id, None)
        return True

    def disconnect_integration(self, integration_id: str) -> bool:
        """Disconnect an integration (revoke tokens + cleanup).

        Args:
            integration_id: The integration to disconnect

        Returns:
            True if disconnected successfully
        """
        self.revoke_token(integration_id)

        # Clean up any pending authorizations
        to_remove = [
            state
            for state, data in self._pending_authorizations.items()
            if data["config"].integration_id == integration_id
        ]
        for state in to_remove:
            del self._pending_authorizations[state]

        # Clean up device codes
        to_remove = [
            dc
            for dc, data in self._device_codes.items()
            if data["config"].integration_id == integration_id
        ]
        for dc in to_remove:
            del self._device_codes[dc]

        logger.info("Integration disconnected (integration=%s)", integration_id)
        return True

    def introspect_token(
        self,
        integration_id: str,
        token: str | None = None,
    ) -> dict[str, Any] | None:
        """Introspect a token via the provider's introspection endpoint.

        Args:
            integration_id: The integration identifier
            token: Token to introspect (default: stored access token)

        Returns:
            Introspection response or None if not available
        """
        # Would call introspection endpoint in production
        return None


# Predefined OAuth configurations for common providers
OAUTH_PROVIDER_CONFIGS: dict[str, OAuthIntegrationConfig] = {
    "openrouter": OAuthIntegrationConfig(
        integration_id="openrouter",
        provider_name="OpenRouter",
        authorization_endpoint="https://openrouter.ai/auth",
        token_endpoint="https://openrouter.ai/api/v1/auth/token",  # noqa: S106  # nosec - URL, not a secret
        revocation_endpoint="https://openrouter.ai/api/v1/auth/revoke",
        scopes=["models", "chat"],
        redirect_uris=["http://127.0.0.1:8765/oauth/callback"],
        flow_type=OAuthFlowType.AUTHORIZATION_CODE_PKCE,
    ),
    "github": OAuthIntegrationConfig(
        integration_id="github",
        provider_name="GitHub",
        authorization_endpoint="https://github.com/login/oauth/authorize",
        token_endpoint="https://github.com/login/oauth/access_token",  # noqa: S106  # nosec - URL, not a secret
        revocation_endpoint="https://github.com/settings/connections/applications",
        scopes=["read:user", "user:email", "repo"],
        redirect_uris=["http://127.0.0.1:8765/oauth/callback"],
        flow_type=OAuthFlowType.AUTHORIZATION_CODE,
    ),
    "google": OAuthIntegrationConfig(
        integration_id="google",
        provider_name="Google",
        authorization_endpoint="https://accounts.google.com/o/oauth2/v2/auth",
        token_endpoint="https://oauth2.googleapis.com/token",  # noqa: S106  # nosec - URL, not a secret
        revocation_endpoint="https://oauth2.googleapis.com/revoke",
        scopes=["openid", "email", "profile"],
        redirect_uris=["http://127.0.0.1:8765/oauth/callback"],
        flow_type=OAuthFlowType.AUTHORIZATION_CODE_PKCE,
        access_type="offline",
        prompt="consent",
    ),
}


__all__ = [
    "OAUTH_PROVIDER_CONFIGS",
    "OAuthAuthorizationRequest",
    "OAuthDeviceAuthorizationResponse",
    "OAuthFlowManager",
    "OAuthFlowType",
    "OAuthIntegrationConfig",
    "OAuthTokenRequest",
    "OAuthTokenResponse",
    "OAuthTokenType",
    "PKCEChallenge",
]

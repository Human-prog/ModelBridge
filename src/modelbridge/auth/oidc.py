"""OIDC/OAuth2 authentication for ModelBridge.

Implements OpenID Connect discovery, PKCE authorization code flow,
and token validation per RFC 6749, RFC 7636, and OIDC Core 1.0.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from dataclasses import dataclass, field
from typing import Any, cast
from urllib.parse import urlencode

import httpx
from authlib.jose import JsonWebKey, JsonWebToken
from pydantic import BaseModel, Field


@dataclass
class OIDCConfig:
    """Configuration for an OIDC provider."""

    issuer: str
    client_id: str
    client_secret: str
    redirect_uri: str
    scopes: list[str] = field(default_factory=lambda: ["openid", "email", "profile"])
    # Discovered endpoints (populated by discover())
    authorization_endpoint: str = ""
    token_endpoint: str = ""
    jwks_uri: str = ""
    userinfo_endpoint: str = ""
    end_session_endpoint: str = ""
    # Cached JWKS
    _jwks: dict[str, Any] = field(default_factory=dict, init=False, repr=False)
    _jwks_fetched_at: float = field(default_factory=lambda: 0.0, init=False, repr=False)
    _jwks_ttl: int = 3600  # 1 hour

    async def discover(self, client: httpx.AsyncClient | None = None) -> None:
        """Discover OIDC endpoints from issuer's well-known configuration."""
        well_known_url = f"{self.issuer.rstrip('/')}/.well-known/openid-configuration"
        owns_client = client is None
        if owns_client:
            client = httpx.AsyncClient(timeout=10.0)
        assert client is not None  # noqa: S101 — internal invariant, client always set above
        try:
            resp = await client.get(well_known_url)
            resp.raise_for_status()
            config = resp.json()
            self.authorization_endpoint = config.get("authorization_endpoint", "")
            self.token_endpoint = config.get("token_endpoint", "")
            self.jwks_uri = config.get("jwks_uri", "")
            self.userinfo_endpoint = config.get("userinfo_endpoint", "")
            self.end_session_endpoint = config.get("end_session_endpoint", "")
            await self._fetch_jwks(client)
        finally:
            if owns_client:
                await client.aclose()

    async def _fetch_jwks(self, client: httpx.AsyncClient | None = None) -> None:
        """Fetch and cache JWKS from provider."""
        if not self.jwks_uri:
            return
        owns_client = client is None
        if owns_client:
            client = httpx.AsyncClient(timeout=10.0)
        assert client is not None  # noqa: S101 — internal invariant, client always set above
        try:
            resp = await client.get(self.jwks_uri)
            resp.raise_for_status()
            self._jwks = resp.json()
            self._jwks_fetched_at = time.time()
        finally:
            if owns_client:
                await client.aclose()

    def get_jwks(self) -> dict[str, Any]:
        """Get cached JWKS, fetching if stale."""
        if time.time() - self._jwks_fetched_at > self._jwks_ttl:
            # Note: caller should handle async fetch; this is sync fallback
            import httpx

            resp = httpx.get(self.jwks_uri, timeout=10.0)
            resp.raise_for_status()
            self._jwks = resp.json()
            self._jwks_fetched_at = time.time()
        return self._jwks


class PKCEState(BaseModel):
    """PKCE state for authorization code flow."""

    code_verifier: str
    code_challenge: str
    code_challenge_method: str = "S256"
    state: str
    nonce: str
    redirect_uri: str
    scopes: list[str]
    created_at: float = Field(default_factory=time.time)

    @classmethod
    def create(
        cls,
        redirect_uri: str,
        scopes: list[str],
        code_verifier: str | None = None,
    ) -> PKCEState:
        """Create a new PKCE state with secure random values."""
        if code_verifier is None:
            # 43-128 chars, URL-safe
            code_verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")
        # S256 challenge
        challenge_bytes = hashlib.sha256(code_verifier.encode()).digest()
        code_challenge = base64.urlsafe_b64encode(challenge_bytes).decode().rstrip("=")
        state = base64.urlsafe_b64encode(secrets.token_bytes(16)).decode().rstrip("=")
        nonce = base64.urlsafe_b64encode(secrets.token_bytes(16)).decode().rstrip("=")
        return cls(
            code_verifier=code_verifier,
            code_challenge=code_challenge,
            state=state,
            nonce=nonce,
            redirect_uri=redirect_uri,
            scopes=scopes,
        )

    def build_authorization_url(self, config: OIDCConfig) -> str:
        """Build the authorization URL for the provider."""
        params = {
            "response_type": "code",
            "client_id": config.client_id,
            "redirect_uri": self.redirect_uri,
            "scope": " ".join(self.scopes),
            "state": self.state,
            "nonce": self.nonce,
            "code_challenge": self.code_challenge,
            "code_challenge_method": self.code_challenge_method,
        }
        return f"{config.authorization_endpoint}?{urlencode(params)}"


class TokenResponse(BaseModel):
    """OIDC token endpoint response."""

    access_token: str
    token_type: str = "Bearer"  # noqa: S105 — OAuth token type constant, not a password
    expires_in: int | None = None
    refresh_token: str | None = None
    id_token: str | None = None
    scope: str | None = None


class IDTokenClaims(BaseModel):
    """Validated ID Token claims per OIDC Core."""

    iss: str
    sub: str
    aud: str | list[str]
    exp: int
    iat: int
    auth_time: int | None = None
    nonce: str | None = None
    at_hash: str | None = None
    c_hash: str | None = None
    email: str | None = None
    email_verified: bool | None = None
    name: str | None = None
    preferred_username: str | None = None
    picture: str | None = None
    # Allow additional claims
    model_config = {"extra": "allow"}


class OIDCError(Exception):
    """OIDC authentication error."""

    def __init__(self, message: str, error_code: str | None = None, status_code: int = 400):
        super().__init__(message)
        self.error_code = error_code
        self.status_code = status_code


class OIDCClient:
    """OIDC client for authorization code flow with PKCE."""

    def __init__(self, config: OIDCConfig):
        self.config = config
        self._pending_states: dict[str, PKCEState] = {}

    def start_authorization(
        self,
        redirect_uri: str,
        scopes: list[str] | None = None,
    ) -> tuple[str, PKCEState]:
        """Start authorization flow, return (auth_url, state)."""
        scopes = scopes or self.config.scopes
        pkce_state = PKCEState.create(redirect_uri, scopes)
        self._pending_states[pkce_state.state] = pkce_state
        auth_url = pkce_state.build_authorization_url(self.config)
        return auth_url, pkce_state

    async def exchange_code(
        self,
        code: str,
        state: str,
        client: httpx.AsyncClient | None = None,
    ) -> tuple[TokenResponse, IDTokenClaims]:
        """Exchange authorization code for tokens and validate ID token."""
        pkce_state = self._pending_states.pop(state, None)
        if not pkce_state:
            raise OIDCError("Invalid or expired state parameter", "invalid_state", 400)

        owns_client = client is None
        if owns_client:
            client = httpx.AsyncClient(timeout=10.0)
        assert client is not None  # noqa: S101 — internal invariant, client always set above
        try:
            token_resp = await client.post(
                self.config.token_endpoint,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": pkce_state.redirect_uri,
                    "client_id": self.config.client_id,
                    "client_secret": self.config.client_secret,
                    "code_verifier": pkce_state.code_verifier,
                },
                headers={"Accept": "application/json"},
            )
            token_resp.raise_for_status()
            token_data = token_resp.json()
            token_response = TokenResponse(**token_data)

            # Validate ID token
            if not token_response.id_token:
                raise OIDCError("No ID token in response", "missing_id_token", 400)

            claims = await self.validate_id_token(
                token_response.id_token,
                pkce_state.nonce,
                pkce_state.code_verifier,
                token_response.access_token,
                client,
            )
            return token_response, claims
        finally:
            if owns_client:
                await client.aclose()

    async def validate_id_token(
        self,
        id_token: str,
        expected_nonce: str | None = None,
        code_verifier: str | None = None,
        access_token: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> IDTokenClaims:
        """Validate ID token signature, claims, and hashes."""
        # Get JWKS
        jwks = self.config.get_jwks()
        if not jwks.get("keys") and client:
            await self.config._fetch_jwks(client)
            jwks = self.config.get_jwks()

        # Decode and verify
        jwt = JsonWebToken(["RS256", "RS384", "RS512", "ES256", "ES384", "ES512"])  # type: ignore[no-untyped-call]
        try:
            key_set = JsonWebKey.import_key_set(jwks)  # type: ignore[no-untyped-call]
            claims = jwt.decode(id_token, key_set)  # type: ignore[no-untyped-call]
            claims.validate()
        except Exception as e:
            raise OIDCError(f"ID token validation failed: {e}", "invalid_id_token", 401) from e

        # Verify claims
        id_claims = IDTokenClaims(**claims)

        # Verify issuer
        if id_claims.iss != self.config.issuer:
            raise OIDCError(
                f"Invalid issuer: expected {self.config.issuer}, got {id_claims.iss}",
                "invalid_issuer",
                401,
            )

        # Verify audience
        aud = id_claims.aud
        if isinstance(aud, list):
            if self.config.client_id not in aud:
                raise OIDCError("Client ID not in audience", "invalid_audience", 401)
        elif aud != self.config.client_id:
            raise OIDCError("Invalid audience", "invalid_audience", 401)

        # Verify nonce
        if expected_nonce and id_claims.nonce != expected_nonce:
            raise OIDCError("Invalid nonce", "invalid_nonce", 401)

        # Verify at_hash (access token hash)
        if (
            access_token
            and id_claims.at_hash
            and not self._verify_hash(access_token, id_claims.at_hash, "at_hash")
        ):
            raise OIDCError("Invalid at_hash", "invalid_at_hash", 401)

        # Verify c_hash (code hash) - only for hybrid flows
        if (
            code_verifier
            and id_claims.c_hash
            and not self._verify_hash(code_verifier, id_claims.c_hash, "c_hash")
        ):
            raise OIDCError("Invalid c_hash", "invalid_c_hash", 401)

        # Verify expiration (with 30s clock skew tolerance)
        now = int(time.time())
        if id_claims.exp < now - 30:
            raise OIDCError("ID token expired", "token_expired", 401)

        return id_claims

    def _verify_hash(self, value: str, expected_hash: str, hash_type: str) -> bool:
        """Verify at_hash or c_hash per OIDC spec."""
        # Hash the value with SHA-256
        digest = hashlib.sha256(value.encode()).digest()
        # Take left-most half (128 bits)
        half = digest[:16]
        # Base64url encode without padding
        computed = base64.urlsafe_b64encode(half).decode().rstrip("=")
        return secrets.compare_digest(computed, expected_hash)

    async def get_userinfo(
        self,
        access_token: str,
        client: httpx.AsyncClient | None = None,
    ) -> dict[str, Any]:
        """Fetch user info from UserInfo endpoint."""
        if not self.config.userinfo_endpoint:
            raise OIDCError("UserInfo endpoint not available", "no_userinfo_endpoint", 400)

        owns_client = client is None
        if owns_client:
            client = httpx.AsyncClient(timeout=10.0)
        assert client is not None  # noqa: S101 — internal invariant, client always set above
        try:
            resp = await client.get(
                self.config.userinfo_endpoint,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            resp.raise_for_status()
            return cast(dict[str, Any], resp.json())
        finally:
            if owns_client:
                await client.aclose()

    def build_logout_url(
        self,
        id_token_hint: str | None = None,
        post_logout_redirect_uri: str | None = None,
        state: str | None = None,
    ) -> str | None:
        """Build end-session (logout) URL."""
        if not self.config.end_session_endpoint:
            return None
        params = {}
        if id_token_hint:
            params["id_token_hint"] = id_token_hint
        if post_logout_redirect_uri:
            params["post_logout_redirect_uri"] = post_logout_redirect_uri
        if state:
            params["state"] = state
        if params:
            return f"{self.config.end_session_endpoint}?{urlencode(params)}"
        return self.config.end_session_endpoint


class OIDCProviderRegistry:
    """Registry of configured OIDC providers."""

    def __init__(self) -> None:
        self._providers: dict[str, OIDCClient] = {}

    def register(self, name: str, config: OIDCConfig) -> OIDCClient:
        """Register an OIDC provider."""
        client = OIDCClient(config)
        self._providers[name] = client
        return client

    def get(self, name: str) -> OIDCClient | None:
        """Get a registered provider."""
        return self._providers.get(name)

    def list(self) -> list[str]:
        """List registered provider names."""
        return list(self._providers.keys())

    def remove(self, name: str) -> bool:
        """Remove a provider."""
        if name in self._providers:
            del self._providers[name]
            return True
        return False

"""ModelBridge local API server.

Phase 16: OpenAI-compatible facade served by the local API for OpenCode to
consume as a gateway client.  Loopback-only by default; non-loopback binding
requires explicit opt-in configuration plus authentication.

Endpoints:
  GET  /v1/models              - List available models routed through the engine
  GET  /models                   - Alias for GET /v1/models (OpenAI clients)
  POST /v1/chat/completions    - Chat completions routed via the routing engine

All request paths are audited (metadata only) and obey routing policy.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import logging
import os
import ssl
import threading
import time
from collections.abc import Coroutine
from concurrent.futures import ThreadPoolExecutor, wait
from concurrent.futures import TimeoutError as FuturesTimeoutError
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, ValidationError

from modelbridge.api.middleware.tenant import TenantMiddleware, enforce_tenant_quota
from modelbridge.api.middleware.tenant_context import TenantContext
from modelbridge.auth import Principal
from modelbridge.auth.account import AccountAlreadyExistsError, can_use_feature, plan_tier
from modelbridge.auth.oidc import OIDCClient, OIDCConfig, OIDCError
from modelbridge.auth.service import AuthService
from modelbridge.auth.webauthn import (
    WebAuthnConfig,
    WebAuthnError,
    WebAuthnManager,
    principal_from_webauthn_user,
)
from modelbridge.business import agent_business_permissions, current_business_id, current_project_id
from modelbridge.capability import BuiltinCapability, CapabilityCatalog
from modelbridge.config.paths import resolve_paths
from modelbridge.contracts.connector_v1 import AuthScheme
from modelbridge.contracts.operation_v1 import (
    OperationOutcome,
    OperationPhase,
    OperationResult,
    OperationType,
)
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.core.errors import ModelRegistryError
from modelbridge.core.models import ModelRegistry
from modelbridge.core.registry import create_platform_registry, create_provider_registry
from modelbridge.core.transactions import ConfigurationTransactionEngine
from modelbridge.execution import CapabilityExecutionService
from modelbridge.integration.connectors import (
    ConnectorAdapter,
    ConnectorRegistry,
    DuplicateConnectorError,
)
from modelbridge.integration.execution_adapter import IntegrationExecutionAdapter
from modelbridge.integration.graphql_connector import GraphQLConnector
from modelbridge.integration.health import HealthService
from modelbridge.integration.mcp_client import MCPClientConnector
from modelbridge.integration.native_connector import NativeConnector
from modelbridge.integration.openapi_connector import OpenAPIConnector
from modelbridge.integration.plugin_connector import PluginConnector
from modelbridge.integration.rest_connector import RESTConnector
from modelbridge.integrations import build_registry
from modelbridge.integrations.github import GitHubConnector
from modelbridge.integrations.registry import IntegrationDescriptor, IntegrationRegistry
from modelbridge.logging.audit import AuditExtension, AuditLogger
from modelbridge.logging.diagnostics import DiagnosticsExporter
from modelbridge.observability.debug_tracer import trace_action
from modelbridge.permissions import (
    AuthorizationEngine,
    AuthorizationRequest,
    Permission,
    Scope,
)
from modelbridge.persistence.repositories import Repositories
from modelbridge.persistence.services import (
    InvalidTransitionError,
    NotFoundError,
    Services,
)
from modelbridge.persistence.storage import StorageEngine
from modelbridge.persistence.tenant import Tenant
from modelbridge.providers.base import GeneratingProviderAdapter
from modelbridge.security.audit import AuditLog
from modelbridge.security.credentials import CredentialManager, CredentialNotManagedError
from modelbridge.security.tls import (
    MTLSConfig,
    TLSCertificateStore,
    create_certificate_authority,
    create_server_credentials,
)
from modelbridge.security.token_rotation import (
    RequestSigner,
    TokenManager,
    create_request_signer,
    create_token_manager,
)

LOGGER = logging.getLogger(__name__)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
"""Default loopback host and port for the local API server."""

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_MAX_REQUEST_BYTES = 256 * 1024

# Origins allowed to call the API from non-loopback (e.g. Cloudflare Pages frontend).
# Never "*" — only explicitly listed origins are reflected back.
_ALLOWED_ORIGINS = frozenset(
    o.strip() for o in os.environ.get("MODELBRIDGE_ALLOWED_ORIGINS", "").split(",") if o.strip()
)
"""Bounded request body: a local control API never needs multi-megabyte JSON. 256 KiB cap limits exposure."""

# Estimated per-1K-token USD planning rates for common providers.
# Actual provider pricing may differ; these are planning estimates only.
_TOKEN_PRICING: dict[str, float] = {
    "gpt-4o": 0.005,
    "gpt-4o-mini": 0.00015,
    "gpt-3.5-turbo": 0.0005,
    "claude-3-opus": 0.015,
    "claude-3-sonnet": 0.003,
    "claude-3-haiku": 0.00025,
    "default": 0.002,
}


class MetricTracker:
    """Thread-safe in-memory metrics tracker for the local API.

    Records request counts, errors, token usage and last-activity timestamps.
    Content-free: never stores prompt or completion text.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.start_time = datetime.now(UTC)
        self.requests: dict[str, int] = {}
        self.errors: dict[str, int] = {}
        self.models_used: dict[str, dict[str, Any]] = {}
        self.provider_outcomes: dict[str, dict[str, int]] = {}
        self.provider_latency_ms: dict[str, list[float]] = {}

    def record_request(self, endpoint: str, success: bool = True) -> None:
        with self._lock:
            self.requests[endpoint] = self.requests.get(endpoint, 0) + 1
            if not success:
                self.errors[endpoint] = self.errors.get(endpoint, 0) + 1

    def record_tokens(self, model: str, prompt_tokens: int, completion_tokens: int) -> None:
        with self._lock:
            entry = self.models_used.setdefault(
                model,
                {
                    "requests": 0,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "total_tokens": 0,
                },
            )
            entry["requests"] += 1
            entry["prompt_tokens"] += prompt_tokens
            entry["completion_tokens"] += completion_tokens
            entry["total_tokens"] += prompt_tokens + completion_tokens

    def record_provider_result(
        self,
        *,
        provider_id: str,
        outcome: str,
        latency_ms: float | None = None,
    ) -> None:
        """Record one provider outcome and bounded latency samples."""
        with self._lock:
            outcomes = self.provider_outcomes.setdefault(provider_id, {"success": 0, "error": 0})
            if outcome == "success":
                outcomes["success"] += 1
            else:
                outcomes["error"] += 1
            if latency_ms is not None:
                samples = self.provider_latency_ms.setdefault(provider_id, [])
                samples.append(max(0.0, latency_ms))
                if len(samples) > 100:
                    del samples[:-100]

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            total_requests = sum(self.requests.values())
            total_errors = sum(self.errors.values())
            total_prompt = sum(e["prompt_tokens"] for e in self.models_used.values())
            total_completion = sum(e["completion_tokens"] for e in self.models_used.values())
            return {
                "uptime_seconds": (datetime.now(UTC) - self.start_time).total_seconds(),
                "total_requests": total_requests,
                "total_errors": total_errors,
                "error_rate": (total_errors / total_requests) if total_requests else 0.0,
                "requests_by_endpoint": dict(self.requests),
                "scope": "process-local",
                "provider_outcomes": dict(self.provider_outcomes),
                "provider_latency_ms": {
                    provider: {
                        "samples": len(samples),
                        "average_ms": round(sum(samples) / len(samples), 3) if samples else None,
                        "maximum_ms": round(max(samples), 3) if samples else None,
                    }
                    for provider, samples in self.provider_latency_ms.items()
                },
                "tokens": {
                    "prompt_tokens": total_prompt,
                    "completion_tokens": total_completion,
                    "total_tokens": total_prompt + total_completion,
                },
                "models_used": dict(self.models_used),
            }


class TokenBucketRateLimiter:
    """Thread-safe token bucket rate limiter per principal.

    Allows up to `max_requests` requests per `window_seconds` per principal.
    Loopback (local) principal gets a higher default limit.
    """

    def __init__(
        self,
        max_requests: int = 60,
        window_seconds: float = 60.0,
        local_max_requests: int = 300,
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.local_max_requests = local_max_requests
        self._buckets: dict[str, tuple[float, int]] = {}  # principal -> (window_start, tokens_used)
        self._lock = threading.Lock()

    def _get_limit(self, principal: Principal) -> int:
        if principal.source == "loopback":
            return self.local_max_requests
        return self.max_requests

    def check_and_consume(self, principal: Principal) -> tuple[bool, int, float]:
        """Check if request is allowed and consume a token.

        Returns:
            (allowed, remaining_tokens, retry_after_seconds)
        """
        now = time.monotonic()
        key = principal.id
        limit = self._get_limit(principal)

        with self._lock:
            window_start, used = self._buckets.get(key, (now, 0))

            # Reset window if expired
            if now - window_start >= self.window_seconds:
                window_start = now
                used = 0

            if used >= limit:
                retry_after = self.window_seconds - (now - window_start)
                return False, 0, max(0.0, retry_after)

            used += 1
            self._buckets[key] = (window_start, used)
            return True, limit - used, 0.0

    def get_remaining(self, principal: Principal) -> int:
        """Get remaining tokens for a principal without consuming."""
        now = time.monotonic()
        key = principal.id
        limit = self._get_limit(principal)

        with self._lock:
            window_start, used = self._buckets.get(key, (now, 0))
            if now - window_start >= self.window_seconds:
                return limit
            return max(0, limit - used)


class ModelListResponse(BaseModel):
    """OpenAI-compatible /v1/models response."""

    object: str = "list"
    data: list[dict[str, Any]]


class ChatMessage(BaseModel):
    """OpenAI-compatible chat message."""

    role: str
    content: str | None = None


class ChatCompletionRequest(BaseModel):
    """OpenAI-compatible chat completion request."""

    model: str
    messages: list[ChatMessage]
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    top_p: float | None = Field(default=None, ge=0.0, le=1.0)
    stream: bool = False
    max_tokens: int | None = Field(default=None, ge=1, le=4096)


class ChatCompletionChoice(BaseModel):
    """OpenAI-compatible chat completion choice."""

    index: int
    message: ChatMessage
    finish_reason: str | None = None


class ChatCompletionResponse(BaseModel):
    """OpenAI-compatible chat completion response."""

    id: str
    object: str = "chat.completion"
    created: int
    model: str
    choices: list[ChatCompletionChoice]
    usage: dict[str, int] | None = None


class SwitchRequest(BaseModel):
    """Request payload for a transaction-backed configuration switch."""

    provider: str
    model: str
    platform: str


class LocalAPIServer:
    """Local API server with OpenAI-compatible facade.

    Serves OpenAI-compatible endpoints (models list, chat completions) that
    route requests through the ModelBridge routing engine.  Loopback-only by
    default.

    Attributes:
        host: The host to bind to (loopback-only by default).
        port: The port to bind to.
        providers: The provider registry for model discovery.
        audit_logger: The audit logger for content-free request auditing.
    """

    #: Wall-clock budget for probing all providers during a single model call.
    _DISCOVERY_BUDGET_SECONDS = 3.0

    def __init__(
        self,
        *,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        providers: Any | None = None,
        platforms: Any | None = None,
        audit_logger: AuditLogger | None = None,
        audit_path: Path | None = None,
        allow_remote: bool = False,
        auth_token: str | None = None,
        production_mode: bool = True,
        audit_retention_days: int = 90,
        # Token rotation settings
        token_rotation_interval_seconds: int = 86400,  # 24 hours
        token_grace_period_seconds: int = 3600,  # 1 hour
        # Request signing settings
        require_request_signing: bool = False,
        signing_secret: str | bytes | None = None,
        # mTLS settings (Week 3: #3)
        mtls_config: MTLSConfig | None = None,
        # TOTP 2FA settings
        totp_enabled: bool = False,
        totp_secrets: dict[str, str] | None = None,  # principal_id -> base32 secret
        # OIDC settings
        oidc_enabled: bool = False,
        oidc_config: OIDCConfig | None = None,
        # WebAuthn settings
        webauthn_enabled: bool = False,
        webauthn_config: WebAuthnConfig | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.allow_remote = allow_remote
        configured_token = (
            auth_token if auth_token is not None else os.environ.get("MODELBRIDGE_API_TOKEN")
        )
        self.auth_token = configured_token.strip() if configured_token else None
        self.production_mode = production_mode
        self.audit_retention_days = audit_retention_days
        self.providers: Any = providers or create_provider_registry()
        self.platforms: Any = platforms or create_platform_registry()
        paths = resolve_paths()
        self.audit_path = audit_path or paths.audit_log_path
        self.audit_extension = AuditExtension(log_path=str(self.audit_path))
        self._metrics = MetricTracker()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._is_running = False
        # mTLS configuration
        self._mtls_config = mtls_config or MTLSConfig()
        # TOTP 2FA configuration
        self._totp_enabled = totp_enabled
        self._totp_secrets: dict[str, str] = totp_secrets or {}
        # Persistent TOTP state per principal (replay protection across requests).
        self._totp_states: dict[str, Any] = {}
        self._totp_lock = threading.Lock()
        # In-memory registries for v1.0.0 features
        self._agents: dict[str, Any] = {}
        self._workflows: dict[str, Any] = {}
        self._integrations: dict[str, Any] = {}
        self._context_packages: list[dict[str, Any]] = []
        self._context_transfers: list[dict[str, Any]] = []
        self._context_archives: list[dict[str, Any]] = []
        self._transformations: list[dict[str, Any]] = []
        self._notifications: list[dict[str, Any]] = []
        self._workspaces: list[dict[str, Any]] = [{"id": "default", "name": "Default Workspace"}]
        self._permissions: list[dict[str, Any]] = []
        # Durable JSON storage layer (Milestone 2) — lazily initialized.
        self._storage_engine: StorageEngine | None = None
        self._repos: Repositories | None = None
        self._services: Services | None = None
        self._dashboard_router: Any | None = None
        self._capability_gateway: CapabilityExecutionService | None = None
        # Milestone 4 integration components
        self._audit_log: AuditLog = AuditLog(
            path=self.audit_path, retention_days=audit_retention_days
        )
        self._credential_manager: CredentialManager = CredentialManager(
            audit_log=self._audit_log,
            production_mode=production_mode,
        )
        # Token rotation manager (Week 2: #2)
        self._token_manager: TokenManager = create_token_manager(
            audit_log=self._audit_log,
            rotation_interval_seconds=token_rotation_interval_seconds,
            grace_period_seconds=token_grace_period_seconds,
        )
        # Request signer (Week 2: #4)
        self._require_request_signing = require_request_signing
        self._request_signer: RequestSigner | None = None
        if require_request_signing:
            if isinstance(signing_secret, bytes):
                signing_key = signing_secret
            elif isinstance(signing_secret, str):
                signing_key = signing_secret.encode("utf-8")
            else:
                signing_key = self._token_manager.get_current_token()
            self._request_signer = create_request_signer(signing_key)
        self._rate_limiter: TokenBucketRateLimiter = TokenBucketRateLimiter(
            max_requests=60,
            window_seconds=60.0,
            local_max_requests=300,
        )
        # Public authentication endpoints do not have a principal yet, so
        # rate-limit them by client address before parsing credentials.
        self._public_auth_rate_limiter: TokenBucketRateLimiter = TokenBucketRateLimiter(
            max_requests=20,
            window_seconds=300.0,
            local_max_requests=20,
        )
        # Authentication service (Phase 1: password-based accounts)
        self._auth_service: AuthService = AuthService()
        # Authorization engine (Phase 15: RBAC enforcement for API endpoints)
        self._authorization_engine: AuthorizationEngine = AuthorizationEngine()
        self._authorization_engine.register_policy("api.read", Permission.ALLOW, {Scope.READ})
        self._authorization_engine.register_policy("api.write", Permission.ALLOW, {Scope.WRITE})
        self._authorization_engine.register_policy("api.admin", Permission.DENY, {Scope.ADMIN})
        self._authorization_engine.register_policy(
            "api.credential", Permission.DENY, {Scope.CREDENTIAL}
        )
        self._authorization_engine.register_policy("api.execute", Permission.ALLOW, {Scope.EXECUTE})
        # Tenant middleware (Phase 1: multi-tenant)
        self._tenant_middleware: TenantMiddleware | None = None
        self._default_tenant_id: str | None = None
        # Async executor for OIDC operations
        self._async_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="oidc-async")
        # OIDC client (OpenID Connect) - global fallback
        self._oidc_enabled = oidc_enabled
        self._oidc_client: OIDCClient | None = None
        if oidc_enabled and oidc_config is not None:
            self._oidc_client = OIDCClient(oidc_config)
        # Per-tenant OIDC clients (multi-tenant)
        self._oidc_clients: dict[str, OIDCClient] = {}
        self._state_tenant_map: dict[
            str, tuple[str, float]
        ] = {}  # state -> (tenant_id, expires_at)
        self._state_ttl: float = 600.0  # 10 minutes to complete an OIDC login
        # Session store: session_id -> {tenant_id, principal_id, created_at, expires_at, id_token}
        self._sessions: dict[str, dict[str, Any]] = {}
        self._sessions_lock = threading.Lock()
        self._max_sessions: int = 10000
        self._session_ttl: int = 86400  # 24 hours
        # WebAuthn manager (FIDO2/Passkeys)
        self._webauthn_enabled = webauthn_enabled
        self._webauthn_manager: WebAuthnManager | None = None
        if webauthn_enabled and webauthn_config is not None:
            self._webauthn_manager = WebAuthnManager(webauthn_config)
        self._connector_registry: ConnectorRegistry = ConnectorRegistry()
        self._register_default_connectors()
        self._integration_registry: IntegrationRegistry = build_registry()
        self._health_service: HealthService = HealthService(
            registry=self._connector_registry,
        )
        self._integration_adapter: IntegrationExecutionAdapter = IntegrationExecutionAdapter(
            connector_registry=self._connector_registry,
            credential_manager=self._credential_manager,
        )
        self._connector_registry.register(
            GitHubConnector(
                credential_manager=self._credential_manager,
                credential_ref="vault:github",
            )
        )

    @property
    def is_running(self) -> bool:
        """Return whether the server is currently running."""
        return self._is_running

    @property
    def services(self) -> Services:
        """Lazy storage-backed service layer for durable JSON state.

        Initialized on first access; storage lives under the configured
        data directory's ``storage`` subdirectory.  Falls back to an
        in-memory temp directory if the storage directory cannot be created.
        """
        if self._services is None:
            try:
                paths = resolve_paths()
                storage_dir = paths.storage_dir
                storage_dir.mkdir(parents=True, exist_ok=True)
            except OSError:
                import tempfile

                storage_dir = Path(tempfile.mkdtemp(prefix="modelbridge-storage-"))
            if self._storage_engine is None:
                self._storage_engine = StorageEngine(storage_dir, schema_version=1)
            if self._repos is None:
                self._repos = Repositories(self._storage_engine)
            self._services = Services(self._repos)
            # Initialize tenant middleware
            if self._tenant_middleware is None:
                self._tenant_middleware = TenantMiddleware(
                    self._services,
                    default_tenant_id=self._default_tenant_id,
                    enable_subdomain=False,  # Subdomain routing not yet implemented
                )
        return self._services

    @property
    def tenant_middleware(self) -> TenantMiddleware | None:
        """Get the tenant middleware (initializes persistence if needed)."""
        _ = self.services  # Force initialization
        # Ensure default tenant exists for local development
        if not self._default_tenant_id:
            self.ensure_default_tenant()
            # Update middleware with the new default tenant ID
            if self._tenant_middleware:
                self._tenant_middleware._default_tenant_id = self._default_tenant_id
        return self._tenant_middleware

    @property
    def dashboard_router(self) -> Any:
        """Lazily constructed router for the versioned ``/api/v1`` API."""
        if self._dashboard_router is None:
            from modelbridge.dashboard_api import build_dashboard_router

            self._dashboard_router = build_dashboard_router(self)
        return self._dashboard_router

    def ensure_default_tenant(self) -> Tenant | None:
        """Create or reuse the default tenant for local development."""
        services = self.services  # Force initialization
        if self._default_tenant_id:
            # Already have a default tenant ID - try to get it
            tenant = services.tenants._repos.tenants.get_tenant(self._default_tenant_id)
            if tenant:
                return Tenant.from_dict(tenant)
            # The cached ID is stale (for example after a data restore); fall
            # through and re-resolve it by slug.
            self._default_tenant_id = None

        # Reuse an existing default tenant instead of trying to create a
        # duplicate slug. The previous behaviour swallowed the duplicate error
        # and returned None, which made every tenant-scoped API return 400
        # "No tenant context is available for this request" on a restart with
        # an existing local tenant.
        try:
            default = services.tenants.get_tenant_by_slug("local")
        except NotFoundError:
            default = None
        except Exception:
            LOGGER.exception("Failed to look up the default tenant")
            default = None

        if default is None:
            try:
                default = services.tenants.create_tenant(
                    slug="local",
                    name="Local Development",
                    plan="free",
                )
            except Exception:
                LOGGER.exception("Failed to create the default tenant")
                return None

        self._default_tenant_id = default["id"]
        return Tenant.from_dict(default)

    @property
    def capability_gateway(self) -> CapabilityExecutionService:
        """Capability execution gateway reusing existing services and catalog.

        Wires Milestone 3.2 end-to-end capability execution: an
        :class:`AuthorizationEngine` is registered with a ``capability.execute``
        ALLOW policy over ``Scope.EXECUTE``, the ``echo.v1`` reference
        capability is registered into the :class:`CapabilityCatalog` with
        ``Scope.EXECUTE``, and the echo handler is wired so authenticated,
        principal-scoped execution reaches a registered handler.

        The permission engine still enforces every request: DENY and ASK
        never invoke the handler, invalid input and unknown capabilities are
        refused before invocation, and rejected attempts are recorded by
        AuditService and returned as structured ``OperationResult`` refusals
        -- fail-closed.
        """
        if self._capability_gateway is None:
            engine = AuthorizationEngine()
            engine.register_policy("capability.execute", Permission.ALLOW, {Scope.EXECUTE})
            catalog = CapabilityCatalog()
            catalog.register_builtin(
                BuiltinCapability.create(
                    name="echo.v1",
                    interface="echo.v1",
                    description="Local deterministic echo reference capability",
                    scopes={Scope.EXECUTE},
                    input_schema={
                        "type": "object",
                        "properties": {"message": {"type": "string"}},
                        "required": ["message"],
                    },
                    output_schema={
                        "type": "object",
                        "properties": {
                            "echo": {"type": "string"},
                            "length": {"type": "integer"},
                        },
                    },
                )
            )

            def _echo_handler(input_data: dict[str, Any]) -> dict[str, Any]:
                message = input_data["message"]
                return {"echo": message, "length": len(message)}

            gateway = CapabilityExecutionService(
                self.services,
                engine,
                catalog=catalog,
                integration_registry=self._integration_registry,
            )
            gateway.register_handler("echo.v1", _echo_handler)
            self._capability_gateway = gateway
        return self._capability_gateway

    def _require_loopback_or_opt_in(self) -> None:
        if self.host not in _LOOPBACK_HOSTS and not self.allow_remote:
            raise ValueError(
                f"refusing to bind the API to non-loopback host {self.host!r}: "
                "remote access requires --allow-remote and a configured bearer token."
            )
        if self.host not in _LOOPBACK_HOSTS and not self.auth_token:
            raise ValueError(
                "refusing to bind the API to a non-loopback host without "
                "MODELBRIDGE_API_TOKEN or auth_token"
            )
        if self.host not in _LOOPBACK_HOSTS and not self._mtls_config.enabled:
            raise ValueError(
                "refusing to bind the API remotely without TLS; enable mTLS "
                "or terminate HTTPS in a trusted reverse proxy and keep the "
                "ModelBridge API loopback-only"
            )

    @staticmethod
    def _header_value(headers: Any, name: str) -> str | None:
        """Case-insensitive header lookup for dict-like / HTTPMessage inputs."""
        if headers is None:
            return None
        target = name.lower()
        try:
            items = headers.items()
        except AttributeError:
            return None
        for key, value in items:
            if str(key).lower() == target:
                return str(value)
        return None

    @staticmethod
    def _extract_client_cert_cn(client_cert: str) -> str | None:
        """Extract the subject common name from a client-certificate summary.

        Accepts both ``subject=commonName=client-id; issuer=...`` (the format
        emitted by the HTTP handler) and OpenSSL-style ``subject=/CN=...``.
        """
        for part in client_cert.split(";"):
            part = part.strip()
            if not part.lower().startswith("subject="):
                continue
            subject = part.split("=", 1)[1]
            for token in subject.replace("/", ",").split(","):
                token = token.strip()
                for prefix in ("CN=", "commonName="):
                    if token.startswith(prefix):
                        value = token[len(prefix) :].strip()
                        if value:
                            return value
        return None

    def _is_direct_loopback_request(self, headers: Any, client_address: str | None) -> bool:
        """Return True only for a local request that was not forwarded by a proxy."""
        if self.host not in _LOOPBACK_HOSTS:
            return False
        if client_address is not None:
            peer = str(client_address).split("%", 1)[0]
            if peer not in _LOOPBACK_HOSTS and not peer.startswith("127."):
                return False
        # A local reverse proxy or tunnel forwards remote traffic over a
        # loopback socket; never treat such requests as the local principal.
        for header in ("x-forwarded-for", "forwarded", "x-real-ip", "cf-connecting-ip"):
            if self._header_value(headers, header):
                return False
        return True

    def _verify_totp_for_principal(
        self, principal_id: str, headers: Any
    ) -> tuple[bool, str | None]:
        """Validate the X-TOTP header using persistent per-principal replay state."""
        totp_secret_b32 = self._totp_secrets.get(principal_id)
        if totp_secret_b32 is None:
            return False, "TOTP required: no secret configured for this token"
        totp_code = str(self._header_value(headers, "X-TOTP") or "").strip()
        if not totp_code:
            return False, "TOTP required: missing X-TOTP header"
        from modelbridge.auth.totp import create_totp_state

        with self._totp_lock:
            totp_state = self._totp_states.get(principal_id)
            if totp_state is None or totp_state.secret_b32 != totp_secret_b32:
                totp_state = create_totp_state(totp_secret_b32)
                self._totp_states[principal_id] = totp_state
            if not totp_state.verify(totp_code):
                return False, "TOTP required: invalid TOTP code"
        return True, None

    def authenticate(
        self, headers: Any, *, client_address: str | None = None
    ) -> tuple[Principal | None, str | None]:
        """Resolve a request-scoped principal from validated credentials.

        Derives identity exclusively from validated authentication material.
        Loopback requests resolve to a single ``local`` principal (the existing
        loopback trust model is preserved unchanged), unless the request was
        forwarded by a local proxy/tunnel, or mTLS client certificates are
        required.  Remote requests require a valid bearer token; the principal
        identifier is a salted hash of the token -- the raw token is never
        stored on the principal or logged.

        When mTLS is enabled, client certificate authentication is used instead
        of bearer tokens. The client certificate subject CN is used as the
        principal identifier.

        When TOTP 2FA is enabled, remote requests must also provide a valid
        TOTP code via the ``X-TOTP`` header. The principal's ``totp_verified``
        flag indicates whether the second factor was validated.

        Supports token rotation: multiple valid tokens are accepted during
        the grace period to enable zero-downtime rotation.

        Returns ``(None, error_message)`` for invalid or missing credentials.
        Returns ``(principal, None)`` on success.
        """
        mtls = self._mtls_config
        mtls_required = mtls.enabled and mtls.require_client_cert

        # Loopback requests resolve to the local principal, except when mTLS
        # client certificates are required or the request was proxied.  Local
        # requests are fully trusted: they carry read, write, execute, and
        # credential scopes (loopback is the local admin context).
        if self._is_direct_loopback_request(headers, client_address) and not mtls_required:
            return (
                Principal(
                    id="local",
                    source="loopback",
                    scopes={
                        Scope.READ,
                        Scope.WRITE,
                        Scope.EXECUTE,
                        Scope.CREDENTIAL,
                    },
                ),
                None,
            )

        # mTLS client certificate authentication
        if mtls_required:
            client_cert = self._header_value(headers, "X-Client-Cert")
            subject_cn = self._extract_client_cert_cn(client_cert) if client_cert else None
            if subject_cn:
                principal_id = f"mtls:{subject_cn}"
                if self._totp_enabled:
                    valid, error = self._verify_totp_for_principal(principal_id, headers)
                    if not valid:
                        return None, error
                    return (
                        Principal(
                            id=principal_id,
                            source="mtls",
                            totp_verified=True,
                            scopes={Scope.READ, Scope.WRITE},
                        ),
                        None,
                    )
                return Principal(
                    id=principal_id, source="mtls", scopes={Scope.READ, Scope.WRITE}
                ), None
            # Fail closed: do not fall back to bearer auth when mTLS is required.
            return None, "Client certificate authentication required"

        # Fall back to bearer token authentication
        if self.auth_token is None:
            return None, "Authentication required for remote API access"
        authorization = str(self._header_value(headers, "Authorization") or "")
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            return None, "Authentication required for remote API access"

        # Use TokenManager for rotation-aware validation
        is_valid, token_hash = self._token_manager.validate_token_string(token)
        if not is_valid:
            return None, "Invalid or expired bearer token"

        # Token valid - return principal with token hash identifier.
        # Remote bearer-token principals carry read scope by default; write,
        # admin, and credential scopes require explicit grants.
        principal_id = f"token:{token_hash}"

        # TOTP 2FA validation (persistent per-principal state prevents replay)
        if self._totp_enabled:
            valid, error = self._verify_totp_for_principal(principal_id, headers)
            if not valid:
                return None, error
            return (
                Principal(
                    id=principal_id,
                    source="remote",
                    totp_verified=True,
                    scopes={Scope.READ},
                ),
                None,
            )

        return Principal(id=principal_id, source="remote", scopes={Scope.READ}), None

    def authorize(self, headers: Any) -> bool:
        """Authenticate remote bindings; loopback remains token-free.

        Kept for backward compatibility.  Delegates to :meth:`authenticate`;
        callers that need the resolved principal should call
        :meth:`authenticate` directly.
        """
        principal, error = self.authenticate(headers)
        return principal is not None and error is None

    def _bounded_provider_models(self, provider: Any) -> list[Any]:
        """Bound provider discovery at two seconds to keep API requests responsive."""
        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(provider.list_models)
        try:
            return cast(list[Any], future.result(timeout=2.0))
        except FuturesTimeoutError:
            future.cancel()
            raise RuntimeError("provider discovery exceeded 2 seconds") from None
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    def _discover_provider_models(self, provider: Any) -> list[Any]:
        """Discover one provider's models within its own bounded budget."""
        provider.discover()
        return self._bounded_provider_models(provider)

    def _discover_all_models(self) -> list[tuple[Any, list[Any]]]:
        """Discover every provider concurrently within a single budget.

        Sequential discovery made an API call wait for every dead provider,
        so one unreachable endpoint could stall ``/v1/models`` or model
        routing for seconds.  Running the probes concurrently keeps the
        request responsive while still collecting every provider that is
        reachable; providers that miss the shared budget are skipped.
        """
        candidates = [provider for provider in self.providers if provider.provider_id != "github"]
        if not candidates:
            return []

        results: dict[int, list[Any]] = {}
        pool = ThreadPoolExecutor(max_workers=min(len(candidates), 8))
        futures = {
            pool.submit(self._discover_provider_models, provider): index
            for index, provider in enumerate(candidates)
        }
        pending = set(futures)
        deadline = time.monotonic() + self._DISCOVERY_BUDGET_SECONDS
        try:
            while pending:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    LOGGER.warning(
                        "Provider discovery budget %.1fs exhausted before %d providers completed",
                        self._DISCOVERY_BUDGET_SECONDS,
                        len(pending),
                    )
                    break
                done, pending = wait(pending, timeout=remaining)
                for future in done:
                    index = futures[future]
                    provider = candidates[index]
                    try:
                        results[index] = future.result()
                    except Exception as exc:  # pragma: no cover - provider failure
                        LOGGER.warning(
                            "Skipping provider %s during model discovery: %s",
                            provider.provider_id,
                            exc,
                        )
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        return [(candidates[index], results[index]) for index in sorted(results)]

    def list_models(self) -> ModelListResponse:
        """List available models from all registered providers.

        Returns:
            ModelListResponse with model data from all providers.

        Raises:
            RuntimeError: If model listing fails.
        """
        models: list[dict[str, Any]] = []
        for provider, provider_models in self._discover_all_models():
            for model in provider_models:
                models.append(
                    {
                        "id": model.model_id,
                        "object": "model",
                        "created": int(datetime.now(UTC).timestamp()),
                        "owned_by": provider.provider_id,
                        "provider_id": provider.provider_id,
                        "display_name": model.display_name,
                        "capabilities": model.capabilities.capabilities,
                        "attributes": model.attributes,
                    }
                )

        if not models:
            # Live discovery can return nothing when every provider is slow or
            # down.  Fall back to the durable registry so clients still see the
            # models this install knows about instead of an empty list.
            registry_models = self._registry_models()
            if registry_models:
                models = registry_models
                LOGGER.warning(
                    "Live provider discovery returned no models; using registry fallback (%d)",
                    len(registry_models),
                )

        # Audit the models list request (content-free)
        self.audit_extension.log_routing_decision(
            provider_id="local-api",
            model_id="",
            action="models_list",
            outcome="success",
            details={"model_count": len(models)},
        )

        return ModelListResponse(object="list", data=models)

    def _registry_models(self) -> list[dict[str, Any]]:
        """Return non-stale models from the durable registry, deduped by id.

        The registry is the last-resort source when live provider discovery is
        unavailable (for example, a provider is down or discovery exceeded its
        timeout).  Stale entries are omitted because their generation metadata
        may no longer match the provider.
        """
        stored = self.stored_models()
        records = stored.get("data", [])
        if not isinstance(records, list):
            return []
        now = int(datetime.now(UTC).timestamp())
        seen: set[str] = set()
        result: list[dict[str, Any]] = []
        for record in records:
            model_id = record.get("id")
            if not model_id or model_id in seen or record.get("stale"):
                continue
            seen.add(model_id)
            created = now
            last_seen = record.get("last_seen_at")
            if last_seen:
                with contextlib.suppress(TypeError, ValueError):
                    created = int(
                        datetime.fromisoformat(str(last_seen).replace("Z", "+00:00")).timestamp()
                    )
            provider_id = record.get("provider_id") or record.get("owned_by")
            result.append(
                {
                    "id": model_id,
                    "object": "model",
                    "created": created,
                    "owned_by": record.get("owned_by") or provider_id or "local-api",
                    "provider_id": provider_id,
                    "display_name": record.get("display_name") or model_id,
                    "capabilities": record.get("capabilities"),
                    "attributes": record.get("attributes"),
                }
            )
        return result

    def _find_registry_provider(self, model_id: str) -> Any | None:
        """Find a configured provider for a non-stale registry model.

        Returns ``None`` when the model is stale, absent from the registry, or
        its provider is not currently configured.
        """
        try:
            stored = self.stored_models()
        except Exception:
            LOGGER.exception("Failed to read model registry for chat fallback")
            return None
        for record in stored.get("data", []):
            if record.get("id") != model_id or record.get("stale"):
                continue
            provider_id = record.get("provider_id") or record.get("owned_by")
            for provider in self.providers:
                if provider.provider_id == provider_id:
                    return provider
            LOGGER.warning(
                "Model %s is in the registry but provider %s is not configured",
                model_id,
                provider_id,
            )
            return None
        return None

    def _find_live_provider(self, model_id: str) -> tuple[Any, Any] | None:
        """Find the first configured provider exposing a model live."""
        for provider, provider_models in self._discover_all_models():
            for model in provider_models:
                if model.model_id == model_id:
                    return provider, model
        return None

    def stored_models(self) -> dict[str, Any]:
        """Return the durable registry contents, without touching the network.

        The dashboard polls this view; live discovery belongs to
        ``/v1/models`` and the explicit ``models refresh`` command.
        """
        registry = ModelRegistry(resolve_paths().models_path)
        try:
            records = registry.load()
        except ModelRegistryError as exc:
            return {
                "object": "list",
                "data": [],
                "source": "registry",
                "error": str(exc),
            }
        data = [
            {
                "id": record.model_id,
                "object": "model",
                "owned_by": record.provider_id,
                "provider_id": record.provider_id,
                "display_name": record.display_name,
                "capabilities": record.capabilities.capabilities,
                "stale": record.stale,
                "stale_reason": record.stale_reason,
                "last_seen_at": record.last_seen_at.isoformat(),
            }
            for record in records
        ]
        return {
            "object": "list",
            "data": data,
            "source": "registry",
        }

    def provider_cards(self) -> list[dict[str, Any]]:
        """Return descriptor cards for every registered provider (no network).

        ``discover()`` is deliberately not used here: the GitHub adapter probes
        its endpoint during discovery, and the dashboard must stay local-first
        and fast even without internet access.  These cards are identity
        metadata only; health is a separate, explicit probe.
        """
        cards: list[dict[str, Any]] = []
        for provider in self.providers:
            provider_type = getattr(provider, "provider_type", "unknown")
            credential_required = getattr(provider, "requires_credential", None)
            cards.append(
                {
                    "provider_id": provider.provider_id,
                    "display_name": provider.display_name,
                    "provider_type": getattr(provider_type, "value", provider_type),
                    "credential_required": credential_required,
                }
            )
        return cards

    def platform_cards(self) -> list[dict[str, Any]]:
        """Return detection + descriptor state for every registered platform."""
        cards: list[dict[str, Any]] = []
        for platform in self.platforms:
            try:
                descriptor = platform.describe()
                detection = platform.detect()
                cards.append(
                    {
                        "platform_id": descriptor.platform_id,
                        "display_name": descriptor.display_name,
                        "status": detection.status.value,
                        "version": detection.version,
                        "config_mechanism": descriptor.config_mechanism.value,
                        "limitations": list(descriptor.limitations),
                    }
                )
            except Exception:
                LOGGER.exception("Failed to inspect platform %s", platform.platform_id)
                cards.append(
                    {
                        "platform_id": platform.platform_id,
                        "status": "unknown",
                        "error": "inspection failed",
                    }
                )
        return cards

    def diagnostics(self) -> dict[str, Any]:
        """Return the bounded, content-free diagnostics document."""
        exporter = DiagnosticsExporter(
            self.audit_extension,
            log_dir=self.audit_path.parent,
        )
        document = exporter.export().to_dict()
        # The exporter is deliberately generic; the local API knows its own
        # registries, so fill in the real counts instead of its zero defaults.
        document["adapter_info"] = {
            "providers": self.provider_cards(),
            "platforms": self.platform_cards(),
        }
        document["registry_stats"] = {
            "providers": len(self.providers),
            "platforms": len(self.platforms),
        }
        return document

    def _register_default_connectors(self) -> None:
        """Register built-in and env-configured connectors into _connector_registry.

        The NativeConnector is always registered (no network required). Additional
        connectors are read from the MODELBRIDGE_CONNECTORS env var as a JSON array
        of connector config objects:

          [{"type":"rest","id":"my-api","base_url":"https://api.example.com",
            "credential_ref":"env:API_KEY"},
           {"type":"graphql","id":"gql","endpoint_url":"https://api.example.com/graphql"},
           {"type":"openapi","id":"petstore","spec":"https://example.com/openapi.json"},
           {"type":"plugin","id":"my-plugin","module_path":"my.package.connector"},
           {"type":"native","id":"native"}]

        Registration failures are surfaced via the debug tracer (content-free) and
        never prevent the server from starting.
        """
        import json
        import os

        registered: list[str] = []

        # Always register the native (in-process) connector.
        try:
            self._connector_registry.register(NativeConnector())
            registered.append("native")
        except Exception as exc:  # pragma: no cover - defensive
            trace_action(
                component="connector.registry",
                action="register_native",
                result="error",
                metadata={"error": type(exc).__name__},
            )

        # Env-configured connectors from MODELBRIDGE_CONNECTORS.
        raw = os.environ.get("MODELBRIDGE_CONNECTORS", "")
        if not raw.strip():
            return

        try:
            configs = json.loads(raw)
        except json.JSONDecodeError as exc:
            trace_action(
                component="connector.registry",
                action="parse_config",
                result="error",
                metadata={"error": type(exc).__name__},
            )
            return

        if not isinstance(configs, list):
            trace_action(
                component="connector.registry",
                action="parse_config",
                result="error",
                metadata={"error": "config is not a JSON array"},
            )
            return

        for cfg in configs:
            if not isinstance(cfg, dict):
                continue
            connector_id = cfg.get("id") or cfg.get("connector_id")
            connector_type = cfg.get("type", "").lower()
            if not connector_id or not connector_type:
                continue

            try:
                adapter = self._build_connector_adapter(connector_type, connector_id, cfg)
                self._connector_registry.register(adapter)
                registered.append(connector_id)
                trace_action(
                    component="connector.registry",
                    action="register",
                    result="ok",
                    metadata={"connector_id": connector_id, "type": connector_type},
                )
            except Exception as exc:
                trace_action(
                    component="connector.registry",
                    action="register",
                    result="error",
                    metadata={
                        "connector_id": connector_id,
                        "type": connector_type,
                        "error": type(exc).__name__,
                    },
                )

    def _build_connector_adapter(
        self, connector_type: str, connector_id: str, cfg: dict[str, Any]
    ) -> ConnectorAdapter:
        """Build a ConnectorAdapter instance from a config dict.

        Never stores raw secrets — credential_ref values are passed through as
        opaque references.
        """
        credential_ref = cfg.get("credential_ref")
        auth_scheme = cfg.get("auth_scheme")
        if auth_scheme is None:
            auth_scheme = AuthScheme.CREDENTIAL_REF if credential_ref else AuthScheme.NONE

        if connector_type == "rest":
            return RESTConnector(
                connector_id=connector_id,
                base_url=cfg["base_url"],
                display_name=cfg.get("display_name"),
                auth_scheme=auth_scheme,
                credential_ref=credential_ref,
                timeout=float(cfg.get("timeout", 10.0)),
                headers=cfg.get("headers"),
            )
        if connector_type == "graphql":
            return GraphQLConnector(
                connector_id=connector_id,
                endpoint_url=cfg["endpoint_url"],
                auth_scheme=auth_scheme,
                credential_ref=credential_ref,
                timeout=float(cfg.get("timeout", 30.0)),
            )
        if connector_type == "openapi":
            spec = cfg.get("spec", {})
            if not isinstance(spec, str | dict):
                spec = {}
            return OpenAPIConnector(
                connector_id=connector_id,
                spec=spec,
                auth_scheme=auth_scheme,
                credential_ref=credential_ref,
                timeout=float(cfg.get("timeout", 30.0)),
            )
        if connector_type == "plugin":
            module_path = cfg.get("module_path")
            if not isinstance(module_path, str):
                module_path = ""
            return PluginConnector(
                connector_id=connector_id,
                module_path=module_path,
                credential_ref=credential_ref,
            )
        if connector_type == "native":
            return NativeConnector()
        if connector_type == "mcp":
            command = cfg.get("command")
            if not isinstance(command, list):
                command = []
            return MCPClientConnector(
                command=command,
            )
        raise ValueError(f"unknown connector type: {connector_type!r}")

    def _record_request(self, endpoint: str, success: bool = True) -> None:
        """Record a request outcome for analytics (content-free)."""
        self._metrics.record_request(endpoint, success)

    def analytics_metrics(self) -> dict[str, Any]:
        """Return real-time metrics for the analytics dashboard (content-free)."""
        return {
            "metrics": self._metrics.snapshot(),
            "scope": "process-local",
            "persistent": False,
            "note": "Metrics are in memory and reset when the API process restarts.",
        }

    def analytics_cost(self) -> dict[str, Any]:
        """Return estimated cost breakdown based on accumulated token usage.

        Costs are planning estimates using _TOKEN_PRICING rates per 1K tokens.
        Actual provider pricing may differ.
        """
        snapshot = self._metrics.snapshot()
        tokens = snapshot["tokens"]
        models = snapshot["models_used"]

        per_model: list[dict[str, Any]] = []
        total_estimated_usd = 0.0

        for model_id, entry in models.items():
            rate = _TOKEN_PRICING.get(model_id, _TOKEN_PRICING["default"])
            estimated_usd = (entry["total_tokens"] / 1000.0) * rate
            total_estimated_usd += estimated_usd
            per_model.append(
                {
                    "model": model_id,
                    "requests": entry["requests"],
                    "prompt_tokens": entry["prompt_tokens"],
                    "completion_tokens": entry["completion_tokens"],
                    "total_tokens": entry["total_tokens"],
                    "rate_per_1k_usd": rate,
                    "estimated_usd": round(estimated_usd, 6),
                }
            )

        per_model.sort(key=lambda m: m["estimated_usd"], reverse=True)
        return {
            "scope": "process-local",
            "estimated_total_usd": round(total_estimated_usd, 6),
            "tokens": tokens,
            "default_pricing_per_1k": {
                "prompt": _TOKEN_PRICING["default"],
                "completion": _TOKEN_PRICING["default"],
            },
            "by_model": per_model,
            "note": "Planning estimates only; actual provider pricing may differ.",
        }

    def audit_summary(self) -> dict[str, Any]:
        """Return aggregate audit counts without exposing record details."""
        summary = self.diagnostics().get("audit_summary", {})
        return {"audit_summary": summary}

    # -- Business Context Switching Endpoints (Mandatory per the mandatory addition) --

    def business_current(self) -> dict[str, Any]:
        """Return the currently active business and project (session-scoped).

        GET /api/business/current
        """
        # Resolve the active business from the organization store
        # In a full implementation, this would look up the organization store
        # For now, return the session-scoped active context
        business_id = current_business_id
        project_id = current_project_id

        # Build response with available information
        result = {
            "business_id": business_id,
            "project_id": project_id,
            "has_active_business": business_id is not None,
            "scope": "session",
        }

        # Audit the request
        self._record_request("business.current", True)

        return result

    def business_select(self) -> dict[str, Any]:
        """Select the active business and project.

        POST /api/business/select
        Body: {business_id: str, project_id?: str, reason?: str}
        Requires appropriate approval depending on risk classification.
        """
        # In a full implementation, this would parse the request body
        # and validate through the permission engine
        # For now, accept a simple query or body

        # Parse the request - in a real implementation, this would use
        # the request parsing from the HTTP handler
        # For now, return an error indicating the endpoint needs implementation
        self._record_request("business.select", False)

        return {
            "status": "not_implemented",
            "message": "business_select endpoint requires full implementation with permission validation",
            "note": "This is a mandatory endpoint per the External AI Agent Context Switching requirement",
        }

    def agent_register(
        self,
        agent_id: str,
        name: str,
        provider: str,
        connection_type: str,
        permitted_businesses: list[str],
        permitted_projects: list[str],
    ) -> dict[str, Any]:
        """Register an external agent with business/project permissions.

        GET /api/agent/{agent_id}/register
        """
        # Store the agent's permitted businesses and projects
        # Default: empty sets = no business access (mandatory: default deny)
        agent_business_permissions[agent_id] = {
            "permitted_businesses": set(permitted_businesses or []),
            "permitted_projects": set(permitted_projects or []),
        }

        # Create audit record
        self._record_request("agent.register", True)

        return {
            "agent_id": agent_id,
            "name": name,
            "provider": provider,
            "connection_type": connection_type,
            "permitted_businesses": list(
                agent_business_permissions[agent_id]["permitted_businesses"]
            ),
            "permitted_projects": list(agent_business_permissions[agent_id]["permitted_projects"]),
            "default_deny": True,  # Mandatory: new agents have no access by default
            "message": "Agent registered with default deny - no business access until explicitly granted",
        }

    def agent_update_permissions(
        self, agent_id: str, permitted_businesses: list[str], permitted_projects: list[str]
    ) -> dict[str, Any]:
        """Update an agent's permitted businesses and projects.

        PUT /api/agent/{agent_id}/permissions
        """
        if agent_id not in agent_business_permissions:
            agent_business_permissions[agent_id] = {
                "permitted_businesses": set(),
                "permitted_projects": set(),
            }

        agent_business_permissions[agent_id] = {
            "permitted_businesses": set(permitted_businesses or []),
            "permitted_projects": set(permitted_projects or []),
        }

        # Create audit record
        self._record_request("agent.update_permissions", True)

        return {
            "agent_id": agent_id,
            "permitted_businesses": list(
                agent_business_permissions[agent_id]["permitted_businesses"]
            ),
            "permitted_projects": list(agent_business_permissions[agent_id]["permitted_projects"]),
            "message": "Agent permissions updated",
        }

    def agent_revoke_access(
        self, agent_id: str, business_id: str | None = None, project_id: str | None = None
    ) -> dict[str, Any]:
        """Revoke an agent's access to a business or project.

        POST /api/agent/{agent_id}/revoke
        """
        if agent_id in agent_business_permissions:
            # Remove specific business/project from permitted sets
            permissions = agent_business_permissions[agent_id]
            if business_id is not None:
                permissions["permitted_businesses"].discard(business_id)
            if project_id is not None:
                permissions["permitted_projects"].discard(project_id)

            # If both sets are now empty, the agent has no business access
            if not permissions["permitted_businesses"] and not permissions["permitted_projects"]:
                pass  # Optionally remove the agent entry entirely (commented for audit trail)

        self._record_request("agent.revoke", True)

        return {
            "agent_id": agent_id,
            "business_id_removed": business_id,
            "project_id_removed": project_id,
            "remaining_permitted_businesses": list(
                agent_business_permissions.get(agent_id, {}).get("permitted_businesses", set())
            ),
            "remaining_permitted_projects": list(
                agent_business_permissions.get(agent_id, {}).get("permitted_projects", set())
            ),
            "message": "Agent access revoked",
        }

    def context_provenance(self) -> dict[str, Any]:
        """Inspect context provenance (source, when set, by whom).

        GET /api/context/provenance
        """
        # In a full implementation, this would query the audit store
        # For now, return the current active context provenance
        result: dict[str, Any] = {
            "active_business_id": current_business_id,
            "active_project_id": current_project_id,
            "agent_permissions": {},
            "message": "Context provenance inspection - full implementation queries audit store",
        }

        # Audit the request
        self._record_request("context.provenance", True)

        return result

    def business_projects(self, business_id: str) -> dict[str, Any]:
        """List projects within a business.

        GET /api/business/{business_id}/projects
        """
        # In a full implementation, this would look up the organization/business store
        # For now, return available projects from the model
        result = {
            "business_id": business_id,
            "projects": [],  # Would be populated from the store
            "message": "Business projects listing - full implementation queries organization store",
        }

        self._record_request("business.projects", True)

        return result

    def _switch_profile(
        self,
        request: SwitchRequest,
    ) -> tuple[ConnectionProfile, Any, Any]:
        provider = self.providers.try_get(request.provider)
        if provider is None:
            raise ValueError(f"unknown provider {request.provider!r}")
        platform = self.platforms.try_get(request.platform)
        if platform is None:
            raise ValueError(f"unknown platform {request.platform!r}")
        provider.describe_model(request.model)
        descriptor = provider.discover()
        profile = ConnectionProfile(
            name=f"{request.provider}/{request.model}",
            provider_id=request.provider,
            model_id=request.model,
            platform_id=request.platform,
            endpoint=descriptor.endpoint,
        )
        return profile, provider, platform

    def switch_preview(self, request: SwitchRequest) -> dict[str, Any]:
        """Preview a switch through the real transaction engine."""
        profile, provider, platform = self._switch_profile(request)
        paths = resolve_paths()
        engine = ConfigurationTransactionEngine(
            paths=paths,
            audit=AuditLog(paths.audit_log_path),
        )
        outcome = engine.switch(
            provider=provider,
            platform=platform,
            profile=profile,
            approve=lambda _plan, _validation, _assessment: False,
            dry_run=True,
        )
        return self._switch_outcome_payload(outcome)

    def switch_approve(self, request: SwitchRequest) -> dict[str, Any]:
        """Apply one explicitly approved switch through the real transaction engine."""
        profile, provider, platform = self._switch_profile(request)
        paths = resolve_paths()
        engine = ConfigurationTransactionEngine(
            paths=paths,
            audit=AuditLog(paths.audit_log_path),
        )
        outcome = engine.switch(
            provider=provider,
            platform=platform,
            profile=profile,
            approve=lambda _plan, _validation, _assessment: True,
            dry_run=False,
        )
        return self._switch_outcome_payload(outcome)

    @staticmethod
    def _switch_outcome_payload(outcome: Any) -> dict[str, Any]:
        result = outcome.result
        return {
            "outcome": result.model_dump(mode="json"),
            "assessment": (
                outcome.assessment.model_dump(mode="json")
                if outcome.assessment is not None
                else None
            ),
            "plan": outcome.plan.model_dump(mode="json") if outcome.plan is not None else None,
            "pre_validation": (
                outcome.pre_validation.model_dump(mode="json")
                if outcome.pre_validation is not None
                else None
            ),
            "post_validation": (
                outcome.post_validation.model_dump(mode="json")
                if outcome.post_validation is not None
                else None
            ),
            "verification": (
                outcome.verification.model_dump(mode="json")
                if outcome.verification is not None
                else None
            ),
        }

    def chat_completion(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
        """Route and execute one non-streaming chat completion."""
        # Find the provider that offers the requested model, falling back to
        # the durable registry when live discovery is unavailable.
        resolved = self._find_live_provider(request.model)
        target_provider = resolved[0] if resolved is not None else None
        if target_provider is None:
            target_provider = self._find_registry_provider(request.model)
            if target_provider is not None:
                LOGGER.warning(
                    "Model %r not found in live providers; resolving from registry via %s",
                    request.model,
                    target_provider.provider_id,
                )

        if target_provider is None:
            # Audit the failed request
            self.audit_extension.log_routing_decision(
                provider_id="local-api",
                model_id=request.model,
                action="chat_completion",
                outcome="failure",
                details={"reason": "model_not_found"},
            )
            raise ValueError(f"Model {request.model!r} not found or not routeable")

        # Build messages for the provider
        messages = [{"role": m.role, "content": m.content or ""} for m in request.messages]
        if not isinstance(target_provider, GeneratingProviderAdapter):
            self._metrics.record_provider_result(
                provider_id=target_provider.provider_id,
                outcome="error",
            )
            raise RuntimeError(
                f"provider {target_provider.provider_id!r} does not implement generation"
            )

        try:
            result = target_provider.generate(
                model_id=request.model,
                messages=messages,
                temperature=request.temperature,
                max_tokens=request.max_tokens,
            )
        except Exception as exc:
            self._metrics.record_provider_result(
                provider_id=target_provider.provider_id,
                outcome="error",
            )
            self.audit_extension.log_routing_decision(
                provider_id=target_provider.provider_id,
                model_id=request.model,
                action="chat_completion",
                outcome="failure",
                details={"error": type(exc).__name__},
            )
            raise RuntimeError(f"provider generation failed: {type(exc).__name__}") from exc

        self._metrics.record_provider_result(
            provider_id=target_provider.provider_id,
            outcome="success",
            latency_ms=result.latency_ms,
        )

        # Audit the chat completion request (content-free - no message content)
        self.audit_extension.log_routing_decision(
            provider_id=target_provider.provider_id,
            model_id=request.model,
            action="chat_completion",
            outcome="routed",
            details={
                "message_count": len(messages),
                "stream": request.stream,
                "has_max_tokens": request.max_tokens is not None,
                "latency_ms": result.latency_ms,
            },
        )
        self._metrics.record_tokens(
            request.model,
            result.prompt_tokens,
            result.completion_tokens,
        )

        return ChatCompletionResponse(
            id=f"cm-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}",
            created=int(datetime.now(UTC).timestamp()),
            model=request.model,
            choices=[
                ChatCompletionChoice(
                    index=0,
                    message=ChatMessage(
                        role="assistant",
                        content=result.content,
                    ),
                    finish_reason=result.finish_reason,
                )
            ],
            usage={
                "prompt_tokens": result.prompt_tokens,
                "completion_tokens": result.completion_tokens,
                "total_tokens": result.prompt_tokens + result.completion_tokens,
            },
        )

    def stream_chat_completion(self, request: ChatCompletionRequest) -> tuple[str, Any]:
        """Resolve a streaming provider and return its iterator plus provider id."""
        for provider in self.providers:
            if provider.provider_id == "github":
                continue
            try:
                if any(
                    model.model_id == request.model
                    for model in self._bounded_provider_models(provider)
                ):
                    if not isinstance(provider, GeneratingProviderAdapter):
                        raise RuntimeError(
                            f"provider {provider.provider_id!r} does not implement streaming"
                        )
                    messages = [
                        {"role": message.role, "content": message.content or ""}
                        for message in request.messages
                    ]
                    chunks = provider.stream_generate(
                        model_id=request.model,
                        messages=messages,
                        temperature=request.temperature,
                        max_tokens=request.max_tokens,
                    )
                    return provider.provider_id, chunks
            except Exception as exc:
                LOGGER.warning(
                    "Provider %s failed while resolving streaming completion: %s",
                    provider.provider_id,
                    type(exc).__name__,
                )
                continue

        # Fall back to the durable registry when live discovery is unavailable.
        provider = self._find_registry_provider(request.model)
        if provider is not None:
            if not isinstance(provider, GeneratingProviderAdapter):
                raise RuntimeError(
                    f"provider {provider.provider_id!r} does not implement streaming"
                )
            messages = [
                {"role": message.role, "content": message.content or ""}
                for message in request.messages
            ]
            chunks = provider.stream_generate(
                model_id=request.model,
                messages=messages,
                temperature=request.temperature,
                max_tokens=request.max_tokens,
            )
            return provider.provider_id, chunks

        raise ValueError(f"Model {request.model!r} not found or not routeable")

    def start(self) -> None:
        """Bind the socket and serve the local API on a background thread.

        Loopback-only by default.  Binding a non-loopback host requires
        ``allow_remote=True`` and a configured bearer token. Loopback requests
        remain unauthenticated.

        When mTLS is enabled, the server will require client certificate
        authentication for all connections.
        """
        if self._is_running:
            LOGGER.warning("Local API server is already running")
            return

        self._require_loopback_or_opt_in()
        server = _APIServer((self.host, self.port), _APIRequestHandler, self)

        # Configure mTLS if enabled
        if self._mtls_config.enabled:
            self._setup_mtls(server)

        self._server = server
        self.port = int(server.server_address[1])
        self._thread = threading.Thread(
            target=server.serve_forever,
            name="modelbridge-api",
            daemon=True,
        )
        self._thread.start()
        self._is_running = True

        # Clean up old audit log entries on startup (production mode only)
        if self.production_mode:
            try:
                removed = self._audit_log.cleanup_old_events()
                if removed:
                    LOGGER.info(
                        "Audit log cleanup: removed %d events older than %d days",
                        removed,
                        self.audit_retention_days,
                    )
            except Exception as exc:  # pragma: no cover - defensive
                LOGGER.warning("Audit log cleanup failed: %s", exc)

        protocol = "https" if self._mtls_config.enabled else "http"
        LOGGER.info(
            "Serving local API on %s://%s:%s (loopback-only=%s, mtls=%s)",
            protocol,
            self.host,
            self.port,
            self.host in _LOOPBACK_HOSTS,
            self._mtls_config.enabled,
        )

    def _setup_mtls(self, server: _APIServer) -> None:
        """Configure the server socket for mTLS."""
        mtls = self._mtls_config

        # If auto-generate is enabled, create/generate certificates
        if mtls.auto_generate:
            store = TLSCertificateStore(mtls.cert_store_path)
            ca = create_certificate_authority(store)
            create_server_credentials(ca, store, self.host)

            # Use generated paths
            mtls.ca_cert_path = mtls.ca_cert_path or (mtls.cert_store_path / "ca" / "ca.pem")
            mtls.server_cert_path = mtls.server_cert_path or (
                mtls.cert_store_path / "server" / "server.pem"
            )
            mtls.server_key_path = mtls.server_key_path or (
                mtls.cert_store_path / "server" / "server-key.pem"
            )

        # Validate required files exist
        if not mtls.ca_cert_path or not mtls.ca_cert_path.exists():
            raise ValueError(f"CA certificate not found: {mtls.ca_cert_path}")
        if not mtls.server_cert_path or not mtls.server_cert_path.exists():
            raise ValueError(f"Server certificate not found: {mtls.server_cert_path}")
        if not mtls.server_key_path or not mtls.server_key_path.exists():
            raise ValueError(f"Server private key not found: {mtls.server_key_path}")

        # Create SSL context
        context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        context.load_cert_chain(
            certfile=str(mtls.server_cert_path), keyfile=str(mtls.server_key_path)
        )
        context.load_verify_locations(cafile=str(mtls.ca_cert_path))

        if mtls.require_client_cert:
            context.verify_mode = ssl.CERT_REQUIRED
        else:
            context.verify_mode = ssl.CERT_OPTIONAL

        # Modern TLS settings
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.maximum_version = ssl.TLSVersion.TLSv1_3
        context.set_ciphers("ECDHE+AESGCM:ECDHE+CHACHA20:DHE+AESGCM:DHE+CHACHA20")

        # Wrap the server socket
        server.socket = context.wrap_socket(server.socket, server_side=True)

    def stop(self) -> None:
        """Stop serving and close the socket."""
        if not self._is_running or self._server is None:
            LOGGER.warning("Local API server is not running")
            return

        LOGGER.info("Stopping local API server on %s:%s", self.host, self.port)
        self._server.shutdown()
        self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._server = None
        self._thread = None
        self._is_running = False

    def get_status(self) -> dict[str, Any]:
        """Return the current status of the local API server.

        Returns:
            A dict with server status information.
        """
        mtls = self._mtls_config
        return {
            "host": self.host,
            "port": self.port,
            "is_running": self.is_running,
            "loopback_only": self.host in _LOOPBACK_HOSTS,
            "auth_required": self.host not in _LOOPBACK_HOSTS,
            "auth_mode": "mtls"
            if mtls.enabled
            else ("bearer" if self.host not in _LOOPBACK_HOSTS else "loopback"),
            "mtls_enabled": mtls.enabled,
            "mtls_require_client_cert": mtls.require_client_cert,
            "mtls_auto_generate": mtls.auto_generate,
            "providers": list(self.providers.keys()),
            "schema_version": 1,
        }

    def _run_async(self, coro: Coroutine[Any, Any, Any]) -> Any:
        """Run an async coroutine in the thread pool executor."""
        future = self._async_executor.submit(asyncio.run, coro)
        return future.result()

    # --- OIDC Authentication Endpoints ---

    def oidc_authorize(self, redirect_uri: str | None = None) -> dict[str, Any]:
        """Start OIDC authorization flow."""
        if not self._oidc_enabled or self._oidc_client is None:
            raise ValueError("OIDC is not enabled")
        # OIDCClient.start_authorization requires redirect_uri
        if redirect_uri is None:
            redirect_uri = f"http://{self.host}:{self.port}/auth/oidc/callback"
        auth_url, state = self._oidc_client.start_authorization(redirect_uri=redirect_uri)
        return {
            "authorization_url": auth_url,
            "state": state.state,  # PKCEState has state field
        }

    def oidc_callback(self, code: str, state: str) -> dict[str, Any]:
        """Handle OIDC callback and exchange code for tokens."""
        if not self._oidc_enabled or self._oidc_client is None:
            raise ValueError("OIDC is not enabled")
        token_response, id_token = self._run_async(
            self._oidc_client.exchange_code(code=code, state=state)
        )
        return {
            "access_token": token_response.access_token,
            "refresh_token": token_response.refresh_token,
            "id_token": id_token.model_dump() if hasattr(id_token, "model_dump") else str(id_token),
            "expires_in": token_response.expires_in,
            "token_type": token_response.token_type,
        }

    def oidc_token(self, code: str, state: str) -> dict[str, Any]:
        """Exchange authorization code for tokens (backend endpoint)."""
        return self.oidc_callback(code=code, state=state)

    def oidc_userinfo(self, access_token: str) -> dict[str, Any]:
        """Get user info from OIDC provider."""
        if not self._oidc_enabled or self._oidc_client is None:
            raise ValueError("OIDC is not enabled")
        userinfo: dict[str, Any] = self._run_async(
            self._oidc_client.get_userinfo(access_token=access_token)
        )
        return userinfo

    def oidc_providers(self) -> list[str]:
        """List configured OIDC providers (single provider supported)."""
        if not self._oidc_enabled or self._oidc_client is None:
            return []
        return ["default"]  # Single provider

    def oidc_jwks(self) -> dict[str, Any]:
        """Get OIDC JWKS (JSON Web Key Set) for token verification."""
        if not self._oidc_enabled or self._oidc_client is None:
            raise ValueError("OIDC is not enabled")
        # Return the JWKS from the provider's config
        try:
            jwks = self._oidc_client.config.get_jwks()
        except Exception:
            # If provider's JWKS is unavailable, return empty key set
            jwks = {"keys": []}
        if not jwks:
            return {"keys": []}
        return jwks

    def oidc_well_known(self) -> dict[str, Any]:
        """Get OIDC well-known configuration (OpenID Connect Discovery)."""
        if not self._oidc_enabled or self._oidc_client is None:
            raise ValueError("OIDC is not enabled")
        config = self._oidc_client.config
        return {
            "issuer": config.issuer,
            "authorization_endpoint": config.authorization_endpoint,
            "token_endpoint": config.token_endpoint,
            "jwks_uri": f"http://{self.host}:{self.port}/auth/oidc/jwks",
            "userinfo_endpoint": config.userinfo_endpoint,
            "end_session_endpoint": config.end_session_endpoint,
            "scopes_supported": ["openid", "email", "profile"],
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "subject_types_supported": ["public"],
            "id_token_signing_alg_values_supported": ["RS256"],
            "token_endpoint_auth_methods_supported": ["client_secret_post", "client_secret_basic"],
            "claims_supported": [
                "sub",
                "iss",
                "aud",
                "exp",
                "iat",
                "auth_time",
                "nonce",
                "email",
                "email_verified",
                "name",
                "preferred_username",
                "picture",
            ],
        }

    # --- Per-Tenant OIDC Authentication (Multi-Tenant) ---

    def _get_tenant_oidc_client(self, tenant_id: str) -> OIDCClient | None:
        """Get or create OIDC client for a tenant."""
        if tenant_id in self._oidc_clients:
            return self._oidc_clients[tenant_id]

        # Load tenant and its identity provider
        tenant = self.services.tenants.get_tenant(tenant_id)
        if not tenant or not tenant.get("identity_provider"):
            return None

        ip = tenant["identity_provider"]
        if ip.get("provider_type") not in ("google", "microsoft"):
            return None

        # Build OIDC config from tenant's identity provider
        from modelbridge.auth.oidc import OIDCConfig

        if ip["provider_type"] == "google":
            issuer = "https://accounts.google.com"
            scopes = ip.get("scopes") or ["openid", "email", "profile"]
        else:  # microsoft
            tenant_domain = ip.get("tenant_id") or "common"
            issuer = f"https://login.microsoftonline.com/{tenant_domain}/v2.0"
            scopes = ip.get("scopes") or ["openid", "email", "profile"]

        oidc_config = OIDCConfig(
            issuer=issuer,
            client_id=ip["client_id"],
            client_secret=ip["client_secret"],
            redirect_uri="",  # Will be set per-request
            scopes=scopes,
        )

        client = OIDCClient(oidc_config)
        self._oidc_clients[tenant_id] = client
        return client

    def _get_tenant_oidc_client_by_state(self, state: str) -> tuple[OIDCClient | None, str | None]:
        """Get OIDC client for a tenant based on state parameter. Returns (client, tenant_id)."""
        # Look up tenant_id from state mapping (single-use, with expiry).
        entry = self._state_tenant_map.pop(state, None)
        if entry is None:
            return None, None
        tenant_id, expires_at = entry
        if time.time() > expires_at:
            return None, None
        client = self._get_tenant_oidc_client(tenant_id)
        return client, tenant_id

    def _create_session(self, tenant_id: str, principal_id: str, id_token: dict[str, Any]) -> str:
        """Create a session and return session ID."""
        import secrets
        import time

        session_id = secrets.token_urlsafe(32)
        now = time.time()
        with self._sessions_lock:
            # Prune expired sessions and bound memory growth.
            expired = [
                sid for sid, session in self._sessions.items() if session["expires_at"] < now
            ]
            for sid in expired:
                self._sessions.pop(sid, None)
            while len(self._sessions) >= self._max_sessions:
                oldest = min(
                    self._sessions,
                    key=lambda sid: self._sessions[sid]["created_at"],
                    default=None,
                )
                if oldest is None:
                    break
                self._sessions.pop(oldest, None)
            self._sessions[session_id] = {
                "tenant_id": tenant_id,
                "principal_id": principal_id,
                "created_at": now,
                "expires_at": now + self._session_ttl,
                "id_token": id_token,
            }
        return session_id

    def _get_session(self, session_id: str) -> dict[str, Any] | None:
        """Get session by ID, return None if expired or not found."""
        import time

        with self._sessions_lock:
            session = self._sessions.get(session_id)
            if not session:
                return None
            if session["expires_at"] < time.time():
                self._sessions.pop(session_id, None)
                return None
            return dict(session)

    def _delete_session(self, session_id: str) -> bool:
        """Delete a session."""
        with self._sessions_lock:
            return self._sessions.pop(session_id, None) is not None

    def oidc_login(self, tenant_id: str, redirect_uri: str | None = None) -> dict[str, Any]:
        """Start OIDC authorization flow for a specific tenant."""
        if not self._oidc_enabled:
            raise ValueError("OIDC is not enabled")

        client = self._get_tenant_oidc_client(tenant_id)
        if client is None:
            raise ValueError(f"No OIDC provider configured for tenant {tenant_id}")

        if redirect_uri is None:
            redirect_uri = f"http://{self.host}:{self.port}/auth/oidc/callback"

        auth_url, state = client.start_authorization(redirect_uri=redirect_uri)

        # Store tenant_id mapping for callback (single-use, time-limited).
        now = time.time()
        expired_states = [
            key for key, (_tenant, expires) in self._state_tenant_map.items() if expires < now
        ]
        for key in expired_states:
            self._state_tenant_map.pop(key, None)
        if len(self._state_tenant_map) >= 1000:
            raise ValueError("Too many pending OIDC login attempts; try again shortly")
        self._state_tenant_map[state.state] = (tenant_id, now + self._state_ttl)

        return {
            "authorization_url": auth_url,
            "state": state.state,
            "tenant_id": tenant_id,
        }

    def oidc_callback_tenant(self, code: str, state: str) -> dict[str, Any]:
        """Handle OIDC callback for a specific tenant and create session."""
        if not self._oidc_enabled:
            raise ValueError("OIDC is not enabled")

        client, tenant_id = self._get_tenant_oidc_client_by_state(state)
        if client is None or tenant_id is None:
            raise ValueError("Invalid or expired state parameter, or no OIDC provider configured")

        token_response, id_token = self._run_async(client.exchange_code(code=code, state=state))

        # Extract principal ID from ID token
        principal_id = id_token.get("sub") if hasattr(id_token, "get") else str(id_token)

        # Create session
        session_id = self._create_session(tenant_id, principal_id, id_token)

        # Return tokens + session cookie info
        return {
            "access_token": token_response.access_token,
            "refresh_token": token_response.refresh_token,
            "id_token": (
                id_token.model_dump() if hasattr(id_token, "model_dump") else str(id_token)
            ),
            "expires_in": token_response.expires_in,
            "token_type": token_response.token_type,
            "session_id": session_id,
            "tenant_id": tenant_id,
            "principal_id": principal_id,
        }

    def oidc_logout(self, session_id: str) -> dict[str, Any]:
        """Log out user by deleting session."""
        self._delete_session(session_id)
        return {"logged_out": True}

    def oidc_session(self, session_id: str) -> dict[str, Any] | None:
        """Get session info by ID."""
        session = self._get_session(session_id)
        if not session:
            return None
        return {
            "tenant_id": session["tenant_id"],
            "principal_id": session["principal_id"],
            "created_at": session["created_at"],
            "expires_at": session["expires_at"],
        }

    def validate_session(self, session_id: str | None) -> dict[str, Any] | None:
        """Validate a session ID and return session info if valid."""
        if not session_id:
            return None
        return self.oidc_session(session_id)

    def get_session_from_request(self, headers: dict[str, str]) -> dict[str, Any] | None:
        """Extract and validate session from request headers (Cookie or Authorization)."""
        # Check Authorization header: Bearer <session_id>
        auth = headers.get("authorization", "") or headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            session_id = auth[7:].strip()
            return self.validate_session(session_id)

        # Check Cookie header: session_id=<value>
        cookie = headers.get("cookie", "") or headers.get("Cookie", "")
        if cookie:
            for part in cookie.split(";"):
                part = part.strip()
                if part.startswith("session_id="):
                    session_id = part[11:]
                    return self.validate_session(session_id)

        return None

    # --- WebAuthn/FIDO2 Authentication Endpoints ---

    def webauthn_register_begin(
        self, username: str, display_name: str | None = None
    ) -> dict[str, Any]:
        """Begin WebAuthn credential registration."""
        if not self._webauthn_enabled or self._webauthn_manager is None:
            raise ValueError("WebAuthn is not enabled")
        options, state = self._webauthn_manager.start_registration(
            username, display_name or username
        )
        # Convert options to dict for JSON serialization
        options_dict = (
            dataclasses.asdict(options) if dataclasses.is_dataclass(options) else options.__dict__
        )
        state_dict = {
            "challenge": state.challenge,
            "user_id": state.user_id,
            "username": state.username,
        }
        return {
            "options": options_dict,
            "state": state_dict,
        }

    def webauthn_register_complete(
        self,
        username: str,
        credential: dict[str, Any],
        state: dict[str, Any],
    ) -> dict[str, Any]:
        """Complete WebAuthn credential registration."""
        if not self._webauthn_enabled or self._webauthn_manager is None:
            raise ValueError("WebAuthn is not enabled")
        from webauthn.helpers.structs import RegistrationCredential

        cred = RegistrationCredential(**credential)
        credential_obj = self._webauthn_manager.complete_registration(state["challenge"], cred)
        return {
            "credential_id": credential_obj.credential_id,
            "nickname": credential_obj.nickname,
        }

    def webauthn_authenticate_begin(self, username: str) -> dict[str, Any]:
        """Begin WebAuthn authentication."""
        if not self._webauthn_enabled or self._webauthn_manager is None:
            raise ValueError("WebAuthn is not enabled")
        options, state = self._webauthn_manager.start_authentication(username=username)
        options_dict = (
            dataclasses.asdict(options) if dataclasses.is_dataclass(options) else options.__dict__
        )
        state_dict = {
            "challenge": state.challenge,
            "user_id": state.user_id,
            "allowed_credential_ids": state.allowed_credential_ids,
        }
        return {
            "options": options_dict,
            "state": state_dict,
        }

    def webauthn_authenticate_complete(
        self,
        username: str,
        credential: dict[str, Any],
        state: dict[str, Any],
    ) -> dict[str, Any]:
        """Complete WebAuthn authentication."""
        if not self._webauthn_enabled or self._webauthn_manager is None:
            raise ValueError("WebAuthn is not enabled")
        from webauthn.helpers.structs import AuthenticationCredential

        cred = AuthenticationCredential(**credential)
        user, verified_credential = self._webauthn_manager.complete_authentication(
            state["challenge"], cred
        )
        principal = principal_from_webauthn_user(user, verified_credential)
        return {
            "principal": {
                "id": principal.id,
                "source": principal.source,
                "metadata": principal.metadata,
            },
            "credential_id": verified_credential.credential_id,
        }

    def webauthn_credentials(self, username: str) -> list[dict[str, Any]]:
        """List WebAuthn credentials for a user."""
        if not self._webauthn_enabled or self._webauthn_manager is None:
            raise ValueError("WebAuthn is not enabled")
        user = self._webauthn_manager.get_user_by_username(username)
        if user is None:
            return []
        creds = self._webauthn_manager.list_credentials(user.user_id)
        result = []
        for cred in creds:
            created = datetime.fromtimestamp(cred.created_at).isoformat()

            last_used = None
            if cred.last_used_at is not None:
                last_used = datetime.fromtimestamp(cred.last_used_at).isoformat()

            result.append(
                {
                    "credential_id": cred.credential_id,
                    "nickname": cred.nickname,
                    "created_at": created,
                    "last_used": last_used,
                    "sign_count": cred.sign_count,
                    "aaguid": cred.aaguid,
                    "backup_eligible": cred.backup_eligible,
                    "backup_state": cred.backup_state,
                }
            )
        return result

    def webauthn_delete_credential(self, username: str, credential_id: str) -> dict[str, Any]:
        """Delete a WebAuthn credential."""
        if not self._webauthn_enabled or self._webauthn_manager is None:
            raise ValueError("WebAuthn is not enabled")
        user = self._webauthn_manager.get_user_by_username(username)
        if user is None:
            raise ValueError("User not found")
        self._webauthn_manager.remove_credential(user.user_id, credential_id)
        return {"deleted": True, "credential_id": credential_id}

    # --- v1.0.0 feature endpoints ---

    def list_agents(self) -> list[dict[str, Any]]:
        # Durable storage-backed (Milestone 2).  Maps service records to the
        # existing v1.0.0 agent response shape so API contracts are preserved.
        records = self.services.agents.list_agents()
        return [
            {
                "agent_id": r["id"],
                "name": r["name"],
                "framework": r.get("agent_type", "generic_http"),
                "status": r.get("status", "registered"),
                "capabilities": r.get("config", {}).get("capabilities", []),
                "registered_at": r["created_at"],
                "project_id": r.get("project_id"),
            }
            for r in records
        ]

    def register_agent(
        self, data: dict[str, Any], principal: Principal | None = None
    ) -> dict[str, Any]:
        # Durable storage-backed (Milestone 2).  Accepts the existing v1.0.0
        # request fields and maps them onto the service layer.
        name = data.get("name", "")
        agent_type = data.get("framework", "generic_http")
        config: dict[str, Any] = {}
        if data.get("capabilities"):
            config["capabilities"] = data["capabilities"]
        project_id = data.get("project_id")
        # The authenticated principal is recorded as the agent owner.  This is
        # the only principal-to-agent relationship the repository establishes;
        # callers cannot supply an owner or actor in the request body.
        owner_id = principal.id if principal is not None else None
        agent = self.services.agents.create_agent(
            name=name,
            agent_type=agent_type,
            config=config,
            project_id=project_id,
            owner_id=owner_id,
        )
        return {
            "agent_id": agent["id"],
            "name": agent["name"],
            "framework": agent.get("agent_type", "generic_http"),
            "status": agent.get("status", "registered"),
            "capabilities": agent.get("config", {}).get("capabilities", []),
            "registered_at": agent["created_at"],
            "project_id": agent.get("project_id"),
        }

    def list_context_packages(self) -> list[dict[str, Any]]:
        return list(self._context_packages)

    def create_context_package(self, data: dict[str, Any]) -> dict[str, Any]:
        pkg = {
            "package_id": f"ctx-{len(self._context_packages) + 1}",
            "source": data.get("source", ""),
            "source_type": data.get("source_type", "text"),
            "content": data.get("content", {}),
            "created_at": datetime.now(UTC).isoformat(),
        }
        self._context_packages.append(pkg)
        return pkg

    def list_context_transfers(self) -> list[dict[str, Any]]:
        return list(self._context_transfers)

    def list_context_archives(self) -> list[dict[str, Any]]:
        return list(self._context_archives)

    def list_transformations(self) -> list[dict[str, Any]]:
        return list(self._transformations)

    def create_context_transfer(self, data: dict[str, Any]) -> dict[str, Any]:
        tr = {
            "transfer_id": f"tr-{len(self._context_transfers) + 1}",
            "source_agent": data.get("source_agent", ""),
            "destination_agent": data.get("destination_agent", ""),
            "status": "created",
            "created_at": datetime.now(UTC).isoformat(),
        }
        self._context_transfers.append(tr)
        return tr

    def list_workflows(self) -> list[dict[str, Any]]:
        # Durable storage-backed (Milestone 2).  Maps service records to the
        # existing v1.0.0 workflow response shape so API contracts are preserved.
        records = self.services.workflows.list_workflows()
        return [
            {
                "workflow_id": r["id"],
                "name": r["name"],
                "status": r.get("status", "draft"),
                "tasks": r.get("steps", []),
                "created_at": r["created_at"],
                "project_id": r.get("project_id"),
            }
            for r in records
        ]

    def create_workflow(self, data: dict[str, Any]) -> dict[str, Any]:
        # Durable storage-backed (Milestone 2).  Accepts the existing v1.0.0
        # request fields and maps them onto the service layer.
        name = data.get("name", "")
        steps = data.get("tasks", [])
        project_id = data.get("project_id")
        workflow = self.services.workflows.create_workflow(
            name=name,
            steps=steps,
            project_id=project_id,
        )
        return {
            "workflow_id": workflow["id"],
            "name": workflow["name"],
            "status": workflow.get("status", "draft"),
            "tasks": workflow.get("steps", []),
            "created_at": workflow["created_at"],
            "project_id": workflow.get("project_id"),
        }

    def list_integrations(self) -> list[dict[str, Any]]:
        """List all registered integrations using the integration registry.

        Returns a list of integration descriptor serializations, including
        enabled state and declared capabilities.
        """
        import dataclasses as _dc

        return [_dc.asdict(d) for d in self._integration_registry.list_all()]

    def register_integration(self, data: dict[str, Any]) -> dict[str, Any]:
        """Register a new integration via the integration registry."""
        import dataclasses as _dc

        int_id = data.get("integration_id") or f"int-{len(self._integration_registry) + 1}"
        descriptor = IntegrationDescriptor(
            integration_id=int_id,
            name=data.get("name", ""),
            version=data.get("version", "1.0.0"),
            integration_type=data.get("type", "custom"),
            capabilities=data.get("capabilities", []),
            permissions=data.get("permissions", []),
            auth_scheme=data.get("auth_scheme", "none"),
            supported_operations=data.get("supported_operations", []),
            config_schema=data.get("config_schema", {}),
            enabled=True,
        )
        self._integration_registry.register(descriptor)
        return _dc.asdict(descriptor)

    def get_integration(self, integration_id: str) -> dict[str, Any]:
        """Return a single integration's descriptor by id.

        Raises NotFoundError if the integration is unknown.
        """
        import dataclasses as _dc

        descriptor = self._integration_registry.get(integration_id)
        if descriptor is None:
            raise NotFoundError(f"integration not found: {integration_id}")
        return _dc.asdict(descriptor)

    def get_integration_capabilities(self, integration_id: str) -> list[str]:
        """Return the declared capabilities for an integration by id.

        Raises NotFoundError if the integration is unknown.
        """
        descriptor = self._integration_registry.get(integration_id)
        if descriptor is None:
            raise NotFoundError(f"integration not found: {integration_id}")
        return list(descriptor.capabilities)

    def enable_integration(self, integration_id: str) -> dict[str, Any]:
        """Enable an integration by id.  Raises NotFoundError if unknown."""
        import dataclasses as _dc

        descriptor = self._integration_registry.get(integration_id)
        if descriptor is None:
            raise NotFoundError(f"integration not found: {integration_id}")
        descriptor.enabled = True
        return _dc.asdict(descriptor)

    def disable_integration(self, integration_id: str) -> dict[str, Any]:
        """Disable an integration by id.  Raises NotFoundError if unknown."""
        import dataclasses as _dc

        descriptor = self._integration_registry.get(integration_id)
        if descriptor is None:
            raise NotFoundError(f"integration not found: {integration_id}")
        descriptor.enabled = False
        return _dc.asdict(descriptor)

    def integration_health(self) -> dict[str, Any]:
        """Return health status for all registered integrations.

        Delegates to HealthService.check_all(), which audits every check.
        No credential values are ever included in the response.
        """
        report = self._health_service.check_all()
        return report.summary()

    def list_connectors(self) -> list[dict[str, Any]]:
        """List all registered connectors with descriptors and current health.

        Content-free response — no credential values, secrets, or sensitive
        parameters are ever included.
        """
        out: list[dict[str, Any]] = []
        for adapter in self._connector_registry.all():
            connector_id = adapter.connector_id
            descriptor = self._connector_registry.descriptor(connector_id)
            health = self._connector_registry.health(connector_id)
            entry = descriptor.model_dump() if descriptor is not None else {}
            entry["health"] = health.model_dump() if health is not None else None
            out.append(entry)
        return out

    def register_connector(self, data: dict[str, Any]) -> dict[str, Any]:
        """Register a new connector at runtime (credential_ref-only, no raw secrets)."""
        connector_id = data.get("connector_id") or data.get("id")
        connector_type = data.get("type", "").lower()
        if not connector_id or not connector_type:
            raise ValueError("connector_id and type are required")
        try:
            adapter = self._build_connector_adapter(connector_type, connector_id, data)
            self._connector_registry.register(adapter)
            descriptor = self._connector_registry.descriptor(connector_id)
            health = self._connector_registry.health(connector_id)
            return {
                "connector_id": connector_id,
                "type": connector_type,
                "descriptor": descriptor.model_dump() if descriptor is not None else {},
                "health": health.model_dump() if health is not None else None,
            }
        except DuplicateConnectorError as exc:
            raise ValueError(str(exc)) from exc

    def connector_health(self, connector_id: str) -> dict[str, Any]:
        """Return current health for a connector (never throws on unreachable)."""
        health = self._connector_registry.health(connector_id)
        if health is None:
            raise NotFoundError(f"connector not found: {connector_id}")
        return health.model_dump()

    def invoke_connector(self, connector_id: str, data: dict[str, Any]) -> dict[str, Any]:
        """Invoke a connector capability.

        Body: {"capability": "<name>", "input": {...}}
        Returns ConnectorCallResult as a dict.  No credential values are echoed back.
        """
        adapter = self._connector_registry.get(connector_id)
        if adapter is None:
            raise NotFoundError(f"connector not found: {connector_id}")
        capability = data.get("capability", "")
        input_data = data.get("input", {})
        result = adapter.invoke(capability, input_data)
        return result.model_dump()

    def credential_metadata(self, reference: str) -> dict[str, Any]:
        """Return metadata for a credential without exposing its secret value.

        Returns keys: purpose, created_at, rotated_at, last_used_at.
        Raises NotFoundError if the reference is unknown.
        """
        try:
            return self._credential_manager.get_credential_metadata(reference)
        except CredentialNotManagedError as exc:
            raise NotFoundError(str(exc)) from exc

    def list_permissions(self) -> list[dict[str, Any]]:
        return list(self._permissions)

    def list_notifications(self) -> list[dict[str, Any]]:
        return list(self._notifications)

    def list_workspaces(self) -> list[dict[str, Any]]:
        return list(self._workspaces)

    # --- Milestone 2: durable storage endpoints ---

    def list_projects(self) -> list[dict[str, Any]]:
        return self.services.projects.list_projects()

    def create_project(self, data: dict[str, Any]) -> dict[str, Any]:
        name = data.get("name", "")
        description = data.get("description", "")
        # Enforce project quota
        current = self.services.projects.count_projects()
        enforce_tenant_quota(self.services, "projects", current, 1)
        return self.services.projects.create_project(name, description)

    def get_project(self, project_id: str) -> dict[str, Any]:
        return self.services.projects.get_project(project_id)

    def delete_project(self, project_id: str) -> None:
        self.services.projects.delete_project(project_id)

    # --- Tenant endpoints (Phase 1: multi-tenant) ---

    def list_tenants(self) -> list[dict[str, Any]]:
        return self.services.tenants.list_tenants()

    def get_tenant(self, tenant_id: str) -> dict[str, Any]:
        return self.services.tenants.get_tenant(tenant_id)

    def create_tenant(self, data: dict[str, Any]) -> dict[str, Any]:
        slug = data.get("slug", "")
        name = data.get("name", "")
        plan = data.get("plan", "free")
        idp_data = data.get("identity_provider")
        idp = None
        if idp_data:
            from modelbridge.persistence.tenant import IdentityProvider

            # Check if it's a pre-configured provider type
            provider_type = idp_data.get("provider_type")
            if provider_type == "google":
                idp = IdentityProvider.google(
                    client_id=idp_data.get("client_id", ""),
                    client_secret=idp_data.get("client_secret", ""),
                )
            elif provider_type == "microsoft":
                idp = IdentityProvider.microsoft(
                    client_id=idp_data.get("client_id", ""),
                    client_secret=idp_data.get("client_secret", ""),
                    tenant_id=idp_data.get("tenant_id", "common"),
                )
            else:
                idp = IdentityProvider.from_dict(idp_data)
        return self.services.tenants.create_tenant(slug, name, plan, idp)

    def list_executions(self, workflow_id: str | None = None) -> list[dict[str, Any]]:
        return self.services.executions.list_executions(workflow_id)

    def create_execution(self, data: dict[str, Any]) -> dict[str, Any]:
        workflow_id = data.get("workflow_id", "")
        input_data = data.get("input_data")
        return self.services.executions.create_execution(workflow_id, input_data)

    def transition_execution(self, execution_id: str, data: dict[str, Any]) -> dict[str, Any]:
        new_status = data.get("status", "")
        output = data.get("output")
        error = data.get("error")
        return self.services.executions.transition_execution(
            execution_id, new_status, output=output, error=error
        )

    def pause_execution(self, execution_id: str) -> dict[str, Any]:
        return self.services.executions.pause_execution(execution_id)

    def resume_execution(self, execution_id: str) -> dict[str, Any]:
        return self.services.executions.resume_execution(execution_id)

    def cancel_execution(self, execution_id: str) -> dict[str, Any]:
        return self.services.executions.cancel_execution(execution_id)

    def agent_heartbeat(self, agent_id: str, data: dict[str, Any]) -> dict[str, Any]:
        """Record an agent heartbeat, updating last_seen and health status."""
        status = data.get("status", "healthy")
        return self.services.agents.heartbeat(agent_id, status)

    def log_audit(self, data: dict[str, Any]) -> dict[str, Any]:
        action = data.get("action", "")
        actor = data.get("actor")
        target_type = data.get("target_type")
        target_id = data.get("target_id")
        metadata = data.get("metadata")
        return self.services.audits.log(
            action, actor=actor, target_type=target_type, target_id=target_id, metadata=metadata
        )

    def list_audits(
        self,
        action: str | None = None,
        target_type: str | None = None,
    ) -> list[dict[str, Any]]:
        return self.services.audits.list_audits(action=action, target_type=target_type)

    def execute_capability(
        self, data: dict[str, Any], principal: Principal | None = None
    ) -> dict[str, Any]:
        """Execute a capability through the capability execution gateway.

        The authenticated principal is resolved from request context -- never
        from the request body -- and propagated as ``actor``.  The caller may
        not spoof a principal through the request JSON.

        Before delegating to the gateway, the agent/project authorization
        boundary is checked: the agent must exist, be owned by the
        authenticated principal, and (when a project is requested) belong to
        that project.  Missing or unrecognized ownership is documented, not
        auto-granted -- the gateway will refuse execution without weakening
        security.

        Spoofed request-body ``actor``/``agent_id``/``project_id`` values are
        never used as identity; they only serve as the requested target to be
        verified against the authenticated principal.
        """
        capability_name = data.get("capability", "")
        input_data = data.get("input")
        project_id = data.get("project_id")
        agent_id = data.get("agent_id")
        actor = principal.id if principal is not None else None

        # Verify the principal may act for the requested agent within the
        # requested project.  No owner_id / principal-to-agent relationship
        # exists on legacy agents (created before Milestone 3.1), so such
        # agents cannot be verified and execution is refused rather than
        # granting access by default.
        if actor is None:
            refusal = OperationResult(
                operation_type=OperationType.CAPABILITY_EXECUTE,
                outcome=OperationOutcome.REFUSED,
                phase_reached=OperationPhase.INSPECT,
                message=("authenticated actor is required"),
                started_at=datetime.now(UTC),
                diagnostics=("authenticated actor is required",),
            )
            self._audit_execution_attempt(
                capability=capability_name,
                actor=actor,
                project_id=project_id,
                agent_id=agent_id,
                authorization_outcome="refused_before_auth",
                execution_outcome=OperationOutcome.REFUSED.value,
                diagnostics=refusal.diagnostics,
            )
            return refusal.model_dump(mode="json")
        if actor is not None and agent_id is not None:
            agent = self.services.repos.agents.find_agent_by_owner_and_project(
                agent_id=agent_id, owner_id=actor, project_id=project_id
            )
            if agent is None:
                refusal = OperationResult(
                    operation_type=OperationType.CAPABILITY_EXECUTE,
                    outcome=OperationOutcome.REFUSED,
                    phase_reached=OperationPhase.INSPECT,
                    message=("agent not found or not authorized for the authenticated principal"),
                    started_at=datetime.now(UTC),
                    diagnostics=(
                        f"agent_id={agent_id!r}, project_id={project_id!r}, actor={actor!r}",
                    ),
                )
                self._audit_execution_attempt(
                    capability=capability_name,
                    actor=actor,
                    project_id=project_id,
                    agent_id=agent_id,
                    authorization_outcome=OperationOutcome.REFUSED.value,
                    execution_outcome=OperationOutcome.REFUSED.value,
                    diagnostics=refusal.diagnostics,
                )
                return refusal.model_dump(mode="json")

        result = self.capability_gateway.execute_capability(
            capability_name,
            input_data,
            actor=actor,
            project_id=project_id,
            agent_id=agent_id,
        )
        return result.model_dump(mode="json")

    def _audit_execution_attempt(
        self,
        *,
        capability: str,
        actor: str | None,
        project_id: str | None,
        agent_id: str | None,
        authorization_outcome: str,
        execution_outcome: str,
        diagnostics: str | tuple[str, ...] | None = None,
    ) -> None:
        """Append-only audit record for a capability execution attempt.

        Mirrors the gateway's audit conventions: the authenticated principal
        (never a caller-supplied actor) is recorded as the identity of
        record.  No credentials can reach this record -- ``authenticate``
        hashes bearer tokens before a principal is created, so the server
        layer never sees a raw token.  Used for refusals decided at the API
        layer before the gateway is reached; the gateway audits the attempts
        it executes, so every attempt is recorded exactly once.
        """
        metadata: dict[str, str] = {
            "capability": capability,
            "operation": "capability.execute",
            "authorization_outcome": authorization_outcome,
            "execution_outcome": execution_outcome,
            "project_id": project_id or "",
            "agent_id": agent_id or "",
        }
        if diagnostics:
            metadata["diagnostics"] = (
                " ".join(diagnostics) if isinstance(diagnostics, tuple) else diagnostics
            )
        self.services.audits.log(
            action="capability.execute",
            actor=actor or "unauthenticated",
            target_type="capability",
            target_id=capability,
            metadata=metadata,
        )

    def verify_storage_integrity(self) -> dict[str, Any]:
        return self.services.verify_integrity()

    def storage_doctor_check(self) -> dict[str, Any]:
        return self.services.doctor_check()

    def _check_billing_entitlement(
        self, path: str, tenant_plan: str | None, principal: Principal | None = None
    ) -> tuple[bool, str | None]:
        """Check if the tenant's plan allows access to the requested endpoint.

        Args:
            path: The API path being accessed.
            tenant_plan: The tenant's subscription plan.
            principal: The authenticated principal (for loopback detection).

        Returns:
            Tuple of (allowed, error_message). If allowed is False, error_message contains the reason.
        """
        # Skip billing enforcement for local/loopback development
        if principal and principal.source == "loopback":
            return True, None

        # Map API paths to required features.
        # Includes both /api/... and /v1/... (OpenAI-compatible) paths so that
        # billing enforcement cannot be bypassed by using an alternate prefix.
        feature_map: dict[str, str] = {
            "/api/integrations": "integrations",
            "/api/connectors": "integrations",
            "/v1/integrations": "integrations",
            "/v1/connectors": "integrations",
            "/api/workflows": "entitlement_engine",
            "/api/executions": "entitlement_engine",
            "/v1/workflows": "entitlement_engine",
            "/v1/executions": "entitlement_engine",
            "/api/chat/completions": "api_access",
            "/api/models": "api_access",
            "/v1/chat/completions": "api_access",
            "/v1/models": "api_access",
            "/models": "api_access",
            "/api/tenants": "api_access",
            "/api/teams": "team_management",
            "/v1/teams": "team_management",
            "/api/analytics": "advanced_analytics",
            "/v1/analytics": "advanced_analytics",
            "/api/billing": "entitlement_engine",
            "/api/marketplace": "entitlement_engine",
            "/v1/billing": "entitlement_engine",
            "/v1/marketplace": "entitlement_engine",
        }

        # Find the matching feature for this path
        required_feature = None
        for prefix, feature in feature_map.items():
            if path.startswith(prefix):
                required_feature = feature
                break

        # No feature requirement = no billing restriction
        if required_feature is None:
            return True, None

        # Check if the plan has the required feature
        if can_use_feature(tenant_plan, required_feature):
            return True, None

        return (
            False,
            f"Feature '{required_feature}' requires a higher subscription plan (current: {plan_tier(tenant_plan).__str__()})",
        )


class _APIServer(ThreadingHTTPServer):
    """HTTP server carrying the API instance the handler serves."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler: type[BaseHTTPRequestHandler],
        api: LocalAPIServer,
    ) -> None:
        self.api = api
        super().__init__(server_address, handler)


class _APIRequestHandler(BaseHTTPRequestHandler):
    """Thin HTTP surface over :class:`LocalAPIServer`."""

    server: _APIServer

    def __init__(self, request: Any, client_address: Any, server: Any) -> None:
        # Request-scoped principal, resolved in do_GET/do_POST before routing.
        # No global mutable principal state is used.
        self._principal: Principal | None = None
        super().__init__(request, client_address, server)

    def _get_client_cert_header(self) -> str | None:
        """Extract client certificate info from SSL socket for mTLS authentication.

        Returns a string representation of the client certificate suitable for
        the authenticate method to parse, or None if no certificate is present.
        """
        with contextlib.suppress(Exception):
            cert = self.request.getpeercert()
            if cert:
                # Format as a string similar to what OpenSSL returns
                # subject=((('commonName', 'client-id'),),)
                subject_parts = []
                for component in cert.get("subject", []):
                    for key, value in component:
                        subject_parts.append(f"{key}={value}")
                subject_str = "/".join(subject_parts)

                issuer_parts = []
                for component in cert.get("issuer", []):
                    for key, value in component:
                        issuer_parts.append(f"{key}={value}")
                issuer_str = "/".join(issuer_parts)

                return f"subject={subject_str}; issuer={issuer_str}"
        return None

    def log_message(self, format: str, *args: object) -> None:
        LOGGER.debug("api %s - %s", self.address_string(), format % args)

    def _check_rate_limit(self, principal: Principal) -> bool:
        """Check rate limit for the principal. Returns True if allowed, False if limited."""
        allowed, _remaining, retry_after = self.server.api._rate_limiter.check_and_consume(
            principal
        )
        if not allowed:
            self._send_json(
                HTTPStatus.TOO_MANY_REQUESTS,
                {
                    "error": "Rate limit exceeded",
                    "retry_after_seconds": round(retry_after, 1),
                },
                headers={"Retry-After": str(int(retry_after) + 1)},
            )
            return False
        return True

    def _check_public_auth_rate_limit(self) -> bool:
        """Limit unauthenticated signup/login attempts by peer address."""
        peer = str(self.client_address[0]) if self.client_address else "unknown"
        principal = Principal(id=f"auth-ip:{peer}", source="auth-ip")
        allowed, _remaining, retry_after = (
            self.server.api._public_auth_rate_limiter.check_and_consume(principal)
        )
        if not allowed:
            self._send_json(
                HTTPStatus.TOO_MANY_REQUESTS,
                {"error": "too many authentication attempts; try again later"},
                headers={"Retry-After": str(max(1, int(retry_after + 0.999)))},
            )
            return False
        return True

    def _verify_request_signature(self, body: bytes) -> tuple[bool, str | None]:
        """Verify request signature if signing is required.

        Returns (is_valid, error_message).
        """
        api = self.server.api
        if not api._require_request_signing or api._request_signer is None:
            return True, None

        # Only verify for remote (non-loopback) requests
        if api.host in _LOOPBACK_HOSTS:
            return True, None

        # Convert headers to dict
        headers = dict(self.headers)

        # Get request details
        method = self.command
        parsed = urlsplit(self.path)
        path = parsed.path
        query = parsed.query

        is_valid, error = api._request_signer.verify_request(
            method=method,
            path=path,
            query=query,
            headers=headers,
            body=body,
        )
        return is_valid, error

    def _handle_dashboard_v1(self, method: str) -> bool:
        """Dispatch ``/api/v1`` requests.  Returns True when handled."""

        from urllib.parse import parse_qs, urlsplit

        api = self.server.api
        parsed = urlsplit(self.path)
        path = parsed.path
        if path != "/api/v1" and not path.startswith("/api/v1/"):
            return False

        body_bytes = self._read_body()
        is_valid, _error = self._verify_request_signature(body_bytes)
        if not is_valid:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {
                    "error": {
                        "code": "INVALID_SIGNATURE",
                        "message": "Invalid request signature",
                        "request_id": self.headers.get("X-Request-ID"),
                        "details": {},
                    }
                },
            )
            return True

        public = path in ("/api/v1/health", "/api/v1/openapi.json")
        account: Any = None
        principal: Principal | None
        if public:
            principal = Principal(id="public", source="loopback")
        else:
            principal, _error = api.authenticate(self._get_auth_headers())
            if principal is None:
                self._send_json(
                    HTTPStatus.UNAUTHORIZED,
                    {
                        "error": {
                            "code": "UNAUTHENTICATED",
                            "message": "Authentication required for remote API access",
                            "request_id": self.headers.get("X-Request-ID"),
                            "details": {},
                        }
                    },
                )
                return True
            allowed, _remaining, retry_after = api._rate_limiter.check_and_consume(principal)
            if not allowed:
                api._record_request(path, success=False)
                self._send_json(
                    HTTPStatus.TOO_MANY_REQUESTS,
                    {
                        "error": {
                            "code": "RATE_LIMITED",
                            "message": "Rate limit exceeded",
                            "request_id": self.headers.get("X-Request-ID"),
                            "details": {"retry_after_seconds": round(retry_after, 1)},
                        }
                    },
                    headers={"Retry-After": str(int(retry_after) + 1)},
                )
                return True
            self._principal = principal
            auth_headers = self._get_auth_headers()
            authorization = str(auth_headers.get("Authorization", ""))
            scheme, _, token = authorization.partition(" ")
            if scheme.lower() == "bearer" and token:
                account = api._auth_service.validate_session(token)

        body: Any = None
        if body_bytes:
            try:
                body = json.loads(body_bytes)
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {
                        "error": {
                            "code": "INVALID_JSON",
                            "message": "Request body must be valid JSON",
                            "request_id": self.headers.get("X-Request-ID"),
                            "details": {},
                        }
                    },
                )
                return True

        from modelbridge.dashboard_api import ApiRequest

        request = ApiRequest(
            method=method,
            path=path,
            principal=principal,
            headers=dict(self.headers.items()),
            query=parse_qs(parsed.query, keep_blank_values=True),
            body=body,
            account=account,
            tenant_id=TenantContext.get_tenant_id(),
        )
        response = api.dashboard_router.dispatch(request)
        api._record_request(path, success=response.status_code < 500)
        self._send_json(HTTPStatus(response.status_code), response.body, headers=response.headers)
        return True

    def _check_endpoint_authorization(
        self, path: str, principal: Principal
    ) -> tuple[bool, str | None]:
        """RBAC check: map endpoint path to an authorization action and scopes.

        Returns (allowed, error_message). If denied, error explains why.

        Fail-closed: Permission.ASK (requires explicit approval) and
        Permission.DENY both result in rejection.  Scope checks are performed
        against the principal's own scopes, not the endpoint's required
        scopes -- the endpoint declares which scopes it needs, and the
        principal must hold them all.
        """
        api = self.server.api
        action, required_scopes = self._path_to_authz(path)

        request = AuthorizationRequest(
            action=action,
            scopes=set(principal.scopes),
            caller="api",
            context={"path": path, "principal_id": principal.id},
        )

        decision = api._authorization_engine.check_authorization(request)
        if decision in (Permission.DENY, Permission.ASK):
            return False, f"Action '{action}' is not authorized"
        # ALLOW from policy: still verify the principal holds every required
        # scope.  Default-allow policy entries with no required scopes pass.
        if required_scopes and not required_scopes.issubset(principal.scopes):
            return False, (
                f"Action '{action}' requires scopes {', '.join(s.value for s in required_scopes)}"
            )
        return True, None

    @staticmethod
    def _path_to_authz(path: str) -> tuple[str, set[Scope]]:
        """Map an API path to an (action, required scopes) pair."""
        if path in (
            "/auth/webauthn/register/begin",
            "/auth/webauthn/register/complete",
            "/auth/webauthn/credentials",
            "/auth/webauthn/credentials/delete",
        ):
            return "api.credential", {Scope.CREDENTIAL}
        if path == "/auth/oidc/logout":
            return "api.write", {Scope.WRITE}
        if path == "/auth/oidc/session":
            return "api.read", {Scope.READ}
        if path.startswith("/api/integrations/") and (
            path.endswith("/enable") or path.endswith("/disable")
        ):
            return "api.credential", {Scope.CREDENTIAL}
        if path.startswith("/api/executions/") and path.endswith(
            ("/transition", "/pause", "/resume")
        ):
            return "api.write", {Scope.WRITE}
        if path.startswith("/api/agent/") and "/permissions" in path:
            return "api.admin", {Scope.ADMIN}
        if path.startswith("/api/agent/") and "/register" in path:
            return "api.execute", {Scope.EXECUTE}
        if path.startswith("/api/projects/"):
            return "api.write", {Scope.WRITE}
        if path.startswith("/api/"):
            return "api.write", {Scope.WRITE}
        # v1 OpenAI-compatible and other read paths
        return "api.read", {Scope.READ}

    _cached_body: bytes | None = None

    def _read_body(self) -> bytes:
        """Read request body with size limit. Caches result for reuse."""
        if self._cached_body is not None:
            return self._cached_body

        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > _MAX_REQUEST_BYTES:
            self._cached_body = b""
            return self._cached_body
        self._cached_body = self.rfile.read(length)
        return self._cached_body

    def _get_auth_headers(self) -> dict[str, str]:
        """Get headers for authentication, including client certificate if available."""
        # Drop any client-supplied X-Client-Cert header: only the value read
        # from the actual TLS socket may assert a client certificate identity.
        headers = {
            key: value for key, value in self.headers.items() if str(key).lower() != "x-client-cert"
        }
        if self.server.api._mtls_config.enabled:
            client_cert = self._get_client_cert_header()
            if client_cert:
                headers["X-Client-Cert"] = client_cert
        return headers

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_cors_headers()
        self.send_header("Allow", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
        self.end_headers()

    def do_DELETE(self) -> None:
        path = urlsplit(self.path).path
        api = self.server.api

        # Route /api/v1 requests to the versioned dashboard API
        if self._handle_dashboard_v1("DELETE"):
            return

        # Resolve tenant context
        headers = dict(self.headers)
        host = headers.get("host")
        if api.tenant_middleware:
            tenant = api.tenant_middleware.resolve_tenant(headers, host)
            if tenant:
                TenantContext.set_tenant(tenant)
            else:
                TenantContext.clear()

        principal, error = api.authenticate(
            self._get_auth_headers(), client_address=self.client_address[0]
        )
        if principal is None:
            TenantContext.clear()
            self._send_json(
                HTTPStatus.UNAUTHORIZED,
                {"error": error or "Authentication required for remote API access"},
            )
            return
        if not self._check_rate_limit(principal):
            TenantContext.clear()
            return
        self._principal = principal
        # --- RBAC authorization check (after authentication, before routing) ---
        authorized, error = self._check_endpoint_authorization(path, principal)
        if not authorized:
            TenantContext.clear()
            api._record_request(path, success=False)
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"error": error or "Action not authorized"},
            )
            return
        # --- Billing entitlement check (after RBAC, before routing) ---
        tenant = TenantContext.get_tenant()
        if tenant:
            allowed, error = api._check_billing_entitlement(path, tenant.plan, principal)
            if not allowed:
                TenantContext.clear()
                api._record_request(path, success=False)
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"error": f"Billing: {error}"},
                )
                return
        if path.startswith("/api/projects/"):
            project_id = path[len("/api/projects/") :]
            api._record_request("/api/projects/<id>")
            try:
                api.delete_project(project_id)
                self._send_json(HTTPStatus.OK, {"deleted": True, "project_id": project_id})
            except NotFoundError:
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"error": "project not found", "project_id": project_id},
                )
            TenantContext.clear()
            return
        if path.startswith("/api/executions/"):
            execution_id = path[len("/api/executions/") :]
            api._record_request("/api/executions/<id>")
            try:
                api.cancel_execution(execution_id)
                self._send_json(
                    HTTPStatus.OK,
                    {"deleted": True, "execution_id": execution_id, "status": "cancelled"},
                )
            except NotFoundError:
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"error": "execution not found", "execution_id": execution_id},
                )
            except InvalidTransitionError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            TenantContext.clear()
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found", "path": path})
        TenantContext.clear()

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        api = self.server.api

        # Route /api/v1 requests to the versioned dashboard API
        if self._handle_dashboard_v1("GET"):
            return

        # Resolve tenant context
        headers = dict(self.headers)
        host = headers.get("host")
        if api.tenant_middleware:
            tenant = api.tenant_middleware.resolve_tenant(headers, host)
            if tenant:
                TenantContext.set_tenant(tenant)
            else:
                TenantContext.clear()

        # Read body (empty for GET but needed for signature verification)
        body = self._read_body()

        # Verify request signature if required
        is_valid, error = self._verify_request_signature(body)
        if not is_valid:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {
                    "error": {
                        "code": "INVALID_SIGNATURE",
                        "message": "Invalid request signature",
                        "request_id": None,
                        "details": {},
                    }
                },
            )
            return

        # --- Public endpoints (no authentication required) ---
        if path in ("/health", "/healthz"):
            api._record_request("/health")
            self._send_json(HTTPStatus.OK, {"status": "ok"})
            return
        # --- OIDC Authentication Endpoints (public) ---
        if path == "/auth/oidc/authorize":
            query = dict(
                part.split("=", 1) for part in urlsplit(self.path).query.split("&") if "=" in part
            )
            from urllib.parse import unquote

            redirect_uri = unquote(query.get("redirect_uri", "")) or None
            try:
                result = api.oidc_authorize(redirect_uri=redirect_uri)
                self._send_json(HTTPStatus.OK, result)
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        # --- Per-Tenant OIDC Authentication (Multi-Tenant) ---
        if path == "/auth/oidc/login":
            query = dict(
                part.split("=", 1) for part in urlsplit(self.path).query.split("&") if "=" in part
            )
            from urllib.parse import unquote

            tenant_id = unquote(query.get("tenant_id", ""))
            redirect_uri = unquote(query.get("redirect_uri", "")) or None
            if not tenant_id:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "tenant_id required"})
                return
            try:
                result = api.oidc_login(tenant_id=tenant_id, redirect_uri=redirect_uri)
                self._send_json(HTTPStatus.OK, result)
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        if path == "/auth/oidc/providers":
            try:
                providers = api.oidc_providers()
                self._send_json(HTTPStatus.OK, {"providers": providers})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        if path == "/auth/oidc/jwks":
            try:
                self._send_json(HTTPStatus.OK, api.oidc_jwks())
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        if path == "/auth/oidc/.well-known/openid-configuration":
            try:
                self._send_json(HTTPStatus.OK, api.oidc_well_known())
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        # --- WebAuthn/FIDO2 Authentication Endpoints (public) ---
        # Starting an assertion ceremony is a login operation and must be
        # reachable before a principal exists.  Mutating ceremony completion
        # and credential management require authentication (handled below).
        if path == "/auth/webauthn/authenticate/begin":
            query = dict(
                part.split("=", 1) for part in urlsplit(self.path).query.split("&") if "=" in part
            )
            from urllib.parse import unquote

            username = unquote(query.get("username", ""))
            if not username:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "username required"})
            else:
                try:
                    result = api.webauthn_authenticate_begin(username)
                    self._send_json(HTTPStatus.OK, result)
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        # --- Local auth mutation endpoints are served by do_POST (public). ---
        # --- Protected endpoints (authentication required) ---
        auth_headers = self._get_auth_headers()
        principal, error = api.authenticate(auth_headers, client_address=self.client_address[0])
        if principal is None:
            TenantContext.clear()
            self._send_json(
                HTTPStatus.UNAUTHORIZED,
                {"error": error or "Authentication required for remote API access"},
            )
            return
        if not self._check_rate_limit(principal):
            TenantContext.clear()
            return
        self._principal = principal
        # --- RBAC authorization check (after authentication, before routing) ---
        authorized, error = self._check_endpoint_authorization(path, principal)
        if not authorized:
            TenantContext.clear()
            api._record_request(path, success=False)
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"error": error or "Action not authorized"},
            )
            return
        # --- Billing entitlement check (after RBAC, before routing) ---
        tenant = TenantContext.get_tenant()
        if tenant:
            allowed, error = api._check_billing_entitlement(path, tenant.plan, principal)
            if not allowed:
                TenantContext.clear()
                api._record_request(path, success=False)
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"error": f"Billing: {error}"},
                )
                return
        if path.startswith("/api/projects/"):
            project_id = path[len("/api/projects/") :]
            api._record_request("/api/projects/<id>")
            try:
                self._send_json(HTTPStatus.OK, api.get_project(project_id))
            except NotFoundError:
                self._send_json(
                    HTTPStatus.NOT_FOUND, {"error": "project not found", "project_id": project_id}
                )
            return
        # --- Authenticated WebAuthn credential management (GET) ---
        if path == "/auth/webauthn/register/begin":
            query = dict(
                part.split("=", 1) for part in urlsplit(self.path).query.split("&") if "=" in part
            )
            from urllib.parse import unquote

            username = unquote(query.get("username", ""))
            display_name = unquote(query.get("display_name", "")) or None
            if not username:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "username required"})
            else:
                try:
                    result = api.webauthn_register_begin(username, display_name)
                    self._send_json(HTTPStatus.OK, result)
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        if path == "/auth/webauthn/credentials":
            query = dict(
                part.split("=", 1) for part in urlsplit(self.path).query.split("&") if "=" in part
            )
            from urllib.parse import unquote

            username = unquote(query.get("username", ""))
            if not username:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "username required"})
            else:
                try:
                    credentials = api.webauthn_credentials(username)
                    self._send_json(HTTPStatus.OK, {"credentials": credentials})
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        if path == "/api/status":
            api._record_request("/api/status")
            self._send_json(HTTPStatus.OK, api.get_status())
        elif path == "/api/providers":
            api._record_request("/api/providers")
            self._send_json(HTTPStatus.OK, api.provider_cards())
        elif path == "/api/platforms":
            api._record_request("/api/platforms")
            self._send_json(HTTPStatus.OK, api.platform_cards())
        elif path in ("/api/models", "/v1/models", "/models"):
            api._record_request(path)
            payload = (
                api.stored_models()
                if path == "/api/models"
                else api.list_models().model_dump(mode="json")
            )
            self._send_json(HTTPStatus.OK, payload)
        elif path == "/api/diagnostics":
            api._record_request("/api/diagnostics")
            self._send_json(HTTPStatus.OK, api.diagnostics())
        elif path == "/api/audit":
            self._send_json(HTTPStatus.OK, api.audit_summary())
        elif path == "/api/agents":
            self._send_json(HTTPStatus.OK, api.list_agents())
        elif path == "/api/context/packages":
            self._send_json(HTTPStatus.OK, api.list_context_packages())
        elif path == "/api/context/transfers":
            self._send_json(HTTPStatus.OK, api.list_context_transfers())
        elif path == "/api/context/archives":
            self._send_json(HTTPStatus.OK, api.list_context_archives())
        elif path == "/api/context/transformations":
            self._send_json(HTTPStatus.OK, api.list_transformations())
        elif path == "/api/workflows":
            self._send_json(HTTPStatus.OK, api.list_workflows())
        elif path == "/api/integrations":
            self._send_json(HTTPStatus.OK, api.list_integrations())
        elif path == "/api/integrations/health":
            api._record_request("/api/integrations/health")
            self._send_json(HTTPStatus.OK, api.integration_health())
        elif path.startswith("/api/integrations/credential-metadata/"):
            api._record_request("/api/integrations/credential-metadata/<reference>")
            reference = path[len("/api/integrations/credential-metadata/") :]
            try:
                self._send_json(HTTPStatus.OK, api.credential_metadata(reference))
            except NotFoundError:
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"error": "credential not found", "reference": reference},
                )
        elif path.startswith("/api/integrations/") and path != "/api/integrations":
            api._record_request("/api/integrations/<id>")
            parts = path[len("/api/integrations/") :].split("/")
            integration_id = parts[0]
            if len(parts) == 1:
                try:
                    self._send_json(HTTPStatus.OK, api.get_integration(integration_id))
                except NotFoundError:
                    self._send_json(
                        HTTPStatus.NOT_FOUND,
                        {"error": "integration not found", "integration_id": integration_id},
                    )
            elif len(parts) == 2 and parts[1] == "capabilities":
                try:
                    self._send_json(HTTPStatus.OK, api.get_integration_capabilities(integration_id))
                except NotFoundError:
                    self._send_json(
                        HTTPStatus.NOT_FOUND,
                        {"error": "integration not found", "integration_id": integration_id},
                    )
            else:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
        elif path == "/api/permissions":
            self._send_json(HTTPStatus.OK, api.list_permissions())
        elif path == "/api/notifications":
            self._send_json(HTTPStatus.OK, api.list_notifications())
        elif path == "/api/workspaces":
            self._send_json(HTTPStatus.OK, api.list_workspaces())
        elif path == "/api/projects":
            self._send_json(HTTPStatus.OK, api.list_projects())
        elif path == "/api/connectors":
            self._send_json(HTTPStatus.OK, api.list_connectors())
        # --- Tenant endpoints (Phase 1: multi-tenant) ---
        elif path == "/api/tenants":
            api._record_request("/api/tenants")
            self._send_json(HTTPStatus.OK, api.list_tenants())
        elif path.startswith("/api/tenants/"):
            tenant_id = path[len("/api/tenants/") :]
            api._record_request("/api/tenants/<id>")
            try:
                self._send_json(HTTPStatus.OK, api.get_tenant(tenant_id))
            except NotFoundError:
                self._send_json(
                    HTTPStatus.NOT_FOUND, {"error": "tenant not found", "tenant_id": tenant_id}
                )
            return
        elif path == "/api/executions":
            self._send_json(HTTPStatus.OK, api.list_executions())
        elif path == "/api/audits":
            self._send_json(HTTPStatus.OK, api.list_audits())
        elif path == "/api/analytics/metrics":
            api._record_request("/api/analytics/metrics")
            self._send_json(HTTPStatus.OK, api.analytics_metrics())
        elif path == "/api/analytics/cost":
            api._record_request("/api/analytics/cost")
            self._send_json(HTTPStatus.OK, api.analytics_cost())
        elif path == "/api/switch/preview":
            api._record_request("/api/switch/preview")
            query = dict(
                part.split("=", 1) for part in urlsplit(self.path).query.split("&") if "=" in part
            )
            from urllib.parse import unquote

            try:
                request = SwitchRequest(
                    provider=unquote(query.get("provider", "")),
                    model=unquote(query.get("model", "")),
                    platform=unquote(query.get("platform", "")),
                )
                payload = api.switch_preview(request)
                self._send_json(HTTPStatus.OK, payload)
            except (ValidationError, ValueError) as exc:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": str(exc)},
                )
        elif path == "/":
            self._send_json(
                HTTPStatus.OK,
                {
                    "name": "ModelBridge local API",
                    "status": "/api/status",
                    "models": "/v1/models",
                    "chat_completions": "/v1/chat/completions",
                },
            )
        else:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found", "path": path})
        TenantContext.clear()

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        api = self.server.api

        # Route /api/v1 requests to the versioned dashboard API
        if self._handle_dashboard_v1("POST"):
            return

        # Resolve tenant context
        headers = dict(self.headers)
        host = headers.get("host")
        if api.tenant_middleware:
            tenant = api.tenant_middleware.resolve_tenant(headers, host)
            if tenant:
                TenantContext.set_tenant(tenant)
            else:
                TenantContext.clear()

        # Read body for signature verification and request processing
        body = self._read_body()

        # --- Public authentication endpoints (no auth, no request signing required) ---
        if path == "/auth/oidc/callback":
            try:
                payload = json.loads(self._cached_body or b"")
                code = payload.get("code")
                state = payload.get("state")
                if not code or not state:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "code and state required"})
                    return
                result = api.oidc_callback_tenant(code=code, state=state)
                # Set session cookie
                session_id = result.get("session_id")
                if session_id:
                    cookie = f"session_id={session_id}; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=86400"
                    self._send_json(HTTPStatus.OK, result, headers={"Set-Cookie": cookie})
                else:
                    self._send_json(HTTPStatus.OK, result)
            except (json.JSONDecodeError, ValueError, OIDCError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        # --- Local password authentication endpoints (public) ---
        if path == "/auth/signup":
            if not self._check_public_auth_rate_limit():
                return
            try:
                payload = json.loads(self._cached_body or b"")
            except (json.JSONDecodeError, ValueError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            if not isinstance(payload, dict):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            email = str(payload.get("email", "") or "").strip()
            password = str(payload.get("password", "") or "")
            if not email or not password:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "email and password required"})
                return
            try:
                account, _verification_token = api._auth_service.signup(email, password)
                # Development-only local installs may auto-verify. Production
                # and hosted deployments require proof of email ownership.
                if not api.production_mode:
                    account.is_verified = True
                    api._auth_service._storage.upsert_account(account.to_storage_dict())
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "account_id": account.id,
                        "email": account.email,
                        "verified": account.is_verified,
                    },
                )
            except AccountAlreadyExistsError:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "unable to create account with those details"},
                )
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        if path == "/auth/login":
            if not self._check_public_auth_rate_limit():
                return
            try:
                payload = json.loads(self._cached_body or b"")
            except (json.JSONDecodeError, ValueError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            if not isinstance(payload, dict):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            email = str(payload.get("email", "") or "").strip()
            password = str(payload.get("password", "") or "")
            if not email or not password:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "email and password required"})
                return
            try:
                login_account, session_token = api._auth_service.login(email, password)
                if login_account is None:
                    self._send_json(
                        HTTPStatus.UNAUTHORIZED,
                        {"error": session_token or "Invalid credentials"},
                    )
                    return
                if not login_account.is_verified:
                    if session_token:
                        api._auth_service.revoke_session(session_token)
                    self._send_json(
                        HTTPStatus.FORBIDDEN,
                        {"error": "email address is not verified"},
                    )
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "account_id": login_account.id,
                        "email": login_account.email,
                        "verified": login_account.is_verified,
                        "session_token": session_token,
                    },
                )
            except (json.JSONDecodeError, ValueError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        if path == "/auth/verify-session":
            try:
                payload = json.loads(self._cached_body or b"")
            except (json.JSONDecodeError, ValueError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            token = str(payload.get("token", "") or "") if isinstance(payload, dict) else ""
            if not token:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "token required"})
                return
            session_account = api._auth_service.validate_session(token)
            if session_account is None:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "Invalid or expired session"})
                return
            self._send_json(
                HTTPStatus.OK,
                {
                    "account_id": session_account.id,
                    "email": session_account.email,
                    "verified": session_account.is_verified,
                },
            )
            return
        if path == "/auth/refresh-session":
            try:
                payload = json.loads(self._cached_body or b"")
            except (json.JSONDecodeError, ValueError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            token = str(payload.get("token", "") or "") if isinstance(payload, dict) else ""
            if not token:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "token required"})
                return
            session_account = api._auth_service.validate_session(token)
            if session_account is None:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "Invalid or expired session"})
                return
            refreshed_token = api._auth_service._generate_session_token(session_account)
            # Rotate: the presented token must not remain usable.
            api._auth_service.revoke_session(token)
            self._send_json(
                HTTPStatus.OK,
                {
                    "account_id": session_account.id,
                    "email": session_account.email,
                    "verified": session_account.is_verified,
                    "session_token": refreshed_token,
                },
            )
            return
        if path == "/auth/request-password-reset":
            try:
                payload = json.loads(self._cached_body or b"")
            except (json.JSONDecodeError, ValueError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            email = str(payload.get("email", "") or "").strip() if isinstance(payload, dict) else ""
            if not email:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "email required"})
                return
            try:
                # The token is delivered out-of-band (email); it is never
                # returned in the HTTP response.
                api._auth_service.request_password_reset(email)
            except Exception:
                LOGGER.exception("password reset request failed")
            # Always return the same response to avoid account enumeration.
            self._send_json(HTTPStatus.OK, {"result": "reset_initiated"})
            return
        if path == "/auth/reset-password":
            try:
                payload = json.loads(self._cached_body or b"")
            except (json.JSONDecodeError, ValueError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            if not isinstance(payload, dict):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            token = str(payload.get("token", "") or "")
            new_password = str(payload.get("new_password", "") or "")
            if not token or not new_password:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "token and new_password required"},
                )
                return
            if not api._auth_service.reset_password(token, new_password):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid or expired reset token"})
                return
            self._send_json(HTTPStatus.OK, {"result": "password_reset"})
            return
        if path == "/auth/logout":
            try:
                payload = json.loads(self._cached_body or b"")
            except (json.JSONDecodeError, ValueError):
                payload = {}
            token = str(payload.get("token", "") or "") if isinstance(payload, dict) else ""
            if token:
                api._auth_service.revoke_session(token)
            self._send_json(HTTPStatus.OK, {"logged_out": True})
            return
        if path == "/auth/verify-email":
            try:
                payload = json.loads(self._cached_body or b"")
            except (json.JSONDecodeError, ValueError):
                payload = {}
            token = str(payload.get("token", "") or "") if isinstance(payload, dict) else ""
            if not token:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "token required"})
                return
            if api._auth_service.verify_email(token):
                self._send_json(HTTPStatus.OK, {"verified": True})
            else:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid or expired token"})
            return
        # --- WebAuthn assertion completion (public: completes login) ---
        if path == "/auth/webauthn/authenticate/complete":
            try:
                payload = json.loads(self._cached_body or b"")
                username = payload.get("username")
                credential = payload.get("credential")
                state = payload.get("state")
                if not username or not credential or not state:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "username, credential, and state required"},
                    )
                    return
                result = api.webauthn_authenticate_complete(username, credential, state)
                self._send_json(HTTPStatus.OK, result)
            except (json.JSONDecodeError, ValueError, WebAuthnError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        # --- OIDC code exchange (public: protocol token endpoint) ---
        if path == "/auth/oidc/token":
            try:
                payload = json.loads(self._cached_body or b"")
                code = payload.get("code")
                state = payload.get("state")
                if not code or not state:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "code and state required"})
                    return
                result = api.oidc_token(code=code, state=state)
                self._send_json(HTTPStatus.OK, result)
            except (json.JSONDecodeError, ValueError, OIDCError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        auth_headers = self._get_auth_headers()
        principal, error = api.authenticate(auth_headers, client_address=self.client_address[0])
        if principal is None:
            TenantContext.clear()
            self._send_json(
                HTTPStatus.UNAUTHORIZED,
                {"error": error or "Authentication required for remote API access"},
            )
            return
        if not self._check_rate_limit(principal):
            TenantContext.clear()
            return
        self._principal = principal
        # --- RBAC authorization check (after authentication, before business logic) ---
        authorized, error = self._check_endpoint_authorization(path, principal)
        if not authorized:
            TenantContext.clear()
            api._record_request(path, success=False)
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"error": error or "Action not authorized"},
            )
            return
        # --- Billing entitlement check (after RBAC, before business logic) ---
        tenant = TenantContext.get_tenant()
        if tenant:
            allowed, error = api._check_billing_entitlement(path, tenant.plan, principal)
            if not allowed:
                TenantContext.clear()
                api._record_request(path, success=False)
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"error": f"Billing: {error}"},
                )
                return
        # --- Request signature verification (after authentication, before business logic) ---
        # Verify on every authenticated request to prevent replay/forgery,
        # but only after auth so unauthenticated clients can't cause DoS
        # by submitting malformed signatures.
        if api._require_request_signing and api._request_signer is not None and body is not None:
            is_valid, error = self._verify_request_signature(body)
            if not is_valid:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {
                        "error": {
                            "code": "INVALID_SIGNATURE",
                            "message": "Invalid request signature",
                            "request_id": None,
                            "details": {},
                        }
                    },
                )
                return
        # --- Authenticated OIDC session/logout management (POST) ---
        if path == "/auth/oidc/logout":
            try:
                payload = json.loads(self._cached_body or b"")
                session_id = payload.get("session_id") if isinstance(payload, dict) else None
                if not session_id:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "session_id required"})
                    return
                result = api.oidc_logout(session_id=session_id)
                self._send_json(
                    HTTPStatus.OK,
                    result,
                    headers={
                        "Set-Cookie": "session_id=; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=0"
                    },
                )
            except (json.JSONDecodeError, ValueError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        if path == "/auth/oidc/session":
            query = dict(
                part.split("=", 1) for part in urlsplit(self.path).query.split("&") if "=" in part
            )
            from urllib.parse import unquote

            session_id = unquote(query.get("session_id", ""))
            if not session_id:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "session_id required"})
                return
            try:
                session_result: dict[str, Any] | None = api.oidc_session(session_id=session_id)
                if session_result is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "session not found or expired"})
                else:
                    self._send_json(HTTPStatus.OK, session_result)
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        # --- Authenticated WebAuthn credential management (POST) ---
        if path == "/auth/webauthn/register/complete":
            try:
                payload = json.loads(self._cached_body or b"")
                username = payload.get("username")
                credential = payload.get("credential")
                state = payload.get("state")
                if not username or not credential or not state:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "username, credential, and state required"},
                    )
                    return
                result = api.webauthn_register_complete(username, credential, state)
                self._send_json(HTTPStatus.OK, result)
            except (json.JSONDecodeError, ValueError, WebAuthnError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        if path == "/auth/webauthn/credentials/delete":
            try:
                payload = json.loads(self._cached_body or b"")
                username = payload.get("username")
                credential_id = payload.get("credential_id")
                if not username or not credential_id:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "username and credential_id required"},
                    )
                    return
                result = api.webauthn_delete_credential(username, credential_id)
                self._send_json(HTTPStatus.OK, result)
            except (json.JSONDecodeError, ValueError, WebAuthnError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        if path.startswith("/api/business/") and path.endswith("/projects"):
            parts = path.split("/")
            if len(parts) >= 4 and parts[3]:
                business_id = parts[3]
                try:
                    result = api.business_projects(business_id)
                    api._record_request(f"/api/business/{business_id}/projects", True)
                    self._send_json(HTTPStatus.OK, result)
                except NotFoundError:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "business not found"})
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
        if path == "/api/add-key":
            api._record_request(path, success=False)
            self._send_json(
                HTTPStatus.GONE,
                {
                    "error": {
                        "message": "plaintext credential API removed; use modelbridge credential store",
                        "type": "credential_api_removed",
                    }
                },
            )
            return
        if path.startswith("/api/executions/") and path.endswith("/transition"):
            execution_id = path[len("/api/executions/") : -len("/transition")]
            api._record_request("/api/executions/<id>/transition")
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid Content-Length"})
                return
            if length <= 0 or length > _MAX_REQUEST_BYTES:
                self._send_json(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    {"error": "request body must be 1 byte to 1 MiB"},
                )
                return
            try:
                payload = json.loads(self._cached_body or b"")
            except (json.JSONDecodeError, ValueError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            try:
                result = api.transition_execution(execution_id, payload)
                self._send_json(HTTPStatus.OK, result)
            except NotFoundError:
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"error": "execution not found", "execution_id": execution_id},
                )
            except InvalidTransitionError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        if path.startswith("/api/executions/") and path.endswith("/pause"):
            execution_id = path[len("/api/executions/") : -len("/pause")]
            api._record_request("/api/executions/<id>/pause")
            try:
                result = api.pause_execution(execution_id)
                self._send_json(HTTPStatus.OK, result)
            except NotFoundError:
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"error": "execution not found", "execution_id": execution_id},
                )
            except InvalidTransitionError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        if path.startswith("/api/executions/") and path.endswith("/resume"):
            execution_id = path[len("/api/executions/") : -len("/resume")]
            api._record_request("/api/executions/<id>/resume")
            try:
                result = api.resume_execution(execution_id)
                self._send_json(HTTPStatus.OK, result)
            except NotFoundError:
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"error": "execution not found", "execution_id": execution_id},
                )
            except InvalidTransitionError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        if path.startswith("/api/integrations/") and (
            path.endswith("/enable") or path.endswith("/disable")
        ):
            api._record_request("/api/integrations/<id>/enable|disable")
            parts = path[len("/api/integrations/") :].split("/")
            integration_id = parts[0]
            action = parts[1]
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid Content-Length"})
                return
            if length <= 0 or length > _MAX_REQUEST_BYTES:
                self._send_json(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    {"error": "request body must be 1 byte to 1 MiB"},
                )
                return
            try:
                json.loads(self._cached_body or b"")
            except (json.JSONDecodeError, ValueError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            try:
                if action == "enable":
                    self._send_json(HTTPStatus.OK, api.enable_integration(integration_id))
                else:
                    self._send_json(HTTPStatus.OK, api.disable_integration(integration_id))
            except NotFoundError:
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"error": "integration not found", "integration_id": integration_id},
                )
            return
        if path.startswith("/api/projects/"):
            project_id = path[len("/api/projects/") :]
            api._record_request("/api/projects/<id>")
            self._send_json(
                HTTPStatus.METHOD_NOT_ALLOWED,
                {"error": "DELETE method required", "project_id": project_id},
            )
            return

        # --- Business Context Switching Endpoints (POST) ---

        if path.startswith("/api/agent/"):
            parts = path.split("/")
            if len(parts) >= 4 and parts[3]:
                agent_id = parts[3]
                if "/register" in path:
                    try:
                        payload = json.loads(self._cached_body or b"")
                    except (json.JSONDecodeError, ValueError):
                        payload = {}
                    result = api.agent_register(
                        agent_id=agent_id,
                        name=payload.get("name", ""),
                        provider=payload.get("provider", ""),
                        connection_type=payload.get("connection_type", ""),
                        permitted_businesses=payload.get("permitted_businesses", []),
                        permitted_projects=payload.get("permitted_projects", []),
                    )
                    api._record_request(f"/api/agent/{agent_id}/register", True)
                    self._send_json(HTTPStatus.OK, result)
                    return
                elif "/permissions" in path:
                    try:
                        payload = json.loads(self._cached_body or b"")
                    except (json.JSONDecodeError, ValueError):
                        payload = {}
                    result = api.agent_update_permissions(
                        agent_id=agent_id,
                        permitted_businesses=payload.get("permitted_businesses", []),
                        permitted_projects=payload.get("permitted_projects", []),
                    )
                    api._record_request(f"/api/agent/{agent_id}/permissions", True)
                    self._send_json(HTTPStatus.OK, result)
                    return
                elif "/revoke" in path:
                    try:
                        payload = json.loads(self._cached_body or b"")
                    except (json.JSONDecodeError, ValueError):
                        payload = {}
                    result = api.agent_revoke_access(
                        agent_id=agent_id,
                        business_id=payload.get("business_id"),
                        project_id=payload.get("project_id"),
                    )
                    api._record_request(f"/api/agent/{agent_id}/revoke", True)
                    self._send_json(HTTPStatus.OK, result)
                    return
                elif "/heartbeat" in path:
                    try:
                        payload = json.loads(self._cached_body or b"")
                    except (json.JSONDecodeError, ValueError):
                        payload = {}
                    result = api.agent_heartbeat(agent_id, payload)
                    api._record_request(f"/api/agent/{agent_id}/heartbeat", True)
                    self._send_json(HTTPStatus.OK, result)
                    return

        if path.startswith("/api/connectors/") and path != "/api/connectors":
            api._record_request("/api/connectors/<id>/<action>")
            parts = path[len("/api/connectors/") :].split("/")
            connector_id = parts[0]
            action = parts[1] if len(parts) > 1 else ""
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid Content-Length"})
                return
            if length <= 0 or length > _MAX_REQUEST_BYTES:
                self._send_json(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    {"error": "request body must be 1 byte to 1 MiB"},
                )
                return
            try:
                payload = json.loads(self._cached_body or b"")
            except (json.JSONDecodeError, ValueError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            try:
                if action == "health":
                    self._send_json(HTTPStatus.OK, api.connector_health(connector_id))
                elif action == "invoke":
                    self._send_json(HTTPStatus.OK, api.invoke_connector(connector_id, payload))
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found", "path": path})
            except NotFoundError:
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"error": "connector not found", "connector_id": connector_id},
                )
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        _new_post = {
            "/api/agents": lambda p: api.register_agent(p, principal=self._principal),
            "/api/capabilities/execute": lambda p: api.execute_capability(
                p, principal=self._principal
            ),
            "/api/context/packages": lambda p: api.create_context_package(p),
            "/api/context/transfers": lambda p: api.create_context_transfer(p),
            "/api/business/current": lambda p: api.business_current(),
            "/v1/api/business/current": lambda p: api.business_current(),
            "/api/context/provenance": lambda p: api.context_provenance(),
            "/api/agent/register": lambda p: api.register_agent(p, principal=self._principal),
            "/api/connectors/register": lambda p: api.register_connector(p),
            "/api/workflows": lambda p: api.create_workflow(p),
            "/api/integrations": lambda p: api.register_integration(p),
            "/api/projects": lambda p: api.create_project(p),
            "/api/tenants": lambda p: api.create_tenant(p),
            "/api/executions": lambda p: api.create_execution(p),
            "/api/audits": lambda p: api.log_audit(p),
        }
        if path in _new_post:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid Content-Length"})
                return
            if length <= 0 or length > _MAX_REQUEST_BYTES:
                self._send_json(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    {"error": "request body must be 1 byte to 1 MiB"},
                )
                return
            try:
                payload = json.loads(self._cached_body or b"")
            except (json.JSONDecodeError, ValueError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            try:
                result = _new_post[path](payload)
                self._send_json(HTTPStatus.CREATED, result)
                return
            except ValueError as exc:
                api._record_request(path, success=False)
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            except NotFoundError as exc:
                api._record_request(path, success=False)
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
                return

        if path not in ("/v1/chat/completions", "/api/switch/approve"):
            self.server.api._record_request(path, success=False)
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found", "path": path})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid Content-Length"})
            return
        if length <= 0 or length > _MAX_REQUEST_BYTES:
            self._send_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                {"error": "request body must be 1 byte to 1 MiB"},
            )
            return
        try:
            payload = json.loads(self._cached_body or b"")
            switch_request = (
                SwitchRequest.model_validate(payload) if path == "/api/switch/approve" else None
            )
            chat_request = (
                ChatCompletionRequest.model_validate(payload)
                if path == "/v1/chat/completions"
                else None
            )
        except (json.JSONDecodeError, ValidationError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        if path == "/api/switch/approve" and switch_request is not None:
            try:
                response = api.switch_approve(switch_request)
                api._record_request(path)
                self._send_json(HTTPStatus.OK, response)
            except (ValueError, ValidationError) as exc:
                api._record_request(path, success=False)
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except Exception as exc:
                LOGGER.exception("switch approval failed")
                api._record_request(path, success=False)
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"error": {"message": type(exc).__name__, "type": "internal_error"}},
                )
            return
        if chat_request is None:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid chat completion request"})
            return
        request = chat_request
        try:
            if request.stream:
                provider_id, chunks = api.stream_chat_completion(request)
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("X-Accel-Buffering", "no")
                self.send_header("Connection", "close")
                self._send_cors_headers()
                self.close_connection = True
                self.end_headers()
                started = time.perf_counter()
                completion_tokens = 0
                chunk_count = 0
                deadline = started + 30.0
                try:
                    for chunk in chunks:
                        if chunk_count >= 4096 or time.perf_counter() >= deadline:
                            break
                        chunk_count += 1
                        if chunk.content or chunk.finish_reason is not None:
                            completion_tokens += 1
                            payload_chunk = {
                                "id": f"cm-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}",
                                "object": "chat.completion.chunk",
                                "created": int(datetime.now(UTC).timestamp()),
                                "model": request.model,
                                "choices": [
                                    {
                                        "index": 0,
                                        "delta": {"content": chunk.content}
                                        if chunk.content
                                        else {},
                                        "finish_reason": chunk.finish_reason,
                                    }
                                ],
                            }
                            self.wfile.write(f"data: {json.dumps(payload_chunk)}\n\n".encode())
                        if chunk.finish_reason is not None:
                            break
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                    latency_ms = round((time.perf_counter() - started) * 1000, 3)
                    api._metrics.record_provider_result(
                        provider_id=provider_id,
                        outcome="success",
                        latency_ms=latency_ms,
                    )
                    api._metrics.record_tokens(
                        request.model,
                        sum(len(message.content or "") for message in request.messages),
                        completion_tokens,
                    )
                    api._record_request("/v1/chat/completions")
                except Exception as exc:
                    api._metrics.record_provider_result(
                        provider_id=provider_id,
                        outcome="error",
                    )
                    api._record_request("/v1/chat/completions", success=False)
                    api.audit_extension.log_routing_decision(
                        provider_id=provider_id,
                        model_id=request.model,
                        action="chat_completion",
                        outcome="failure",
                        details={"error": type(exc).__name__, "stream": True},
                    )
                return
            chat_response = api.chat_completion(request)
        except ValueError as exc:
            api._record_request("/v1/chat/completions", success=False)
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {"error": {"message": str(exc), "type": "model_not_found"}},
            )
            return
        except Exception as exc:  # pragma: no cover - unexpected provider failure
            LOGGER.exception("chat completion failed")
            api._record_request("/v1/chat/completions", success=False)
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": {"message": str(exc), "type": "internal_error"}},
            )
            return
        self.server.api._record_request("/v1/chat/completions")
        self._send_json(HTTPStatus.OK, chat_response.model_dump(mode="json"))
        TenantContext.clear()

    def do_PUT(self) -> None:
        path = urlsplit(self.path).path

        # Route /api/v1 requests to the versioned dashboard API
        if self._handle_dashboard_v1("PUT"):
            return

        self._send_json(
            HTTPStatus.METHOD_NOT_ALLOWED,
            {
                "error": {
                    "code": "METHOD_NOT_ALLOWED",
                    "message": "PUT not allowed",
                    "request_id": self.headers.get("X-Request-ID"),
                    "details": {"path": path},
                }
            },
            headers={"Allow": "GET, POST, PUT, PATCH, DELETE, OPTIONS"},
        )

    def do_PATCH(self) -> None:
        path = urlsplit(self.path).path

        # Route /api/v1 requests to the versioned dashboard API
        if self._handle_dashboard_v1("PATCH"):
            return

        self._send_json(
            HTTPStatus.METHOD_NOT_ALLOWED,
            {
                "error": {
                    "code": "METHOD_NOT_ALLOWED",
                    "message": "PATCH not allowed",
                    "request_id": self.headers.get("X-Request-ID"),
                    "details": {"path": path},
                }
            },
            headers={"Allow": "GET, POST, PUT, PATCH, DELETE, OPTIONS"},
        )

    def _send_cors_headers(self) -> None:
        """Allow same-origin requests for loopback; for remote, require explicit allowed origins.

        Never reflect an arbitrary Origin header — that would allow a malicious
        site to read cross-origin responses.  Loopback origins are only allowed
        when the bound host is a loopback address; 0.0.0.0 is NOT treated as
        loopback-safe because it binds to every network interface.
        """
        api = self.server.api
        origin = self.headers.get("Origin")
        if not origin:
            return
        parsed = urlsplit(origin)

        # Loopback: allow same-host origins (dashboard on different port)
        if api.host in _LOOPBACK_HOSTS:
            if (
                parsed.scheme in ("http", "https")
                and parsed.hostname in _LOOPBACK_HOSTS
                and (
                    not _ALLOWED_ORIGINS
                    or origin in _ALLOWED_ORIGINS
                    or parsed.hostname == api.host
                )
            ):
                # Only reflect origins that are explicitly allowed or same-host loopback.
                # Build the header value from the server's configured host and the
                # parsed port; never echo the raw Origin header, which could carry
                # CR/LF in a malformed request and enable response splitting.
                port = (
                    parsed.port
                    if parsed.port is not None
                    else (443 if parsed.scheme == "https" else 80)
                )
                host_header = f"[{api.host}]" if ":" in api.host else api.host
                if (parsed.scheme, port) in {("http", 80), ("https", 443)}:
                    safe_origin = f"http://{host_header}"
                else:
                    safe_origin = f"http://{host_header}:{port}"
                self.send_header("Access-Control-Allow-Origin", safe_origin)
                self.send_header("Vary", "Origin")
                self.send_header(
                    "Access-Control-Allow-Headers",
                    "Authorization, Content-Type, X-Request-ID, X-Tenant-ID, X-Tenant-Slug, Idempotency-Key",
                )
                self.send_header(
                    "Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS"
                )
            return

        # Remote (non-loopback): allow only explicitly listed origins
        # Never "*" — only origins in MODELBRIDGE_ALLOWED_ORIGINS are reflected.
        if origin in _ALLOWED_ORIGINS:
            # Reflect the configured value, not the raw header, so the response
            # header can never contain request-controlled line breaks.
            for allowed_origin in _ALLOWED_ORIGINS:
                if allowed_origin == origin:
                    self.send_header("Access-Control-Allow-Origin", allowed_origin)
                    break
            self.send_header("Vary", "Origin")
            self.send_header(
                "Access-Control-Allow-Headers",
                "Authorization, Content-Type, X-Request-ID, X-Tenant-ID, X-Tenant-Slug, Idempotency-Key",
            )
            self.send_header(
                "Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS"
            )

    def _send_json(
        self, status: HTTPStatus, payload: Any, *, headers: dict[str, str] | None = None
    ) -> None:
        body = json.dumps(payload, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if headers:
            for k, v in headers.items():
                self.send_header(k, v)
        self._send_cors_headers()
        self.end_headers()
        self.wfile.write(body)

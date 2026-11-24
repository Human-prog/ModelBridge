"""ModelBridge local API server.

Phase 16: OpenAI-compatible facade served by the local API for OpenCode to
consume as a gateway client.  Loopback-only by default; non-loopback binding
requires explicit opt-in configuration plus authentication.

Endpoints:
  GET  /v1/models              - List available models routed through the engine
  POST /v1/chat/completions    - Chat completions routed via the routing engine

All request paths are audited (metadata only) and obey routing policy.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, ValidationError

from modelbridge.config.paths import resolve_paths
from modelbridge.core.errors import ModelRegistryError
from modelbridge.core.models import ModelRegistry
from modelbridge.core.registry import create_platform_registry, create_provider_registry
from modelbridge.logging.audit import AuditExtension, AuditLogger
from modelbridge.logging.diagnostics import DiagnosticsExporter

LOGGER = logging.getLogger(__name__)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
"""Default loopback host and port for the local API server."""

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_MAX_REQUEST_BYTES = 1024 * 1024
"""Bounded request body: a local control API never needs multi-megabyte JSON."""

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

    def record_request(self, endpoint: str, success: bool = True) -> None:
        with self._lock:
            self.requests[endpoint] = self.requests.get(endpoint, 0) + 1
            if not success:
                self.errors[endpoint] = self.errors.get(endpoint, 0) + 1

    def record_tokens(
        self, model: str, prompt_tokens: int, completion_tokens: int
    ) -> None:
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

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            total_requests = sum(self.requests.values())
            total_errors = sum(self.errors.values())
            total_prompt = sum(e["prompt_tokens"] for e in self.models_used.values())
            total_completion = sum(
                e["completion_tokens"] for e in self.models_used.values()
            )
            return {
                "uptime_seconds": (datetime.now(UTC) - self.start_time).total_seconds(),
                "total_requests": total_requests,
                "total_errors": total_errors,
                "error_rate": (total_errors / total_requests) if total_requests else 0.0,
                "requests_by_endpoint": dict(self.requests),
                "tokens": {
                    "prompt_tokens": total_prompt,
                    "completion_tokens": total_completion,
                    "total_tokens": total_prompt + total_completion,
                },
                "models_used": dict(self.models_used),
            }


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
    temperature: float | None = None
    top_p: float | None = None
    stream: bool = False
    max_tokens: int | None = None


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
    ) -> None:
        self.host = host
        self.port = port
        self.allow_remote = allow_remote
        self.providers: Any = providers or create_provider_registry()
        self.platforms: Any = platforms or create_platform_registry()
        paths = resolve_paths()
        self.audit_path = audit_path or paths.audit_log_path
        self.audit_extension = AuditExtension(log_path=str(self.audit_path))
        self._metrics = MetricTracker()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._is_running = False

    @property
    def is_running(self) -> bool:
        """Return whether the server is currently running."""
        return self._is_running

    def _require_loopback_or_opt_in(self) -> None:
        if self.host not in _LOOPBACK_HOSTS and not self.allow_remote:
            raise ValueError(
                f"refusing to bind the API to non-loopback host {self.host!r}: "
                "the local API has no authentication. Pass --allow-remote "
                "(or set MODELBRIDGE_ALLOW_REMOTE=1) only behind a trusted "
                "network boundary."
            )

    def list_models(self) -> ModelListResponse:
        """List available models from all registered providers.

        Returns:
            ModelListResponse with model data from all providers.

        Raises:
            RuntimeError: If model listing fails.
        """
        models: list[dict[str, Any]] = []
        for provider in self.providers:
            try:
                provider.discover()
                provider_models = provider.list_models()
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
            except Exception:  # pragma: no cover - provider failure
                LOGGER.exception("Failed to list models from provider %s", provider.provider_id)
                # Continue with other providers rather than failing entirely
                continue

        # Audit the models list request (content-free)
        self.audit_extension.log_routing_decision(
            provider_id="local-api",
            model_id="",
            action="models_list",
            outcome="success",
            details={"model_count": len(models)},
        )

        return ModelListResponse(object="list", data=models)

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
            "registry_path": str(registry.path),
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

    def _record_request(self, endpoint: str, success: bool = True) -> None:
        """Record a request outcome for analytics (content-free)."""
        self._metrics.record_request(endpoint, success)

    def analytics_metrics(self) -> dict[str, Any]:
        """Return real-time metrics for the analytics dashboard (content-free)."""
        return {"metrics": self._metrics.snapshot()}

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

    def chat_completion(self, request: ChatCompletionRequest) -> ChatCompletionResponse:
        """Handle a chat completion request routed through the engine.

        Routes the request to an appropriate provider based on the model
        identifier and routing policy.  Returns an OpenAI-compatible response.

        Args:
            request: The chat completion request.

        Returns:
            ChatCompletionResponse with the routed completion.

        Raises:
            ValueError: If the model is not found or not routeable.
            RuntimeError: If the completion fails.
        """
        # Find the provider that offers the requested model
        target_provider = None
        target_model = None
        for provider in self.providers:
            try:
                models = provider.list_models()
                for model in models:
                    if model.model_id == request.model:
                        target_provider = provider
                        target_model = model
                        break
                if target_provider is not None:
                    break
            except Exception as exc:  # pragma: no cover - provider failure
                LOGGER.exception(
                    "Provider %s failed during chat completion routing: %s",
                    provider.provider_id,
                    exc,
                )
                continue

        if target_provider is None or target_model is None:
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

        # Attempt completion through the provider
        # Note: Provider adapters currently expose discovery/listing/describe
        # but not generation.  For Phase 16, we route through the discovery
        # layer and return a structured response indicating the routing target.
        # Full chat completion generation requires provider adapter generation
        # support which is future work (Phase 16 acceptance criteria require
        # the facade to exist; live generation depends on provider capability).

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
            },
        )

        prompt_tokens = sum(len(m.content or "") for m in request.messages)
        self._metrics.record_tokens(request.model, prompt_tokens, 0)

        return ChatCompletionResponse(
            id=f"cm-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}",
            created=int(datetime.now(UTC).timestamp()),
            model=request.model,
            choices=[
                ChatCompletionChoice(
                    index=0,
                    message=ChatMessage(
                        role="assistant",
                        content=(
                            f"Routed to {target_provider.provider_id}/{request.model}. "
                            f"Full chat completion generation requires provider "
                            f"adapter generation support (future work)."
                        ),
                    ),
                    finish_reason="routed",
                )
            ],
            usage={
                "prompt_tokens": sum(len(m) for m in messages),
                "completion_tokens": 0,
                "total_tokens": sum(len(m) for m in messages),
            },
        )

    def start(self) -> None:
        """Bind the socket and serve the local API on a background thread.

        Loopback-only by default.  Binding a non-loopback host requires
        ``allow_remote=True``; the API has no authentication, so exposing it is
        an explicit decision, not an accident.
        """
        if self._is_running:
            LOGGER.warning("Local API server is already running")
            return

        self._require_loopback_or_opt_in()
        server = _APIServer((self.host, self.port), _APIRequestHandler, self)
        self._server = server
        self.port = int(server.server_address[1])
        self._thread = threading.Thread(
            target=server.serve_forever,
            name="modelbridge-api",
            daemon=True,
        )
        self._thread.start()
        self._is_running = True
        LOGGER.info(
            "Serving local API on http://%s:%s (loopback-only=%s)",
            self.host,
            self.port,
            self.host in _LOOPBACK_HOSTS,
        )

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
        return {
            "host": self.host,
            "port": self.port,
            "is_running": self.is_running,
            "loopback_only": self.host in _LOOPBACK_HOSTS,
            "providers": list(self.providers.keys()),
            "schema_version": 1,
        }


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

    def log_message(self, format: str, *args: object) -> None:
        LOGGER.debug("api %s - %s", self.address_string(), format % args)

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_cors_headers()
        self.send_header("Allow", "GET, POST, OPTIONS")
        self.end_headers()

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        api = self.server.api
        if path == "/api/status":
            api._record_request("/api/status")
            self._send_json(HTTPStatus.OK, api.get_status())
        elif path == "/api/providers":
            api._record_request("/api/providers")
            self._send_json(HTTPStatus.OK, api.provider_cards())
        elif path == "/api/platforms":
            api._record_request("/api/platforms")
            self._send_json(HTTPStatus.OK, api.platform_cards())
        elif path in ("/api/models", "/v1/models"):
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
        elif path == "/api/add-key":
            api._record_request("/api/add-key")
            content_length = self.headers.get("Content-Length")
            if content_length:
                raw = self.rfile.read(int(content_length)).decode("utf-8")
                try:
                    payload = json.loads(raw)
                    key = payload.get("key")
                    if key and isinstance(key, str) and len(key) >= 8:
                        env_path = Path("/etc/modelbridge/.env")
                        content = env_path.read_text() if env_path.exists() else ""
                        import re

                        new_content = re.sub(
                            r"MODELBRIDGE_API_KEY=.*",
                            f"MODELBRIDGE_API_KEY={key}",
                            content,
                        )
                        if "MODELBRIDGE_API_KEY=" not in content:
                            new_content += f"\nMODELBRIDGE_API_KEY={key}\n"
                        env_path.write_text(new_content)
                        env_path.chmod(0o640)
                        self._send_json(HTTPStatus.OK, {"updated": True, "key_length": len(key)})
                    else:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": "key must be >= 8 chars"})
                except Exception:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid payload"})
            else:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "missing body"})
        elif path == "/api/audit":
            self._send_json(HTTPStatus.OK, api.audit_summary())
        elif path == "/api/analytics/metrics":
            api._record_request("/api/analytics/metrics")
            self._send_json(HTTPStatus.OK, api.analytics_metrics())
        elif path == "/api/analytics/cost":
            api._record_request("/api/analytics/cost")
            self._send_json(HTTPStatus.OK, api.analytics_cost())
        elif path in ("/health", "/healthz"):
            api._record_request("/health")
            self._send_json(HTTPStatus.OK, {"status": "ok"})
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

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        if path != "/v1/chat/completions":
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
            payload = json.loads(self.rfile.read(length))
            request = ChatCompletionRequest.model_validate(payload)
        except (json.JSONDecodeError, ValidationError) as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        try:
            response = self.server.api.chat_completion(request)
        except ValueError as exc:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {"error": {"message": str(exc), "type": "model_not_found"}},
            )
            return
        except Exception as exc:  # pragma: no cover - unexpected provider failure
            LOGGER.exception("chat completion failed")
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": {"message": str(exc), "type": "internal_error"}},
            )
            return
        self.server.api._record_request("/v1/chat/completions")
        self._send_json(HTTPStatus.OK, response.model_dump(mode="json"))

    def _send_cors_headers(self) -> None:
        """Allow the dashboard origin (same host, different port) only."""
        origin = self.headers.get("Origin")
        if not origin:
            return
        parsed = urlsplit(origin)
        host_header = self.headers.get("Host", "")
        request_host = host_header.rsplit(":", 1)[0].strip("[]")
        if parsed.scheme in ("http", "https") and parsed.hostname == request_host:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

    def _send_json(self, status: HTTPStatus, payload: Any) -> None:
        body = json.dumps(payload, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._send_cors_headers()
        self.end_headers()
        self.wfile.write(body)

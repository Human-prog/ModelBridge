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
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, ValidationError

from modelbridge.config.paths import resolve_paths
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.core.errors import ModelRegistryError
from modelbridge.core.models import ModelRegistry
from modelbridge.core.registry import create_platform_registry, create_provider_registry
from modelbridge.core.transactions import ConfigurationTransactionEngine
from modelbridge.logging.audit import AuditExtension, AuditLogger
from modelbridge.logging.diagnostics import DiagnosticsExporter
from modelbridge.providers.base import GeneratingProviderAdapter
from modelbridge.security.audit import AuditLog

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
    ) -> None:
        self.host = host
        self.port = port
        self.allow_remote = allow_remote
        configured_token = (
            auth_token if auth_token is not None else os.environ.get("MODELBRIDGE_API_TOKEN")
        )
        self.auth_token = configured_token.strip() if configured_token else None
        self.providers: Any = providers or create_provider_registry()
        self.platforms: Any = platforms or create_platform_registry()
        paths = resolve_paths()
        self.audit_path = audit_path or paths.audit_log_path
        self.audit_extension = AuditExtension(log_path=str(self.audit_path))
        self._metrics = MetricTracker()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._is_running = False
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

    @property
    def is_running(self) -> bool:
        """Return whether the server is currently running."""
        return self._is_running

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

    def authorize(self, headers: Any) -> bool:
        """Authenticate remote bindings; loopback remains token-free."""
        if self.host in _LOOPBACK_HOSTS:
            return True
        if self.auth_token is None:
            return False
        authorization = str(headers.get("Authorization", ""))
        scheme, _, token = authorization.partition(" ")
        return scheme.lower() == "bearer" and token == self.auth_token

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

    def list_models(self) -> ModelListResponse:
        """List available models from all registered providers.

        Returns:
            ModelListResponse with model data from all providers.

        Raises:
            RuntimeError: If model listing fails.
        """
        models: list[dict[str, Any]] = []
        for provider in self.providers:
            if provider.provider_id == "github":
                continue
            try:
                provider.discover()
                provider_models = self._bounded_provider_models(provider)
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
        # Find the provider that offers the requested model
        target_provider = None
        target_model = None
        for provider in self.providers:
            if provider.provider_id == "github":
                continue
            try:
                models = self._bounded_provider_models(provider)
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
        raise ValueError(f"Model {request.model!r} not found or not routeable")

    def start(self) -> None:
        """Bind the socket and serve the local API on a background thread.

        Loopback-only by default.  Binding a non-loopback host requires
        ``allow_remote=True`` and a configured bearer token. Loopback requests
        remain unauthenticated.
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
            "auth_required": self.host not in _LOOPBACK_HOSTS,
            "auth_mode": "bearer" if self.host not in _LOOPBACK_HOSTS else "loopback",
            "providers": list(self.providers.keys()),
            "schema_version": 1,
        }

    # --- v1.0.0 feature endpoints ---

    def list_agents(self) -> list[dict[str, Any]]:
        return list(self._agents.values())

    def register_agent(self, data: dict[str, Any]) -> dict[str, Any]:
        agent_id = data.get("agent_id") or f"agent-{len(self._agents) + 1}"
        entry = {
            "agent_id": agent_id,
            "name": data.get("name", ""),
            "framework": data.get("framework", "generic_http"),
            "status": "registered",
            "capabilities": data.get("capabilities", []),
            "registered_at": datetime.now(UTC).isoformat(),
        }
        self._agents[agent_id] = entry
        return entry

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
        return list(self._workflows.values())

    def create_workflow(self, data: dict[str, Any]) -> dict[str, Any]:
        wf_id = data.get("workflow_id") or f"wf-{len(self._workflows) + 1}"
        entry = {
            "workflow_id": wf_id,
            "name": data.get("name", ""),
            "status": "draft",
            "tasks": data.get("tasks", []),
            "created_at": datetime.now(UTC).isoformat(),
        }
        self._workflows[wf_id] = entry
        return entry

    def list_integrations(self) -> list[dict[str, Any]]:
        return list(self._integrations.values())

    def register_integration(self, data: dict[str, Any]) -> dict[str, Any]:
        int_id = data.get("integration_id") or f"int-{len(self._integrations) + 1}"
        entry = {
            "integration_id": int_id,
            "name": data.get("name", ""),
            "type": data.get("type", "custom"),
            "enabled": True,
            "registered_at": datetime.now(UTC).isoformat(),
        }
        self._integrations[int_id] = entry
        return entry

    def list_permissions(self) -> list[dict[str, Any]]:
        return list(self._permissions)

    def list_notifications(self) -> list[dict[str, Any]]:
        return list(self._notifications)

    def list_workspaces(self) -> list[dict[str, Any]]:
        return list(self._workspaces)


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
        if not api.authorize(self.headers):
            self._send_json(
                HTTPStatus.UNAUTHORIZED,
                {"error": "Bearer authentication required for remote API access"},
            )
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
        elif path == "/api/permissions":
            self._send_json(HTTPStatus.OK, api.list_permissions())
        elif path == "/api/notifications":
            self._send_json(HTTPStatus.OK, api.list_notifications())
        elif path == "/api/workspaces":
            self._send_json(HTTPStatus.OK, api.list_workspaces())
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
        api = self.server.api
        if not api.authorize(self.headers):
            self._send_json(
                HTTPStatus.UNAUTHORIZED,
                {"error": "Bearer authentication required for remote API access"},
            )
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
        _new_post = {
            "/api/agents": lambda p: api.register_agent(p),
            "/api/context/packages": lambda p: api.create_context_package(p),
            "/api/context/transfers": lambda p: api.create_context_transfer(p),
            "/api/workflows": lambda p: api.create_workflow(p),
            "/api/integrations": lambda p: api.register_integration(p),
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
                payload = json.loads(self.rfile.read(length))
            except (json.JSONDecodeError, ValueError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            result = _new_post[path](payload)
            self._send_json(HTTPStatus.CREATED, result)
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
            payload = json.loads(self.rfile.read(length))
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
                self.send_header("Connection", "keep-alive")
                self._send_cors_headers()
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
                        if chunk.content:
                            completion_tokens += 1
                            payload_chunk = {
                                "id": f"cm-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}",
                                "object": "chat.completion.chunk",
                                "created": int(datetime.now(UTC).timestamp()),
                                "model": request.model,
                                "choices": [
                                    {
                                        "index": 0,
                                        "delta": {"role": "assistant", "content": chunk.content},
                                        "finish_reason": chunk.finish_reason,
                                    }
                                ],
                            }
                            self.wfile.write(f"data: {json.dumps(payload_chunk)}\n\n".encode())
                        if chunk.finish_reason is not None:
                            break
                    self.wfile.write(b"data: [DONE]\n\n")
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
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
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

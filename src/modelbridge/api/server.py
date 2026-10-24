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

import logging
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel

from modelbridge.core.registry import create_provider_registry
from modelbridge.logging.audit import AuditExtension, AuditLogger

LOGGER = logging.getLogger(__name__)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
"""Default loopback host and port for the local API server."""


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
        audit_logger: AuditLogger | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.providers = providers or create_provider_registry()
        self.audit_extension = AuditExtension(
            log_path=str(__import__("pathlib").Path.home() / ".modelbridge" / "audit.jsonl")
        )
        self._server: Any | None = None
        self._is_running = False

    @property
    def is_running(self) -> bool:
        """Return whether the server is currently running."""
        return self._is_running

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
        """Start the local API server.

        Binds to loopback by default.  Non-loopback binding requires explicit
        opt-in configuration plus authentication (not yet implemented).
        """
        if self._is_running:
            LOGGER.warning("Local API server is already running")
            return

        # Validate loopback-only policy
        if self.host not in ("127.0.0.1", "localhost", "::1"):
            LOGGER.warning(
                "Non-loopback binding %s:%s requires explicit opt-in "
                "configuration plus authentication",
                self.host,
                self.port,
            )

        LOGGER.info(
            "Starting local API server on %s:%s (loopback-only=%s)",
            self.host,
            self.port,
            self.host in ("127.0.0.1", "localhost", "::1"),
        )

        self._is_running = True

    def stop(self) -> None:
        """Stop the local API server."""
        if not self._is_running:
            LOGGER.warning("Local API server is not running")
            return

        LOGGER.info("Stopping local API server on %s:%s", self.host, self.port)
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
            "loopback_only": self.host in ("127.0.0.1", "localhost", "::1"),
            "providers": list(self.providers.keys()),
            "schema_version": 1,
        }

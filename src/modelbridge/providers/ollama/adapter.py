"""Ollama provider adapter (local models through the documented HTTP API).

Endpoints used (verified against the Ollama API documentation and against a
live Ollama 0.35.1 instance during Phase 2 development):

* ``GET /``            - liveness check; responds ``Ollama is running``.
* ``GET /api/tags``    - installed models with ``name``, ``size``, ``digest``,
  ``modified_at``, ``details`` and (since Ollama 0.5-era builds) a
  ``capabilities`` array such as ``["completion", "tools"]``.
* ``POST /api/show``   - metadata for one model, including ``capabilities``.

Capability mapping (documented in ``docs/integrations/PROVIDER_ADAPTERS.md``):

* ``"tools"``  -> :attr:`ModelCapability.TOOL_CALLING`
* ``"vision"`` -> :attr:`ModelCapability.VISION`

Everything else (``completion``, ``thinking``, ``insert``) has no contract
counterpart and is kept as a display attribute only.  When Ollama reports a
capabilities array it is treated as the complete list, so a mapped capability
missing from it is ``UNSUPPORTED``; when no list is reported at all every
capability is ``UNKNOWN``.  Ollama reports no structured-output flag, so
ModelBridge never claims that capability for a model.

Model identifiers are returned exactly as Ollama reports them (for example
``qwen2.5-coder:7b``) and are never normalised.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from typing import Any, ClassVar

import httpx

from modelbridge.contracts.provider_v1 import (
    CapabilityState,
    EndpointConfig,
    HealthStatus,
    ModelCapabilities,
    ModelCapability,
    ModelDescriptor,
    ProviderDescriptor,
    ProviderHealth,
    ProviderType,
)
from modelbridge.core.errors import (
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnreachableError,
    UnknownModelError,
)
from modelbridge.providers.base import GenerationChunk, GenerationResult
from modelbridge.providers.http import fetch_json, fetch_text
from modelbridge.security.redaction import redact_text

DEFAULT_BASE_URL = "http://127.0.0.1:11434"
"""Ollama's documented default listen address."""

_HEALTH_MAX_BYTES = 4096
_HEALTH_MESSAGE_LIMIT = 2048

_CAPABILITY_MAP: dict[str, ModelCapability] = {
    "tools": ModelCapability.TOOL_CALLING,
    "vision": ModelCapability.VISION,
}

_ATTRIBUTE_DETAIL_KEYS = ("family", "parameter_size", "quantization_level", "context_length")

_FRACTIONAL_SECONDS = re.compile(r"(\.\d{6})\d+")


class OllamaProviderAdapter:
    """Provider adapter for a local Ollama server.

    Expected failures are returned as data: ``health_check`` maps connection
    problems onto :class:`HealthStatus` values instead of raising, and
    ``describe_model`` raises :class:`UnknownModelError` for models Ollama does
    not offer.  Request-level failures in ``list_models``/``describe_model``
    raise the typed errors from :mod:`modelbridge.core.errors`.
    """

    provider_id: ClassVar[str] = "ollama"
    display_name: ClassVar[str] = "Ollama"
    provider_type: ClassVar[ProviderType] = ProviderType.LOCAL_SERVER

    def __init__(
        self,
        *,
        endpoint: EndpointConfig | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self._endpoint = (
            endpoint if endpoint is not None else EndpointConfig(base_url=DEFAULT_BASE_URL)
        )
        self._client = client if client is not None else httpx.Client()

    @property
    def endpoint(self) -> EndpointConfig:
        """The endpoint configuration this adapter instance talks to."""
        return self._endpoint

    def discover(self) -> ProviderDescriptor:
        return ProviderDescriptor(
            provider_id=self.provider_id,
            display_name=self.display_name,
            provider_type=self.provider_type,
            endpoint=self._endpoint,
            credential_required=False,
            limitations=(),
        )

    def health_check(self) -> ProviderHealth:
        started = time.perf_counter()
        url = f"{self._endpoint.base_url}/"
        try:
            body = fetch_text(
                self._client,
                "GET",
                url,
                provider_id=self.provider_id,
                timeout_seconds=self._endpoint.timeout_seconds,
                max_bytes=_HEALTH_MAX_BYTES,
            )
        except ProviderTimeoutError as exc:
            return self._health(HealthStatus.TIMEOUT, started, str(exc))
        except ProviderUnreachableError as exc:
            return self._health(HealthStatus.UNREACHABLE, started, str(exc))
        except ProviderResponseError as exc:
            return self._health(HealthStatus.MISCONFIGURED, started, str(exc))
        message: str | None = None
        if "ollama" not in body.lower():
            message = (
                "the endpoint responded but the body does not identify as Ollama; "
                "verify that the base URL points at an Ollama server"
            )
        return self._health(HealthStatus.REACHABLE, started, message)

    def list_models(self) -> list[ModelDescriptor]:
        payload = self._request_json("GET", "/api/tags")
        raw_models = payload.get("models")
        if not isinstance(raw_models, list):
            raise ProviderResponseError(
                self.provider_id, "GET /api/tags: response has no 'models' list"
            )
        models: list[ModelDescriptor] = []
        for index, entry in enumerate(raw_models):
            if not isinstance(entry, dict):
                raise ProviderResponseError(
                    self.provider_id, f"GET /api/tags: models[{index}] is not an object"
                )
            models.append(self._descriptor_from_entry(entry, entry_label=f"models[{index}]"))
        return models

    def describe_model(self, model_id: str) -> ModelDescriptor:
        try:
            payload = self._request_json("POST", "/api/show", json_body={"model": model_id})
        except ProviderResponseError as exc:
            if exc.status_code == 404:
                raise UnknownModelError(self.provider_id, model_id) from exc
            raise
        return self._descriptor_from_entry(
            payload, entry_label="POST /api/show", verbatim_model_id=model_id
        )

    def generate(
        self,
        *,
        model_id: str,
        messages: Sequence[dict[str, str]],
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> GenerationResult:
        """Generate a chat completion through Ollama's documented API."""
        started = time.perf_counter()
        body: dict[str, Any] = {
            "model": model_id,
            "messages": list(messages),
            "stream": False,
        }
        options: dict[str, Any] = {}
        if temperature is not None:
            options["temperature"] = temperature
        if max_tokens is not None:
            options["num_predict"] = max_tokens
        if options:
            body["options"] = options
        payload = self._request_json("POST", "/api/chat", json_body=body)
        message = payload.get("message")
        content = message.get("content", "") if isinstance(message, dict) else ""
        if not isinstance(content, str):
            raise ProviderResponseError(
                self.provider_id, "POST /api/chat: message.content is not a string"
            )
        prompt_tokens = payload.get("prompt_eval_count")
        completion_tokens = payload.get("eval_count")
        return GenerationResult(
            content=content,
            prompt_tokens=prompt_tokens if isinstance(prompt_tokens, int) else 0,
            completion_tokens=completion_tokens if isinstance(completion_tokens, int) else 0,
            latency_ms=round((time.perf_counter() - started) * 1000, 3),
            finish_reason="stop" if payload.get("done") is True else "unknown",
        )

    def stream_generate(
        self,
        *,
        model_id: str,
        messages: Sequence[dict[str, str]],
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> Iterator[GenerationChunk]:
        """Yield bounded NDJSON chat chunks from Ollama."""
        body: dict[str, Any] = {
            "model": model_id,
            "messages": list(messages),
            "stream": True,
        }
        options: dict[str, Any] = {}
        if temperature is not None:
            options["temperature"] = temperature
        if max_tokens is not None:
            options["num_predict"] = max_tokens
        if options:
            body["options"] = options
        url = f"{self._endpoint.base_url}/api/chat"
        try:
            with self._client.stream(
                "POST",
                url,
                json=body,
                timeout=self._endpoint.timeout_seconds,
            ) as response:
                if response.status_code >= 400:
                    raise ProviderResponseError(
                        self.provider_id,
                        f"POST /api/chat: HTTP {response.status_code}",
                        status_code=response.status_code,
                    )
                for line in response.iter_lines():
                    if not line:
                        continue
                    try:
                        payload = json.loads(line)
                    except json.JSONDecodeError as exc:
                        raise ProviderResponseError(
                            self.provider_id, "POST /api/chat: invalid streaming JSON"
                        ) from exc
                    if not isinstance(payload, dict):
                        raise ProviderResponseError(
                            self.provider_id, "POST /api/chat: streaming response is not an object"
                        )
                    message = payload.get("message")
                    content = message.get("content", "") if isinstance(message, dict) else ""
                    if not isinstance(content, str):
                        raise ProviderResponseError(
                            self.provider_id, "POST /api/chat: message.content is not a string"
                        )
                    if content:
                        yield GenerationChunk(content=content)
                    if payload.get("done") is True:
                        yield GenerationChunk(content="", finish_reason="stop")
                        return
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(self.provider_id, str(exc)) from exc
        except httpx.RequestError as exc:
            raise ProviderUnreachableError(self.provider_id, str(exc)) from exc

    def _request_json(
        self, method: str, path: str, *, json_body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        url = f"{self._endpoint.base_url}{path}"
        return fetch_json(
            self._client,
            method,
            url,
            provider_id=self.provider_id,
            timeout_seconds=self._endpoint.timeout_seconds,
            json_body=json_body,
        )

    def _descriptor_from_entry(
        self,
        entry: dict[str, Any],
        *,
        entry_label: str,
        verbatim_model_id: str | None = None,
    ) -> ModelDescriptor:
        if verbatim_model_id is not None:
            model_id = verbatim_model_id
        else:
            raw_name = entry.get("name")
            if not isinstance(raw_name, str) or not raw_name.strip():
                raise ProviderResponseError(
                    self.provider_id, f"{entry_label}: missing model identifier ('name')"
                )
            model_id = raw_name

        size = entry.get("size")
        size_bytes = (
            size if isinstance(size, int) and not isinstance(size, bool) and size >= 0 else None
        )
        digest = entry.get("digest")
        digest_value = digest if isinstance(digest, str) and digest else None

        return ModelDescriptor(
            model_id=model_id,
            provider_id=self.provider_id,
            size_bytes=size_bytes,
            digest=digest_value,
            modified_at=_parse_timestamp(entry.get("modified_at")),
            capabilities=self._capabilities_from_entry(entry),
            attributes=_attributes_from_entry(entry),
        )

    @staticmethod
    def _capabilities_from_entry(entry: dict[str, Any]) -> ModelCapabilities:
        raw_capabilities = entry.get("capabilities")
        if not isinstance(raw_capabilities, list):
            # No list reported: every capability stays UNKNOWN.  Absence of a
            # list is not evidence that a capability is unsupported.
            return ModelCapabilities()
        present = {item for item in raw_capabilities if isinstance(item, str)}
        states = {
            capability: (
                CapabilityState.SUPPORTED
                if provider_name in present
                else CapabilityState.UNSUPPORTED
            )
            for provider_name, capability in _CAPABILITY_MAP.items()
        }
        return ModelCapabilities(capabilities=states)

    def _health(self, status: HealthStatus, started: float, message: str | None) -> ProviderHealth:
        latency_ms = round((time.perf_counter() - started) * 1000, 3)
        redacted = redact_text(message)[:_HEALTH_MESSAGE_LIMIT] if message else None
        return ProviderHealth(
            status=status,
            checked_at=datetime.now(UTC),
            latency_ms=latency_ms,
            message=redacted,
        )


def _attributes_from_entry(entry: dict[str, Any]) -> dict[str, str]:
    attributes: dict[str, str] = {}
    raw_details = entry.get("details")
    if isinstance(raw_details, dict):
        for key in _ATTRIBUTE_DETAIL_KEYS:
            value = raw_details.get(key)
            if isinstance(value, str) and value:
                attributes[key] = value
            elif isinstance(value, int) and not isinstance(value, bool):
                attributes[key] = str(value)
    raw_capabilities = entry.get("capabilities")
    if isinstance(raw_capabilities, list):
        present = [item for item in raw_capabilities if isinstance(item, str)]
        if present:
            attributes["capabilities"] = ",".join(present)
    return attributes


def _parse_timestamp(value: object) -> datetime | None:
    """Parse an Ollama timestamp, tolerating extra fractional-second digits.

    Ollama emits timestamps such as ``2026-10-10T22:46:59.6546659-04:00``
    whose fractional part can exceed the six digits ``fromisoformat`` accepts;
    the extra digits are truncated.  Timestamps are display-only metadata, so
    an unparseable value is reported as ``None`` instead of failing discovery.
    """
    if not isinstance(value, str) or not value.strip():
        return None
    candidate = _FRACTIONAL_SECONDS.sub(r"\1", value.strip())
    try:
        return datetime.fromisoformat(candidate)
    except ValueError:
        return None

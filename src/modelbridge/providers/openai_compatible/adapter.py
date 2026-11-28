"""Generic OpenAI-compatible provider adapter (Phase 5).

Endpoint used - the OpenAI HTTP API's documented model listing, and nothing
else:

* ``GET {base_url}/models`` - the model list; the same request doubles as the
  health probe.  ``base_url`` is the OpenAI API root exactly as an OpenAI
  client would use it, including the ``/v1`` segment when the server mounts
  the API there (the documented default is LM Studio's
  ``http://127.0.0.1:1234/v1``; llama.cpp and vLLM serve ``/v1`` as well).

Deliberately **not** used: ``GET {base_url}/models/{id}`` (single-model
retrieve).  Local servers do not uniformly implement it, so
:meth:`OpenAICompatibleProviderAdapter.describe_model` reads the list and
matches the identifier verbatim instead of assuming the route exists.

Capability mapping: the models list carries no capability data, so every
capability stays :attr:`CapabilityState.UNKNOWN` - ModelBridge never infers
support from a model's name or from the endpoint type.  An OpenAI-compatible
endpoint is therefore reported as compatible with limitations, never as
"verified capability support".

Loopback-first credential policy (decision 0006):

* loopback endpoints (``localhost``, loopback IP addresses, and the
  unspecified address ``0.0.0.0``/``::`` which connect to the local machine)
  work without credentials;
* a non-loopback endpoint requires a credential: :meth:`discover` sets
  ``credential_required`` (the compatibility engine blocks a profile without a
  ``credential_ref``) and the adapter refuses to send any request without an
  ``api_key``.  The key is an in-memory value used only to build an
  ``Authorization: Bearer`` header; it is never stored, serialized or logged,
  and the redaction layer additionally strips bearer tokens from any message.

Error taxonomy: identical to the Ollama adapter.  ``health_check`` maps
connection problems onto :class:`HealthStatus` values instead of raising;
``list_models``/``describe_model`` raise the typed errors of
:mod:`modelbridge.core.errors`; ``describe_model`` raises
:class:`UnknownModelError` for identifiers the server does not list.
"""

from __future__ import annotations

import ipaddress
import json
import time
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from typing import Any, ClassVar
from urllib.parse import urlsplit

import httpx

from modelbridge.contracts.provider_v1 import (
    EndpointConfig,
    HealthStatus,
    ModelDescriptor,
    ProviderDescriptor,
    ProviderHealth,
    ProviderType,
)
from modelbridge.core.errors import (
    ProviderError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnreachableError,
    UnknownModelError,
)
from modelbridge.providers.base import GenerationChunk, GenerationResult
from modelbridge.providers.http import fetch_json, fetch_text
from modelbridge.security.redaction import redact_text

DEFAULT_BASE_URL = "http://127.0.0.1:1234/v1"
"""Default endpoint: LM Studio's documented listen address and API root.

Override it per connection profile or with ``--endpoint`` for other servers
(llama.cpp commonly listens on ``http://127.0.0.1:8080/v1``, vLLM on
``http://127.0.0.1:8000/v1``).  A default is only a convenience; it is not a
claim that such a server is running.
"""

_HEALTH_MAX_BYTES = 4096
_HEALTH_MESSAGE_LIMIT = 2048

_CREDENTIAL_REQUIRED_MESSAGE = (
    "this endpoint is not on loopback, so it is treated as remote; requests "
    "require a credential reference (secure credential storage arrives with "
    "SecureCore, Phase 8)"
)


class OpenAICompatibleProviderAdapter:
    """Provider adapter for local OpenAI-compatible servers.

    Expected failures are returned as data (``health_check`` produces a
    :class:`ProviderHealth`), request failures raise the typed provider errors,
    and a non-loopback endpoint without a credential is refused before any
    request is made.
    """

    provider_id: ClassVar[str] = "openai-compatible"
    display_name: ClassVar[str] = "OpenAI-compatible server"
    provider_type: ClassVar[ProviderType] = ProviderType.OPENAI_COMPATIBLE

    def __init__(
        self,
        *,
        endpoint: EndpointConfig | None = None,
        client: httpx.Client | None = None,
        api_key: str | None = None,
    ) -> None:
        self._endpoint = (
            endpoint if endpoint is not None else EndpointConfig(base_url=DEFAULT_BASE_URL)
        )
        self._client = client if client is not None else httpx.Client()
        self._api_key = api_key or None

    @property
    def endpoint(self) -> EndpointConfig:
        """The endpoint configuration this adapter instance talks to."""
        return self._endpoint

    @property
    def requires_credential(self) -> bool:
        """True when the endpoint is not loopback (decision 0006)."""
        return not is_loopback_endpoint(self._endpoint.base_url)

    def discover(self) -> ProviderDescriptor:
        return ProviderDescriptor(
            provider_id=self.provider_id,
            display_name=self.display_name,
            provider_type=self.provider_type,
            endpoint=self._endpoint,
            credential_required=self.requires_credential,
            limitations=(
                "the models list reports no capability data; model capabilities "
                "stay unknown until verified",
                "model detail is read from the models list; no per-model retrieve "
                "endpoint is assumed",
            ),
        )

    def health_check(self) -> ProviderHealth:
        started = time.perf_counter()
        if self.requires_credential and self._api_key is None:
            return self._health(HealthStatus.MISCONFIGURED, started, _CREDENTIAL_REQUIRED_MESSAGE)
        url = f"{self._endpoint.base_url}/models"
        try:
            body = fetch_text(
                self._client,
                "GET",
                url,
                provider_id=self.provider_id,
                timeout_seconds=self._endpoint.timeout_seconds,
                max_bytes=_HEALTH_MAX_BYTES,
                headers=self._headers(),
            )
        except ProviderTimeoutError as exc:
            return self._health(HealthStatus.TIMEOUT, started, str(exc))
        except ProviderUnreachableError as exc:
            return self._health(HealthStatus.UNREACHABLE, started, str(exc))
        except ProviderResponseError as exc:
            if exc.status_code in {401, 403}:
                return self._health(HealthStatus.AUTH_FAILED, started, str(exc))
            return self._health(HealthStatus.MISCONFIGURED, started, str(exc))
        message: str | None = None
        if not _looks_like_models_list(body):
            message = (
                "the endpoint responded but the body is not an OpenAI-compatible "
                "models list; verify that the base URL is the server's OpenAI API "
                "root (for example http://127.0.0.1:1234/v1)"
            )
        return self._health(HealthStatus.REACHABLE, started, message)

    def list_models(self) -> list[ModelDescriptor]:
        payload = self._request_json("GET", "/models")
        raw_models = payload.get("data")
        if not isinstance(raw_models, list):
            raise ProviderResponseError(
                self.provider_id, "GET /models: response has no 'data' list"
            )
        models: list[ModelDescriptor] = []
        for index, entry in enumerate(raw_models):
            if not isinstance(entry, dict):
                raise ProviderResponseError(
                    self.provider_id, f"GET /models: data[{index}] is not an object"
                )
            raw_id = entry.get("id")
            if not isinstance(raw_id, str) or not raw_id.strip():
                raise ProviderResponseError(
                    self.provider_id, f"GET /models: data[{index}] has no model identifier ('id')"
                )
            models.append(
                ModelDescriptor(
                    model_id=raw_id,
                    provider_id=self.provider_id,
                    attributes=_attributes_from_entry(entry),
                )
            )
        return models

    def describe_model(self, model_id: str) -> ModelDescriptor:
        for model in self.list_models():
            if model.model_id == model_id:
                return model
        raise UnknownModelError(self.provider_id, model_id)

    def generate(
        self,
        *,
        model_id: str,
        messages: Sequence[dict[str, str]],
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> GenerationResult:
        """Generate a chat completion through the OpenAI-compatible chat route."""
        started = time.perf_counter()
        body: dict[str, Any] = {
            "model": model_id,
            "messages": list(messages),
            "stream": False,
        }
        if temperature is not None:
            body["temperature"] = temperature
        if max_tokens is not None:
            body["max_tokens"] = max_tokens

        payload = self._request_json("POST", "/chat/completions", json_body=body)
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ProviderResponseError(
                self.provider_id,
                "POST /chat/completions: response has no choices list",
            )
        choice = choices[0]
        if not isinstance(choice, dict):
            raise ProviderResponseError(
                self.provider_id,
                "POST /chat/completions: choices[0] is not an object",
            )
        message = choice.get("message")
        content = message.get("content", "") if isinstance(message, dict) else ""
        if not isinstance(content, str):
            raise ProviderResponseError(
                self.provider_id,
                "POST /chat/completions: message.content is not a string",
            )

        usage = payload.get("usage")
        prompt_tokens = 0
        completion_tokens = 0
        if isinstance(usage, dict):
            prompt = usage.get("prompt_tokens")
            completion = usage.get("completion_tokens")
            if isinstance(prompt, int) and not isinstance(prompt, bool) and prompt >= 0:
                prompt_tokens = prompt
            if isinstance(completion, int) and not isinstance(completion, bool) and completion >= 0:
                completion_tokens = completion

        finish_reason = choice.get("finish_reason")
        if not isinstance(finish_reason, str) or not finish_reason:
            finish_reason = "stop"
        return GenerationResult(
            content=content,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=round((time.perf_counter() - started) * 1000, 3),
            finish_reason=finish_reason,
        )

    def stream_generate(
        self,
        *,
        model_id: str,
        messages: Sequence[dict[str, str]],
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> Iterator[GenerationChunk]:
        """Yield OpenAI-compatible Server-Sent Events from chat/completions."""
        if self.requires_credential and self._api_key is None:
            raise ProviderError(self.provider_id, _CREDENTIAL_REQUIRED_MESSAGE)

        body: dict[str, Any] = {
            "model": model_id,
            "messages": list(messages),
            "stream": True,
        }
        if temperature is not None:
            body["temperature"] = temperature
        if max_tokens is not None:
            body["max_tokens"] = max_tokens

        url = f"{self._endpoint.base_url}/chat/completions"
        try:
            with self._client.stream(
                "POST",
                url,
                json=body,
                timeout=self._endpoint.timeout_seconds,
                headers=self._headers(),
            ) as response:
                if response.status_code >= 400:
                    raise ProviderResponseError(
                        self.provider_id,
                        f"POST /chat/completions: HTTP {response.status_code}",
                        status_code=response.status_code,
                    )
                for line in response.iter_lines():
                    if not line:
                        continue
                    if line.startswith("data:"):
                        line = line[5:].strip()
                    if line == "[DONE]":
                        yield GenerationChunk(content="", finish_reason="stop")
                        return
                    try:
                        payload = json.loads(line)
                    except json.JSONDecodeError as exc:
                        raise ProviderResponseError(
                            self.provider_id,
                            "POST /chat/completions: invalid streaming JSON",
                        ) from exc
                    if not isinstance(payload, dict):
                        raise ProviderResponseError(
                            self.provider_id,
                            "POST /chat/completions: streaming response is not an object",
                        )
                    choices = payload.get("choices")
                    if not isinstance(choices, list) or not choices:
                        continue
                    choice = choices[0]
                    if not isinstance(choice, dict):
                        continue
                    delta = choice.get("delta")
                    content = delta.get("content", "") if isinstance(delta, dict) else ""
                    if not isinstance(content, str):
                        raise ProviderResponseError(
                            self.provider_id,
                            "POST /chat/completions: delta.content is not a string",
                        )
                    finish_reason = choice.get("finish_reason")
                    if content:
                        yield GenerationChunk(
                            content=content,
                            finish_reason=(
                                finish_reason if isinstance(finish_reason, str) else None
                            ),
                        )
                    elif isinstance(finish_reason, str) and finish_reason:
                        yield GenerationChunk(content="", finish_reason=finish_reason)
                        return
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(self.provider_id, str(exc)) from exc
        except httpx.TransportError as exc:
            raise ProviderUnreachableError(self.provider_id, str(exc)) from exc

    def _headers(self) -> dict[str, str]:
        if self._api_key is None:
            return {}
        return {"Authorization": f"Bearer {self._api_key}"}

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if self.requires_credential and self._api_key is None:
            raise ProviderError(self.provider_id, _CREDENTIAL_REQUIRED_MESSAGE)
        url = f"{self._endpoint.base_url}{path}"
        return fetch_json(
            self._client,
            method,
            url,
            provider_id=self.provider_id,
            timeout_seconds=self._endpoint.timeout_seconds,
            headers=self._headers(),
            json_body=json_body,
        )

    def _health(self, status: HealthStatus, started: float, message: str | None) -> ProviderHealth:
        latency_ms = round((time.perf_counter() - started) * 1000, 3)
        redacted = redact_text(message)[:_HEALTH_MESSAGE_LIMIT] if message else None
        return ProviderHealth(
            status=status,
            checked_at=datetime.now(UTC),
            latency_ms=latency_ms,
            message=redacted,
        )


def is_loopback_endpoint(base_url: str) -> bool:
    """Return True when *base_url* points at the local machine.

    Loopback (``localhost``, ``127.0.0.0/8``, ``::1``) and the unspecified
    address (``0.0.0.0``, ``::`` - connecting to it reaches the local machine)
    count as local.  Anything unparseable counts as remote, so the credential
    requirement fails closed.
    """
    hostname = urlsplit(base_url).hostname
    if hostname is None:
        return False
    host = hostname.lower().rstrip(".")
    if host == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_unspecified


def _looks_like_models_list(body: str) -> bool:
    """True when *body* parses as a JSON object with a ``data`` list."""
    try:
        decoded = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return False
    return isinstance(decoded, dict) and isinstance(decoded.get("data"), list)


def _attributes_from_entry(entry: dict[str, Any]) -> dict[str, str]:
    attributes: dict[str, str] = {}
    owned_by = entry.get("owned_by")
    if isinstance(owned_by, str) and owned_by:
        attributes["owned_by"] = owned_by
    return attributes

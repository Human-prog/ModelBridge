"""Bounded HTTP request helpers shared by provider adapters.

Provider adapters do not use ``httpx`` directly for discovery traffic; they
call these helpers, which enforce the collaboration rules from the threat
model (``docs/security/THREAT_MODEL.md``):

* every request uses the explicit timeout from the endpoint configuration;
* response bodies are read with a byte cap so a hostile or broken server
  cannot exhaust memory (threat ``T7``);
* connection-level failures are normalised into the typed errors of
  :mod:`modelbridge.core.errors`, and every message is redacted before it is
  attached to an exception.

``httpx`` was chosen over ``urllib.request`` deliberately: it separates
connect/read timeouts, verifies TLS by default, and provides
``httpx.MockTransport`` so the unit tests exercise this code path with real
request/response objects instead of monkeypatched functions (see ADR-0003).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import httpx

from modelbridge.core.errors import (
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnreachableError,
)
from modelbridge.security.redaction import redact_text, redact_url

DEFAULT_MAX_BYTES = 2 * 1024 * 1024
"""Upper bound for a single response body (2 MiB); provider discovery
payloads are far smaller, everything beyond that is treated as a defect."""


def _request_label(method: str, url: str) -> str:
    return f"{method} {redact_url(url)}"


def _detail_from_exception(exc: httpx.HTTPError) -> str:
    text = redact_text(str(exc)).strip()
    return text or type(exc).__name__


def fetch_bytes(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    provider_id: str,
    timeout_seconds: float,
    max_bytes: int = DEFAULT_MAX_BYTES,
    json_body: dict[str, Any] | None = None,
    headers: Mapping[str, str] | None = None,
) -> tuple[int, bytes]:
    """Perform one HTTP request and return ``(status_code, body_bytes)``.

    ``headers`` carries per-request headers (for example an ``Authorization``
    header built from an in-memory credential).  Header values are never
    logged; error messages go through :func:`redact_text`, which strips bearer
    tokens.

    ``status_code >= 400`` is reported as a :class:`ProviderResponseError`
    carrying ``status_code`` so callers can distinguish ``404`` responses.

    Raises:
        ProviderTimeoutError: on connect/read/pool timeouts.
        ProviderUnreachableError: on connection or transport failures.
        ProviderResponseError: on oversized bodies, non-2xx status, or other
            HTTP protocol failures.
    """
    label = _request_label(method, url)
    try:
        with client.stream(
            method, url, json=json_body, timeout=timeout_seconds, headers=headers
        ) as response:
            status_code = response.status_code
            total = 0
            chunks: list[bytes] = []
            for chunk in response.iter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise ProviderResponseError(
                        provider_id,
                        f"{label}: response exceeds the {max_bytes}-byte limit",
                    )
                chunks.append(chunk)
            body = b"".join(chunks)
    except httpx.TimeoutException as exc:
        raise ProviderTimeoutError(provider_id, f"{label}: {_detail_from_exception(exc)}") from exc
    except httpx.TransportError as exc:
        raise ProviderUnreachableError(
            provider_id, f"{label}: {_detail_from_exception(exc)}"
        ) from exc
    except httpx.HTTPError as exc:
        raise ProviderResponseError(provider_id, f"{label}: {_detail_from_exception(exc)}") from exc
    if status_code >= 400:
        raise ProviderResponseError(
            provider_id, f"{label}: HTTP {status_code}", status_code=status_code
        )
    return status_code, body


def fetch_json(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    provider_id: str,
    timeout_seconds: float,
    max_bytes: int = DEFAULT_MAX_BYTES,
    json_body: dict[str, Any] | None = None,
    headers: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Fetch *url* and parse the body as a JSON object.

    Raises:
        ProviderTimeoutError, ProviderUnreachableError, ProviderResponseError:
            as described for :func:`fetch_bytes`, plus JSON parse failures and
            bodies that are not JSON objects.
    """
    _status, body = fetch_bytes(
        client,
        method,
        url,
        provider_id=provider_id,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
        json_body=json_body,
        headers=headers,
    )
    label = _request_label(method, url)
    try:
        decoded = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ProviderResponseError(
            provider_id, f"{label}: response is not valid JSON ({type(exc).__name__})"
        ) from exc
    if not isinstance(decoded, dict):
        raise ProviderResponseError(
            provider_id,
            f"{label}: expected a JSON object, got {type(decoded).__name__}",
        )
    return decoded


def fetch_text(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    provider_id: str,
    timeout_seconds: float,
    max_bytes: int = DEFAULT_MAX_BYTES,
    headers: Mapping[str, str] | None = None,
) -> str:
    """Fetch *url* and decode the body as UTF-8 text.

    Raises:
        ProviderTimeoutError, ProviderUnreachableError, ProviderResponseError:
            as described for :func:`fetch_bytes`, plus decode failures.
    """
    _status, body = fetch_bytes(
        client,
        method,
        url,
        provider_id=provider_id,
        timeout_seconds=timeout_seconds,
        max_bytes=max_bytes,
        headers=headers,
    )
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError as exc:
        label = _request_label(method, url)
        raise ProviderResponseError(provider_id, f"{label}: response is not valid UTF-8") from exc

"""Unit tests for the bounded HTTP helpers (``modelbridge.providers.http``).

The helpers are exercised through ``httpx.MockTransport``, so the real request
construction, streaming read, byte cap and error mapping run in-process with no
network access.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from modelbridge.core.errors import (
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnreachableError,
)
from modelbridge.providers.http import fetch_bytes, fetch_json, fetch_text

PROVIDER_ID = "test-provider"

Handler = Callable[[httpx.Request], httpx.Response]


def make_client(handler: Handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_success_returns_status_and_body() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == "/api/tags"
        return httpx.Response(200, content=b'{"models": []}')

    status, body = fetch_bytes(
        make_client(handler),
        "GET",
        "http://example.test/api/tags",
        provider_id=PROVIDER_ID,
        timeout_seconds=1.0,
    )
    assert status == 200
    assert body == b'{"models": []}'


def test_post_sends_json_body() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert json.loads(request.read()) == {"model": "qwen2.5-coder:7b"}
        return httpx.Response(200, json={"capabilities": ["tools"]})

    payload = fetch_json(
        make_client(handler),
        "POST",
        "http://example.test/api/show",
        provider_id=PROVIDER_ID,
        timeout_seconds=1.0,
        json_body={"model": "qwen2.5-coder:7b"},
    )
    assert payload == {"capabilities": ["tools"]}


def test_http_error_status_carries_status_code() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model not found"})

    with pytest.raises(ProviderResponseError) as excinfo:
        fetch_json(
            make_client(handler),
            "GET",
            "http://example.test/api/show",
            provider_id=PROVIDER_ID,
            timeout_seconds=1.0,
        )
    assert excinfo.value.status_code == 404
    assert "HTTP 404" in str(excinfo.value)


def test_invalid_json_is_rejected() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"this is not json")

    with pytest.raises(ProviderResponseError, match="not valid JSON"):
        fetch_json(
            make_client(handler),
            "GET",
            "http://example.test/api/tags",
            provider_id=PROVIDER_ID,
            timeout_seconds=1.0,
        )


def test_json_array_is_rejected() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"[1, 2, 3]")

    with pytest.raises(ProviderResponseError, match="expected a JSON object"):
        fetch_json(
            make_client(handler),
            "GET",
            "http://example.test/api/tags",
            provider_id=PROVIDER_ID,
            timeout_seconds=1.0,
        )


def test_oversized_body_is_rejected() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 64)

    with pytest.raises(ProviderResponseError, match="exceeds"):
        fetch_bytes(
            make_client(handler),
            "GET",
            "http://example.test/",
            provider_id=PROVIDER_ID,
            timeout_seconds=1.0,
            max_bytes=32,
        )


def test_connection_error_maps_to_unreachable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(ProviderUnreachableError, match="connection refused"):
        fetch_bytes(
            make_client(handler),
            "GET",
            "http://127.0.0.1:1/",
            provider_id=PROVIDER_ID,
            timeout_seconds=1.0,
        )


def test_connect_timeout_maps_to_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("connect timed out", request=request)

    with pytest.raises(ProviderTimeoutError, match="connect timed out"):
        fetch_bytes(
            make_client(handler),
            "GET",
            "http://example.test/",
            provider_id=PROVIDER_ID,
            timeout_seconds=1.0,
        )


def test_read_timeout_maps_to_timeout() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("read timed out", request=request)

    with pytest.raises(ProviderTimeoutError, match="read timed out"):
        fetch_bytes(
            make_client(handler),
            "GET",
            "http://example.test/",
            provider_id=PROVIDER_ID,
            timeout_seconds=1.0,
        )


def test_exception_detail_is_redacted() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(
            "failed with Authorization: Bearer abcdefghijklmnop", request=request
        )

    with pytest.raises(ProviderUnreachableError) as excinfo:
        fetch_bytes(
            make_client(handler),
            "GET",
            "http://example.test/",
            provider_id=PROVIDER_ID,
            timeout_seconds=1.0,
        )
    message = str(excinfo.value)
    assert "abcdefghijklmnop" not in message
    assert "[REDACTED]" in message


def test_fetch_text_decodes_utf8() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"Ollama is running")

    text = fetch_text(
        make_client(handler),
        "GET",
        "http://example.test/",
        provider_id=PROVIDER_ID,
        timeout_seconds=1.0,
    )
    assert text == "Ollama is running"


def test_fetch_text_rejects_invalid_utf8() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"\xff\xfe\xfa")

    with pytest.raises(ProviderResponseError, match="UTF-8"):
        fetch_text(
            make_client(handler),
            "GET",
            "http://example.test/",
            provider_id=PROVIDER_ID,
            timeout_seconds=1.0,
        )


def test_request_labels_do_not_leak_url_credentials() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(ProviderUnreachableError) as excinfo:
        fetch_bytes(
            make_client(handler),
            "GET",
            "http://user:hunter2@example.test/api",
            provider_id=PROVIDER_ID,
            timeout_seconds=1.0,
        )
    message = str(excinfo.value)
    assert "hunter2" not in message
    assert "http://example.test/api" in message


def test_json_loads_accepts_utf8_bytes() -> None:
    """Sanity check that the helper relies on stdlib JSON byte handling."""

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b'{"key": "v\\u00e4lue"}')

    payload: dict[str, Any] = fetch_json(
        make_client(handler),
        "GET",
        "http://example.test/api",
        provider_id=PROVIDER_ID,
        timeout_seconds=1.0,
    )
    assert payload == {"key": "v\u00e4lue"}

"""Unit tests for the OpenAI-compatible provider adapter (Phase 5).

All HTTP traffic goes through ``httpx.MockTransport``; payloads mirror the
documented OpenAI models-list shape (``{"object": "list", "data": [...]}``)
that LM Studio, llama.cpp, vLLM and Ollama's ``/v1`` layer return.

Converted from the pytest-based ``tests/unit/test_openai_compatible_adapter.py``
to stdlib unittest because pytest is not installed in this environment.
"""

from __future__ import annotations

import re
import unittest
from collections.abc import Callable, Mapping
from typing import Any

import httpx
from pydantic import ValidationError

from modelbridge.contracts.provider_v1 import (
    CapabilityState,
    EndpointConfig,
    HealthStatus,
    ModelCapability,
    ProviderType,
)
from modelbridge.core.errors import (
    ProviderError,
    ProviderResponseError,
    UnknownModelError,
)
from modelbridge.providers.openai_compatible.adapter import (
    DEFAULT_BASE_URL,
    OpenAICompatibleProviderAdapter,
    is_loopback_endpoint,
)

Handler = Callable[[httpx.Request], httpx.Response]

_LOCAL_URL = "http://127.0.0.1:1234/v1"

_MODELS_PAYLOAD: dict[str, Any] = {
    "object": "list",
    "data": [
        {
            "id": "Library/Some:Model-Q4_K_M",
            "object": "model",
            "created": 1730000000,
            "owned_by": "organization_owner",
        },
        {
            "id": "phi4-mini:latest",
            "object": "model",
            "created": 1730000001,
            "owned_by": "library",
        },
    ],
}


def make_adapter(
    handler: Handler,
    *,
    base_url: str = _LOCAL_URL,
    api_key: str | None = None,
) -> OpenAICompatibleProviderAdapter:
    return OpenAICompatibleProviderAdapter(
        endpoint=EndpointConfig(base_url=base_url),
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        api_key=api_key,
    )


def json_handler(payload: Mapping[str, object], status: int = 200) -> Handler:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=payload)

    return handler


def text_handler(text: str, status: int = 200) -> Handler:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text=text)

    return handler


class TestLoopbackDetection(unittest.TestCase):
    def test_loopback_addresses(self) -> None:
        for base_url in [
            "http://127.0.0.1:1234/v1",
            "http://127.8.8.8:1234",
            "http://localhost:1234/v1",
            "http://LOCALHOST:1234/v1",
            "http://localhost.:1234/v1",
            "http://[::1]:1234/v1",
            "http://0.0.0.0:1234/v1",
            "https://127.0.0.1",
        ]:
            with self.subTest(base_url=base_url):
                self.assertTrue(is_loopback_endpoint(base_url))

    def test_remote_addresses(self) -> None:
        for base_url in [
            "http://192.168.1.50:1234/v1",
            "http://10.0.0.7:8080/v1",
            "http://api.example.com/v1",
            "http://localhost.example.com/v1",
            "http://127.0.0.1.example.com/v1",
        ]:
            with self.subTest(base_url=base_url):
                self.assertFalse(is_loopback_endpoint(base_url))

    def test_unparseable_hostname_fails_closed(self) -> None:
        self.assertFalse(is_loopback_endpoint("not a url"))


class TestDiscover(unittest.TestCase):
    def test_loopback_endpoint_needs_no_credential(self) -> None:
        adapter = make_adapter(json_handler(_MODELS_PAYLOAD))
        descriptor = adapter.discover()
        self.assertEqual(descriptor.provider_id, "openai-compatible")
        self.assertIs(descriptor.provider_type, ProviderType.OPENAI_COMPATIBLE)
        self.assertFalse(descriptor.credential_required)
        self.assertEqual(descriptor.endpoint.base_url, _LOCAL_URL)
        self.assertEqual(len(descriptor.limitations), 2)

    def test_remote_endpoint_requires_a_credential(self) -> None:
        adapter = make_adapter(
            json_handler(_MODELS_PAYLOAD), base_url="http://192.168.1.50:1234/v1"
        )
        self.assertTrue(adapter.discover().credential_required)

    def test_default_endpoint_is_loopback(self) -> None:
        self.assertTrue(is_loopback_endpoint(DEFAULT_BASE_URL))


class TestHealthCheck(unittest.TestCase):
    def test_reachable_models_list(self) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, json=_MODELS_PAYLOAD)

        health = make_adapter(handler).health_check()
        self.assertIs(health.status, HealthStatus.REACHABLE)
        self.assertIsNone(health.message)
        self.assertIsNotNone(health.latency_ms)
        self.assertEqual(seen[0].url.path, "/v1/models")
        self.assertNotIn("Authorization", seen[0].headers)

    def test_responds_but_not_a_models_list_is_a_warning(self) -> None:
        health = make_adapter(text_handler("<html>hello</html>")).health_check()
        self.assertIs(health.status, HealthStatus.REACHABLE)
        message = health.message
        assert message is not None
        self.assertIn("not an OpenAI-compatible", message)

    def test_json_body_without_data_list_is_a_warning(self) -> None:
        health = make_adapter(json_handler({"status": "ok"})).health_check()
        self.assertIs(health.status, HealthStatus.REACHABLE)
        message = health.message
        assert message is not None
        self.assertIn("not an OpenAI-compatible", message)

    def test_http_error_status_401_is_auth_failed(self) -> None:
        health = make_adapter(text_handler("nope", status=401)).health_check()
        self.assertIs(health.status, HealthStatus.AUTH_FAILED)

    def test_http_error_status_403_is_auth_failed(self) -> None:
        health = make_adapter(text_handler("nope", status=403)).health_check()
        self.assertIs(health.status, HealthStatus.AUTH_FAILED)

    def test_http_error_status_404_is_misconfigured(self) -> None:
        health = make_adapter(text_handler("nope", status=404)).health_check()
        self.assertIs(health.status, HealthStatus.MISCONFIGURED)

    def test_http_error_status_500_is_misconfigured(self) -> None:
        health = make_adapter(text_handler("nope", status=500)).health_check()
        self.assertIs(health.status, HealthStatus.MISCONFIGURED)

    def test_connection_failure_is_unreachable(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("refused", request=request)

        health = make_adapter(handler).health_check()
        self.assertIs(health.status, HealthStatus.UNREACHABLE)
        self.assertIsNotNone(health.message)

    def test_timeout_is_reported_as_timeout(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectTimeout("slow", request=request)

        health = make_adapter(handler).health_check()
        self.assertIs(health.status, HealthStatus.TIMEOUT)

    def test_remote_endpoint_without_key_is_refused_without_a_request(self) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, json=_MODELS_PAYLOAD)

        adapter = make_adapter(handler, base_url="http://192.168.1.50:1234/v1")
        health = adapter.health_check()
        self.assertIs(health.status, HealthStatus.MISCONFIGURED)
        message = health.message
        assert message is not None
        self.assertIn("not on loopback", message)
        self.assertEqual(seen, [])

    def test_loopback_endpoint_with_key_sends_bearer(self) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, json=_MODELS_PAYLOAD)

        health = make_adapter(handler, api_key="local-dummy-key").health_check()
        self.assertIs(health.status, HealthStatus.REACHABLE)
        self.assertEqual(seen[0].headers["Authorization"], "Bearer local-dummy-key")


class TestListModels(unittest.TestCase):
    def test_models_are_verbatim_with_display_attributes(self) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, json=_MODELS_PAYLOAD)

        models = make_adapter(handler).list_models()
        self.assertEqual(seen[0].url.path, "/v1/models")
        self.assertEqual(
            [model.model_id for model in models],
            ["Library/Some:Model-Q4_K_M", "phi4-mini:latest"],
        )
        self.assertEqual(models[0].provider_id, "openai-compatible")
        self.assertEqual(models[0].attributes, {"owned_by": "organization_owner"})
        self.assertEqual(models[1].attributes, {"owned_by": "library"})

    def test_capabilities_stay_unknown(self) -> None:
        models = make_adapter(json_handler(_MODELS_PAYLOAD)).list_models()
        for model in models:
            for capability in ModelCapability:
                self.assertIs(model.capabilities.state_of(capability), CapabilityState.UNKNOWN)

    def test_empty_list_is_valid(self) -> None:
        self.assertEqual(
            make_adapter(json_handler({"object": "list", "data": []})).list_models(),
            [],
        )

    def test_malformed_payload_no_data_list(self) -> None:
        with self.assertRaises(ProviderResponseError) as cm:
            make_adapter(json_handler({"object": "list"})).list_models()
        self.assertIn("no 'data' list", str(cm.exception))

    def test_malformed_payload_data_not_a_list(self) -> None:
        with self.assertRaises(ProviderResponseError) as cm:
            make_adapter(json_handler({"object": "list", "data": {"id": "x"}})).list_models()
        self.assertIn("no 'data' list", str(cm.exception))

    def test_malformed_payload_data_item_not_object(self) -> None:
        with self.assertRaises(ProviderResponseError) as cm:
            make_adapter(json_handler({"object": "list", "data": ["not-an-object"]})).list_models()
        self.assertIn("is not an object", str(cm.exception))

    def test_malformed_payload_no_model_id(self) -> None:
        with self.assertRaises(ProviderResponseError) as cm:
            make_adapter(
                json_handler({"object": "list", "data": [{"object": "model"}]})
            ).list_models()
        self.assertIn("no model identifier", str(cm.exception))

    def test_malformed_payload_model_id_whitespace(self) -> None:
        with self.assertRaises(ProviderResponseError) as cm:
            make_adapter(
                json_handler({"object": "list", "data": [{"id": "   "}]})
            ).list_models()
        self.assertIn("no model identifier", str(cm.exception))

    def test_malformed_payload_model_id_not_string(self) -> None:
        with self.assertRaises(ProviderResponseError) as cm:
            make_adapter(
                json_handler({"object": "list", "data": [{"id": 7}]})
            ).list_models()
        self.assertIn("no model identifier", str(cm.exception))

    def test_remote_endpoint_without_key_is_refused_without_a_request(self) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, json=_MODELS_PAYLOAD)

        adapter = make_adapter(handler, base_url="http://192.168.1.50:1234/v1")
        with self.assertRaises(ProviderError) as cm:
            adapter.list_models()
        self.assertIn("not on loopback", str(cm.exception))
        self.assertEqual(seen, [])

    def test_remote_endpoint_with_key_sends_bearer(self) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, json=_MODELS_PAYLOAD)

        adapter = make_adapter(
            handler, base_url="http://192.168.1.50:1234/v1", api_key="remote-key"
        )
        models = adapter.list_models()
        self.assertEqual(len(models), 2)
        self.assertEqual(seen[0].headers["Authorization"], "Bearer remote-key")


class TestDescribeModel(unittest.TestCase):
    def test_found_model_is_returned_verbatim(self) -> None:
        models_seen: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            models_seen.append(request.url.path)
            return httpx.Response(200, json=_MODELS_PAYLOAD)

        model = make_adapter(handler).describe_model("Library/Some:Model-Q4_K_M")
        self.assertEqual(model.model_id, "Library/Some:Model-Q4_K_M")
        self.assertEqual(models_seen, ["/v1/models"])

    def test_unknown_model_raises(self) -> None:
        with self.assertRaises(UnknownModelError):
            make_adapter(json_handler(_MODELS_PAYLOAD)).describe_model("missing-model")


class TestSecretHandling(unittest.TestCase):
    def test_userinfo_in_endpoint_is_rejected(self) -> None:
        with self.assertRaises(ValidationError) as cm:
            EndpointConfig(base_url="http://user:secret@127.0.0.1:1234/v1")
        self.assertIn("must not embed credentials", str(cm.exception))

    def test_api_key_never_appears_in_descriptors_or_health(self) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, text="unauthorized")

        adapter = make_adapter(handler, api_key="hunter2-secret-key")
        descriptor = adapter.discover()
        self.assertNotIn("hunter2", descriptor.model_dump_json())
        health = adapter.health_check()
        self.assertIs(health.status, HealthStatus.AUTH_FAILED)
        if health.message is not None:
            self.assertNotIn("hunter2", health.message)

    def test_api_key_never_appears_in_errors(self) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, text="unauthorized")

        adapter = make_adapter(handler, api_key="hunter2-secret-key")
        with self.assertRaises(ProviderResponseError) as cm:
            adapter.list_models()
        self.assertNotIn("hunter2", str(cm.exception))


if __name__ == "__main__":
    unittest.main()

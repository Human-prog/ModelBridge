"""Unit tests for the local API server (Phase 16).

Covers the loopback-only policy, lifecycle, OpenAI-compatible request/response
models, and honest handling of unreachable providers.  No real network is
required: unreachable providers are skipped by the server's own error path,
and the audit log is pointed at a temporary home directory.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import ValidationError

from modelbridge.api.server import (
    DEFAULT_HOST,
    DEFAULT_PORT,
    ChatCompletionRequest,
    ChatCompletionResponse,
    LocalAPIServer,
    ModelListResponse,
)
from modelbridge.permissions import Permission, Scope
from modelbridge.persistence.services import NotFoundError
from modelbridge.providers.base import GenerationChunk, GenerationResult
from tests.fixtures.factories import make_model
from tests.fixtures.fake_adapters import FakeProvider


@pytest.fixture
def isolated_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Point app paths at a temp dir so audit writes stay hermetic."""
    monkeypatch.setenv("MODELBRIDGE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("MODELBRIDGE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MODELBRIDGE_CACHE_DIR", str(tmp_path / "cache"))
    return tmp_path


@pytest.fixture
def running_server(isolated_home: Path) -> Iterator[LocalAPIServer]:
    server = LocalAPIServer(port=0, production_mode=False)
    server.start()
    # Credential operations (integration enable/disable) default to DENY by
    # security policy; allow them on the trusted loopback test server.
    server._authorization_engine.register_policy(
        "api.credential", Permission.ALLOW, {Scope.CREDENTIAL}
    )
    try:
        yield server
    finally:
        server.stop()


def _get(url: str, *, headers: dict[str, str] | None = None) -> tuple[int, bytes, dict[str, str]]:
    request = urllib.request.Request(url, headers=headers or {})  # noqa: S310 - verified loopback HTTP
    with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310 - verified loopback HTTP
        return response.status, response.read(), dict(response.headers)


def _post(url: str, payload: bytes) -> tuple[int, bytes]:
    request = urllib.request.Request(  # noqa: S310 - verified loopback HTTP
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310 - verified loopback HTTP
        return response.status, response.read()


class TestDefaults:
    def test_default_host_is_loopback(self) -> None:
        assert DEFAULT_HOST == "127.0.0.1"

    def test_default_port(self) -> None:
        assert DEFAULT_PORT == 8765

    def test_server_defaults(self, isolated_home: Path) -> None:
        server = LocalAPIServer()
        assert server.host == DEFAULT_HOST
        assert server.port == DEFAULT_PORT
        assert server.is_running is False


class TestLifecycle:
    def test_start_and_stop(self, isolated_home: Path) -> None:
        server = LocalAPIServer(port=0)
        server.start()
        assert server.is_running is True
        server.stop()
        assert server.is_running is False

    def test_start_is_idempotent(self, isolated_home: Path) -> None:
        server = LocalAPIServer(port=0)
        server.start()
        server.start()  # no error, still running
        assert server.is_running is True
        server.stop()

    def test_start_assigns_ephemeral_port(self, isolated_home: Path) -> None:
        server = LocalAPIServer(port=0)
        server.start()
        try:
            assert server.port > 0
            assert server.get_status()["port"] == server.port
        finally:
            server.stop()

    def test_stop_when_not_running_is_noop(self, isolated_home: Path) -> None:
        server = LocalAPIServer(port=0)
        server.stop()  # no error
        assert server.is_running is False

    def test_non_loopback_requires_explicit_opt_in(self, isolated_home: Path) -> None:
        server = LocalAPIServer(host="0.0.0.0", port=0)  # noqa: S104 - testing the refusal
        with pytest.raises(ValueError, match="requires --allow-remote"):
            server.start()
        assert server.is_running is False

    def test_get_status_shape(self, isolated_home: Path) -> None:
        server = LocalAPIServer()
        status = server.get_status()
        assert status["host"] == DEFAULT_HOST
        assert status["port"] == DEFAULT_PORT
        assert status["is_running"] is False
        assert status["loopback_only"] is True
        assert isinstance(status["providers"], list)
        assert status["schema_version"] == 1

    def test_get_status_loopback_flag_reflects_host(self, isolated_home: Path) -> None:
        server = LocalAPIServer(host="0.0.0.0")  # noqa: S104 - exercising the policy flag
        assert server.get_status()["loopback_only"] is False

    def test_ensure_default_tenant_reuses_existing_tenant(self, isolated_home: Path) -> None:
        """Restarting must reuse the local tenant, not fail to create it."""
        first = LocalAPIServer(port=0, production_mode=False)
        first.start()
        try:
            tenant = first.ensure_default_tenant()
            assert tenant.slug == "local"
        finally:
            first.stop()

        second = LocalAPIServer(port=0, production_mode=False)
        try:
            reused = second.ensure_default_tenant()
            assert reused.id == tenant.id
            assert second._default_tenant_id == tenant.id
        finally:
            second.stop()


class _RegistryOnlyProvider(FakeProvider):
    """Provider whose live listing is empty but which can generate."""

    provider_id = "registry-only"

    def __init__(self) -> None:
        super().__init__(models=[])
        self._generated: list[str] = []

    def list_models(self) -> list:
        self.calls.append("list_models")
        return []

    def generate(self, *, model_id, messages, temperature=None, max_tokens=None):
        self._generated.append(model_id)
        return GenerationResult(
            content="registry answer",
            prompt_tokens=1,
            completion_tokens=2,
            latency_ms=1.0,
        )

    def stream_generate(self, *, model_id, messages, temperature=None, max_tokens=None):
        self._generated.append(model_id)
        yield GenerationChunk(content="registry answer")


class _SlowProvider(FakeProvider):
    """Provider that answers after the shared discovery budget."""

    def __init__(self) -> None:
        super().__init__(model=make_model(provider_id="slow", model_id="slow-model"))

    def list_models(self) -> list:
        time.sleep(0.25)
        return super().list_models()


class TestOpenAIModels:
    def test_list_models_is_not_blocked_by_a_slow_provider(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        server = LocalAPIServer()
        server.providers = [_SlowProvider(), FakeProvider()]
        monkeypatch.setattr(server, "_DISCOVERY_BUDGET_SECONDS", 0.05)
        started = time.monotonic()
        response = server.list_models()
        elapsed = time.monotonic() - started
        ids = [model["id"] for model in response.data]
        assert "fake-model" in ids
        assert "slow-model" not in ids
        assert elapsed < 0.5

    def test_list_models_honest_about_unreachable_providers(self, isolated_home: Path) -> None:
        server = LocalAPIServer()
        response = server.list_models()
        assert isinstance(response, ModelListResponse)
        assert response.object == "list"
        assert isinstance(response.data, list)
        # Every listed entry carries the OpenAI facade fields plus provenance.
        for entry in response.data:
            assert entry["object"] == "model"
            assert entry["id"]
            assert entry["owned_by"] == entry["provider_id"]

    def test_list_models_falls_back_to_registry_when_live_is_empty(
        self, isolated_home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        server = LocalAPIServer()
        server.providers = [_RegistryOnlyProvider()]
        monkeypatch.setattr(
            server,
            "stored_models",
            lambda: {
                "data": [
                    {
                        "id": "registry-model",
                        "object": "model",
                        "owned_by": "registry-only",
                        "provider_id": "registry-only",
                        "stale": False,
                        "last_seen_at": "2026-01-01T00:00:00+00:00",
                    }
                ]
            },
        )
        response = server.list_models()
        assert [model["id"] for model in response.data] == ["registry-model"]
        assert response.data[0]["owned_by"] == "registry-only"

    def test_list_response_model_validates_empty(self) -> None:
        response = ModelListResponse(data=[])
        assert response.object == "list"
        assert response.data == []


class TestChatCompletion:
    def test_unknown_model_is_rejected_with_value_error(self, isolated_home: Path) -> None:
        server = LocalAPIServer()
        request = ChatCompletionRequest(
            model="no-such-model-xyz-not-installed",
            messages=[{"role": "user", "content": "hello"}],
        )
        with pytest.raises(ValueError, match="not found or not routeable"):
            server.chat_completion(request)

    def test_chat_completion_falls_back_to_registry_when_live_is_empty(
        self, isolated_home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        provider = _RegistryOnlyProvider()
        server = LocalAPIServer()
        server.providers = [provider]
        monkeypatch.setattr(
            server,
            "stored_models",
            lambda: {
                "data": [
                    {
                        "id": "registry-model",
                        "provider_id": "registry-only",
                        "stale": False,
                    }
                ]
            },
        )
        request = ChatCompletionRequest(
            model="registry-model",
            messages=[{"role": "user", "content": "hello"}],
        )
        response = server.chat_completion(request)
        assert response.choices[0].message.content == "registry answer"
        assert provider._generated == ["registry-model"]

    def test_stream_chat_completion_falls_back_to_registry_when_live_is_empty(
        self, isolated_home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        provider = _RegistryOnlyProvider()
        server = LocalAPIServer()
        server.providers = [provider]
        monkeypatch.setattr(
            server,
            "stored_models",
            lambda: {
                "data": [
                    {
                        "id": "registry-model",
                        "provider_id": "registry-only",
                        "stale": False,
                    }
                ]
            },
        )
        request = ChatCompletionRequest(
            model="registry-model",
            messages=[{"role": "user", "content": "hello"}],
        )
        provider_id, chunks = server.stream_chat_completion(request)
        assert provider_id == "registry-only"
        assert "".join(chunk.content for chunk in chunks) == "registry answer"
        assert provider._generated == ["registry-model"]

    def test_request_requires_model_and_messages(self) -> None:
        # model is required -> ValidationError (intentional missing arg)
        with pytest.raises(ValidationError):
            ChatCompletionRequest(messages=[{"role": "user", "content": "hi"}])  # type: ignore[call-arg]
        # messages is required -> ValidationError (intentional missing arg)
        with pytest.raises(ValidationError):
            ChatCompletionRequest(model="m")  # type: ignore[call-arg]

    def test_request_defaults(self) -> None:
        request = ChatCompletionRequest(
            model="llama3",
            messages=[{"role": "user", "content": "hi"}],
        )
        assert request.temperature is None
        assert request.top_p is None
        assert request.stream is False
        assert request.max_tokens is None

    def test_response_schema_round_trip(self) -> None:
        response = ChatCompletionResponse(
            id="cm-1",
            created=1_700_000_000,
            model="llama3",
            choices=[
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "ok"},
                    "finish_reason": "routed",
                }
            ],
            usage={"prompt_tokens": 2, "completion_tokens": 0, "total_tokens": 2},
        )
        assert response.model == "llama3"
        assert response.choices[0].finish_reason == "routed"
        assert response.usage is not None
        assert response.usage["total_tokens"] == 2


class TestHTTPSurface:
    """The server really binds a socket and answers HTTP - no mocks."""

    def test_status_endpoint(self, running_server: LocalAPIServer) -> None:
        status, body, _headers = _get(f"http://127.0.0.1:{running_server.port}/api/status")
        payload = json.loads(body)
        assert status == 200
        assert payload["is_running"] is True
        assert payload["loopback_only"] is True
        assert payload["port"] == running_server.port

    def test_health_endpoint(self, running_server: LocalAPIServer) -> None:
        status, body, _headers = _get(f"http://127.0.0.1:{running_server.port}/health")
        assert status == 200
        assert json.loads(body) == {"status": "ok"}

    def test_provider_cards_have_no_network_side_effects(
        self, running_server: LocalAPIServer
    ) -> None:
        status, body, _headers = _get(f"http://127.0.0.1:{running_server.port}/api/providers")
        cards = json.loads(body)
        assert status == 200
        assert {card["provider_id"] for card in cards} == {
            "ollama",
            "openai-compatible",
            "github",
        }
        assert all("credential_required" in card for card in cards)

    def test_platform_cards_are_detection_cards(self, running_server: LocalAPIServer) -> None:
        status, body, _headers = _get(f"http://127.0.0.1:{running_server.port}/api/platforms")
        cards = json.loads(body)
        assert status == 200
        assert {card["platform_id"] for card in cards} >= {"opencode", "openclaw", "cursor"}
        for card in cards:
            assert card["status"] in {
                "detected",
                "not_installed",
                "config_missing",
                "unknown",
                "error",
            }

    def test_models_endpoint_returns_openai_shape(self, running_server: LocalAPIServer) -> None:
        status, body, _headers = _get(f"http://127.0.0.1:{running_server.port}/v1/models")
        payload = json.loads(body)
        assert status == 200
        assert payload["object"] == "list"
        assert isinstance(payload["data"], list)

    def test_models_alias_returns_openai_shape(self, running_server: LocalAPIServer) -> None:
        status, body, _headers = _get(f"http://127.0.0.1:{running_server.port}/models")
        payload = json.loads(body)
        assert status == 200
        assert payload["object"] == "list"
        assert isinstance(payload["data"], list)

    def test_dashboard_models_endpoint_reads_the_local_registry(
        self, running_server: LocalAPIServer
    ) -> None:
        status, body, _headers = _get(f"http://127.0.0.1:{running_server.port}/api/models")
        payload = json.loads(body)
        assert status == 200
        assert payload["source"] == "registry"
        assert payload["data"] == []

    def test_dashboard_models_endpoint_reports_a_corrupt_registry(
        self, running_server: LocalAPIServer, isolated_home: Path
    ) -> None:
        registry_path = isolated_home / "config" / "models.json"
        registry_path.parent.mkdir(parents=True, exist_ok=True)
        registry_path.write_text("{not json", encoding="utf-8")

        status, body, _headers = _get(f"http://127.0.0.1:{running_server.port}/api/models")
        payload = json.loads(body)
        assert status == 200
        assert payload["data"] == []
        assert "models.json" in payload["error"]

    def test_diagnostics_fill_in_real_registry_counts(self, running_server: LocalAPIServer) -> None:
        status, body, _headers = _get(f"http://127.0.0.1:{running_server.port}/api/diagnostics")
        payload = json.loads(body)
        assert status == 200
        assert payload["registry_stats"] == {"providers": 3, "platforms": 4}
        assert {card["provider_id"] for card in payload["adapter_info"]["providers"]} == {
            "ollama",
            "openai-compatible",
            "github",
        }

    def test_unknown_get_and_post_are_404_json(self, running_server: LocalAPIServer) -> None:
        base = f"http://127.0.0.1:{running_server.port}"
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            _get(f"{base}/no-such-route")
        assert excinfo.value.code == 404
        assert json.loads(excinfo.value.read())["error"] == "not found"

        with pytest.raises(urllib.error.HTTPError) as excinfo:
            _post(f"{base}/no-such-route", b"{}")
        assert excinfo.value.code == 404

    def test_invalid_json_is_400(self, running_server: LocalAPIServer) -> None:
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            _post(
                f"http://127.0.0.1:{running_server.port}/v1/chat/completions",
                b"{not json",
            )
        assert excinfo.value.code == 400
        assert "error" in json.loads(excinfo.value.read())

    def test_unknown_model_chat_completion_is_404(self, running_server: LocalAPIServer) -> None:
        payload = json.dumps(
            {
                "model": "no-such-model-xyz-not-installed",
                "messages": [{"role": "user", "content": "hello"}],
            }
        ).encode()
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            _post(
                f"http://127.0.0.1:{running_server.port}/v1/chat/completions",
                payload,
            )
        assert excinfo.value.code == 404
        error = json.loads(excinfo.value.read())["error"]
        assert error["type"] == "model_not_found"

    def test_dashboard_origin_gets_cors_headers(self, running_server: LocalAPIServer) -> None:
        port = running_server.port
        _status, _body, headers = _get(
            f"http://127.0.0.1:{port}/api/status",
            headers={"Origin": f"http://127.0.0.1:{port + 1}"},
        )
        assert headers["Access-Control-Allow-Origin"] == f"http://127.0.0.1:{port + 1}"

    def test_foreign_origin_is_not_echoed(self, running_server: LocalAPIServer) -> None:
        _status, _body, headers = _get(
            f"http://127.0.0.1:{running_server.port}/api/status",
            headers={"Origin": "http://evil.example"},
        )
        assert "Access-Control-Allow-Origin" not in headers

    def test_stop_closes_the_socket(self, isolated_home: Path) -> None:
        server = LocalAPIServer(port=0)
        server.start()
        port = server.port
        server.stop()
        with pytest.raises(urllib.error.URLError):
            _get(f"http://127.0.0.1:{port}/health")


class TestAnalytics:
    """Analytics endpoints over real HTTP - no mocks."""

    def test_metrics_endpoint_shape(self, running_server: LocalAPIServer) -> None:
        status, body, _headers = _get(
            f"http://127.0.0.1:{running_server.port}/api/analytics/metrics"
        )
        assert status == 200
        envelope = json.loads(body)
        assert "metrics" in envelope
        m = envelope["metrics"]
        for key in (
            "total_requests",
            "total_errors",
            "error_rate",
            "requests_by_endpoint",
            "tokens",
            "models_used",
        ):
            assert key in m, f"missing metrics key: {key}"
        assert isinstance(m["tokens"], dict)
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            assert key in m["tokens"], f"missing tokens key: {key}"

    def test_cost_endpoint_shape(self, running_server: LocalAPIServer) -> None:
        status, body, _headers = _get(f"http://127.0.0.1:{running_server.port}/api/analytics/cost")
        assert status == 200
        payload = json.loads(body)
        assert "estimated_total_usd" in payload
        assert isinstance(payload["estimated_total_usd"], int | float)
        assert "by_model" in payload
        assert isinstance(payload["by_model"], list)
        assert "default_pricing_per_1k" in payload
        assert isinstance(payload["default_pricing_per_1k"], dict)
        assert "prompt" in payload["default_pricing_per_1k"]
        assert "completion" in payload["default_pricing_per_1k"]
        assert "note" in payload

    def test_metrics_tracks_request_and_tokens(self, running_server: LocalAPIServer) -> None:
        before = json.loads(
            _get(f"http://127.0.0.1:{running_server.port}/api/analytics/metrics")[1]
        )["metrics"]

        # Direct instrumentation (equivalent to the server recording a real request)
        running_server._record_request("/v1/chat/completions", True)
        running_server._metrics.record_tokens("gpt-4o-mini", 100, 50)

        after = json.loads(
            _get(f"http://127.0.0.1:{running_server.port}/api/analytics/metrics")[1]
        )["metrics"]

        # 1 explicit record + 1 from the measurement _get() call itself
        assert after["total_requests"] == before["total_requests"] + 2
        assert after["tokens"]["total_tokens"] == before["tokens"]["total_tokens"] + 150
        assert "gpt-4o-mini" in after["models_used"]

    def test_cost_records_per_model_breakdown(self, running_server: LocalAPIServer) -> None:
        running_server._record_request("/v1/chat/completions", True)
        running_server._metrics.record_tokens("claude-3-haiku", 200, 0)

        payload = json.loads(_get(f"http://127.0.0.1:{running_server.port}/api/analytics/cost")[1])
        by_model = {entry["model"]: entry for entry in payload["by_model"]}
        assert "claude-3-haiku" in by_model
        assert by_model["claude-3-haiku"]["requests"] >= 1
        assert by_model["claude-3-haiku"]["total_tokens"] >= 200
        assert isinstance(by_model["claude-3-haiku"]["estimated_usd"], int | float)
        assert payload["estimated_total_usd"] >= 0


class TestM46IntegrationAPI:
    """Focused tests for Milestone 4.6 integration API endpoints.

    Covers integration health checks and credential metadata redaction.
    No credential values are ever returned in responses.
    """

    def test_integration_health_endpoint_shape(self, running_server: LocalAPIServer) -> None:
        status, body, _headers = _get(
            f"http://127.0.0.1:{running_server.port}/api/integrations/health"
        )
        assert status == 200
        payload = json.loads(body)
        for key in ("checked_at", "overall", "connectors", "counts"):
            assert key in payload, f"missing health key: {key}"
        assert set(payload["counts"]) == {"healthy", "degraded", "unknown"}

    def test_credential_metadata_returns_no_secret(self, running_server: LocalAPIServer) -> None:
        ref = running_server._credential_manager.store_credential(
            "super-secret-value", purpose="test-purpose"
        )
        status, body, _headers = _get(
            f"http://127.0.0.1:{running_server.port}/api/integrations/credential-metadata/{ref}"
        )
        assert status == 200
        payload = json.loads(body)
        for key in ("purpose", "created_at", "rotated_at", "last_used_at"):
            assert key in payload, f"missing metadata key: {key}"
        # Secret must never appear in the metadata response
        assert "super-secret-value" not in json.dumps(payload)
        assert payload["purpose"] == "test-purpose"

    def test_credential_metadata_unknown_reference_is_404(
        self, running_server: LocalAPIServer
    ) -> None:
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            _get(
                f"http://127.0.0.1:{running_server.port}/api/integrations/credential-metadata/nonexistent-ref"
            )
        assert excinfo.value.code == 404

    def test_credential_metadata_after_rotate(self, running_server: LocalAPIServer) -> None:
        ref = running_server._credential_manager.store_credential(
            "secret-v1", purpose="rotation-test"
        )
        new_ref = running_server._credential_manager.rotate_credential(ref, "secret-v2")
        # Metadata is carried forward to the new reference
        meta_new = running_server.credential_metadata(new_ref)
        assert meta_new["purpose"] == "rotation-test"
        assert meta_new["rotated_at"] is None  # new ref not yet rotated

        # Old reference metadata was moved to the new reference
        with pytest.raises(NotFoundError):
            running_server.credential_metadata(ref)

    def test_integration_register_and_list(self, running_server: LocalAPIServer) -> None:
        """Register an integration via POST and confirm it appears in list."""
        payload = json.dumps(
            {
                "integration_id": "test-int-1",
                "name": "Test Integration",
                "type": "provider",
                "capabilities": ["echo.v1"],
                "permissions": ["capability.execute"],
            }
        ).encode()
        status, body = _post(
            f"http://127.0.0.1:{running_server.port}/api/integrations",
            payload,
        )
        assert status == 201, body
        created = json.loads(body)
        assert created["integration_id"] == "test-int-1"
        assert created["enabled"] is True
        assert created["capabilities"] == ["echo.v1"]

        status, body, _ = _get(f"http://127.0.0.1:{running_server.port}/api/integrations")
        assert status == 200
        listed = json.loads(body)
        ids = {item["integration_id"] for item in listed}
        assert "test-int-1" in ids

    def test_integration_detail_endpoint(self, running_server: LocalAPIServer) -> None:
        """GET /api/integrations/<id> returns the integration descriptor."""
        running_server.register_integration(
            {
                "integration_id": "detail-int",
                "name": "Detail Integration",
                "type": "mcp",
                "capabilities": ["capability-a", "capability-b"],
                "auth_scheme": "bearer",
            }
        )
        status, body, _ = _get(
            f"http://127.0.0.1:{running_server.port}/api/integrations/detail-int"
        )
        assert status == 200
        payload = json.loads(body)
        assert payload["integration_id"] == "detail-int"
        assert payload["name"] == "Detail Integration"
        assert payload["enabled"] is True
        assert payload["capabilities"] == ["capability-a", "capability-b"]

    def test_integration_capabilities_endpoint(self, running_server: LocalAPIServer) -> None:
        """GET /api/integrations/<id>/capabilities returns the capabilities list."""
        running_server.register_integration(
            {
                "integration_id": "caps-int",
                "capabilities": ["cap-x", "cap-y"],
            }
        )
        status, body, _ = _get(
            f"http://127.0.0.1:{running_server.port}/api/integrations/caps-int/capabilities"
        )
        assert status == 200
        payload = json.loads(body)
        assert payload == ["cap-x", "cap-y"]

    def test_integration_detail_unknown_is_404(self, running_server: LocalAPIServer) -> None:
        """GET /api/integrations/<unknown> returns 404."""
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            _get(f"http://127.0.0.1:{running_server.port}/api/integrations/no-such-int")
        assert excinfo.value.code == 404

    def test_integration_capabilities_unknown_is_404(self, running_server: LocalAPIServer) -> None:
        """GET /api/integrations/<unknown>/capabilities returns 404."""
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            _get(
                f"http://127.0.0.1:{running_server.port}/api/integrations/no-such-int/capabilities"
            )
        assert excinfo.value.code == 404

    def test_integration_enable_and_disable(self, running_server: LocalAPIServer) -> None:
        """POST enable/disable toggles the integration's enabled state."""
        running_server.register_integration(
            {
                "integration_id": "toggle-int",
                "capabilities": ["cap-z"],
            }
        )

        # Disable
        status, body = _post(
            f"http://127.0.0.1:{running_server.port}/api/integrations/toggle-int/disable",
            b"{}",
        )
        assert status == 200, body
        disabled = json.loads(body)
        assert disabled["enabled"] is False

        # Detail reflects disabled
        status, body, _ = _get(
            f"http://127.0.0.1:{running_server.port}/api/integrations/toggle-int"
        )
        assert json.loads(body)["enabled"] is False

        # Enable
        status, body = _post(
            f"http://127.0.0.1:{running_server.port}/api/integrations/toggle-int/enable",
            b"{}",
        )
        assert status == 200, body
        enabled = json.loads(body)
        assert enabled["enabled"] is True

    def test_integration_enable_unknown_is_404(self, running_server: LocalAPIServer) -> None:
        """POST enable on unknown integration returns 404."""
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            _post(
                f"http://127.0.0.1:{running_server.port}/api/integrations/no-such-int/enable",
                b"{}",
            )
        assert excinfo.value.code == 404

    def test_integration_disable_unknown_is_404(self, running_server: LocalAPIServer) -> None:
        """POST disable on unknown integration returns 404."""
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            _post(
                f"http://127.0.0.1:{running_server.port}/api/integrations/no-such-int/disable",
                b"{}",
            )
        assert excinfo.value.code == 404

    def test_disabled_integration_cannot_execute(self, running_server: LocalAPIServer) -> None:
        """A capability belonging to a disabled integration is refused at the gateway."""
        running_server.register_integration(
            {
                "integration_id": "disabled-int",
                "capabilities": ["echo.v1"],
            }
        )
        _post(
            f"http://127.0.0.1:{running_server.port}/api/integrations/disabled-int/disable",
            b"{}",
        )

        payload = json.dumps(
            {
                "capability": "echo.v1",
                "input": {"message": "hello"},
            }
        ).encode()
        _status, body = _post(
            f"http://127.0.0.1:{running_server.port}/api/capabilities/execute",
            payload,
        )
        result = json.loads(body)
        assert result["outcome"] == "refused", body
        assert "is disabled" in result["message"], body
        assert "disabled-int" in result["message"]

    def test_integration_enable_already_enabled_is_idempotent(
        self, running_server: LocalAPIServer
    ) -> None:
        """POST enable on an already-enabled integration returns 200, still enabled."""
        running_server.register_integration(
            {
                "integration_id": "already-enabled-int",
                "capabilities": ["cap-z"],
            }
        )
        # First enable (default is already enabled)
        status, body = _post(
            f"http://127.0.0.1:{running_server.port}/api/integrations/already-enabled-int/enable",
            b"{}",
        )
        assert status == 200, body
        assert json.loads(body)["enabled"] is True

        # Second enable is idempotent
        status, body = _post(
            f"http://127.0.0.1:{running_server.port}/api/integrations/already-enabled-int/enable",
            b"{}",
        )
        assert status == 200, body
        assert json.loads(body)["enabled"] is True

    def test_integration_disable_already_disabled_is_idempotent(
        self, running_server: LocalAPIServer
    ) -> None:
        """POST disable on an already-disabled integration returns 200, still disabled."""
        running_server.register_integration(
            {
                "integration_id": "already-disabled-int",
                "capabilities": ["cap-z"],
            }
        )
        # Disable once
        status, body = _post(
            f"http://127.0.0.1:{running_server.port}/api/integrations/already-disabled-int/disable",
            b"{}",
        )
        assert status == 200, body
        assert json.loads(body)["enabled"] is False

        # Disable again is idempotent
        status, body = _post(
            f"http://127.0.0.1:{running_server.port}/api/integrations/already-disabled-int/disable",
            b"{}",
        )
        assert status == 200, body
        assert json.loads(body)["enabled"] is False

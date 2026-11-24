"""Unit tests for the local API server (Phase 16).

Covers the loopback-only policy, lifecycle, OpenAI-compatible request/response
models, and honest handling of unreachable providers.  No real network is
required: unreachable providers are skipped by the server's own error path,
and the audit log is pointed at a temporary home directory.
"""

from __future__ import annotations

import json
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


@pytest.fixture
def isolated_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Point app paths at a temp dir so audit writes stay hermetic."""
    monkeypatch.setenv("MODELBRIDGE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("MODELBRIDGE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MODELBRIDGE_CACHE_DIR", str(tmp_path / "cache"))
    return tmp_path


@pytest.fixture
def running_server(isolated_home: Path) -> Iterator[LocalAPIServer]:
    server = LocalAPIServer(port=0)
    server.start()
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
        with pytest.raises(ValueError, match="no authentication"):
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


class TestOpenAIModels:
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
        status, body, _headers = _get(
            f"http://127.0.0.1:{running_server.port}/api/analytics/cost"
        )
        assert status == 200
        payload = json.loads(body)
        assert "estimated_total_usd" in payload
        assert isinstance(payload["estimated_total_usd"], (int, float))
        assert "by_model" in payload
        assert isinstance(payload["by_model"], list)
        assert "default_pricing_per_1k" in payload
        assert isinstance(payload["default_pricing_per_1k"], dict)
        assert "prompt" in payload["default_pricing_per_1k"]
        assert "completion" in payload["default_pricing_per_1k"]
        assert "note" in payload

    def test_metrics_tracks_request_and_tokens(
        self, running_server: LocalAPIServer
    ) -> None:
        before = json.loads(
            _get(
                f"http://127.0.0.1:{running_server.port}/api/analytics/metrics"
            )[1]
        )["metrics"]

        # Direct instrumentation (equivalent to the server recording a real request)
        running_server._record_request("/v1/chat/completions", True)
        running_server._metrics.record_tokens("gpt-4o-mini", 100, 50)

        after = json.loads(
            _get(
                f"http://127.0.0.1:{running_server.port}/api/analytics/metrics"
            )[1]
        )["metrics"]

        # 1 explicit record + 1 from the measurement _get() call itself
        assert after["total_requests"] == before["total_requests"] + 2
        assert after["tokens"]["total_tokens"] == before["tokens"]["total_tokens"] + 150
        assert "gpt-4o-mini" in after["models_used"]

    def test_cost_records_per_model_breakdown(
        self, running_server: LocalAPIServer
    ) -> None:
        running_server._record_request("/v1/chat/completions", True)
        running_server._metrics.record_tokens("claude-3-haiku", 200, 0)

        payload = json.loads(
            _get(
                f"http://127.0.0.1:{running_server.port}/api/analytics/cost"
            )[1]
        )
        by_model = {entry["model"]: entry for entry in payload["by_model"]}
        assert "claude-3-haiku" in by_model
        assert by_model["claude-3-haiku"]["requests"] >= 1
        assert by_model["claude-3-haiku"]["total_tokens"] >= 200
        assert isinstance(by_model["claude-3-haiku"]["estimated_usd"], (int, float))
        assert payload["estimated_total_usd"] >= 0

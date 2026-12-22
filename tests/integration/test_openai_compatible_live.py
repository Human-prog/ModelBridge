"""Integration tests for the OpenAI-compatible provider adapter (Phase 5).

Three layers, all against real network sockets:

1. **Fixture servers** - in-process ``http.server`` instances on an ephemeral
   loopback port serving documented OpenAI shapes (models list, auth-required
   endpoints, wrong base URLs, non-OpenAI bodies).  These are real HTTP
   connections, not ``httpx.MockTransport`` substitutes.
2. **A real local OpenAI-compatible server**, discovered by probing the common
   local ports.  On this machine Ollama's documented ``/v1`` compatibility
   layer answers; the test asserts verbatim identifiers and unknown
   capabilities.  When no server is found the test records the limitation by
   skipping with an explicit reason.
3. **A real switch through OpenCode** using the generic adapter against that
   server, asserting the OpenAI API root is written verbatim (no doubled
   ``/v1``) and the transaction verifies at ``LIVE_CONNECTION`` depth.
"""

from __future__ import annotations

import json
import logging
import shutil
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast

import pytest

from modelbridge.config.paths import AppPaths
from modelbridge.contracts.operation_v1 import OperationOutcome, VerificationDepth
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.contracts.provider_v1 import (
    CapabilityState,
    EndpointConfig,
    HealthStatus,
    ModelCapability,
)
from modelbridge.core.errors import UnknownModelError
from modelbridge.core.transactions import ConfigurationTransactionEngine
from modelbridge.platforms.opencode.adapter import OpenCodeAdapter
from modelbridge.platforms.opencode.config_file import parse_config_text
from modelbridge.providers.openai_compatible.adapter import OpenAICompatibleProviderAdapter
from modelbridge.security.audit import AuditLog

_LOGGER = logging.getLogger(__name__)

_FIXTURE_MODELS: bytes = (
    b'{"object": "list", "data": ['
    b'{"id": "Library/Some-Model-Q4_K_M", "object": "model", "created": 1730000000,'
    b' "owned_by": "organization_owner"},'
    b'{"id": "phi4-mini:latest", "object": "model", "created": 1730000001,'
    b' "owned_by": "library"}]}'
)

_FIXTURE_API_KEY = "fixture-key"

# Common documented listen addresses of local OpenAI-compatible servers.
# Ollama's OpenAI compatibility layer is documented to serve /v1/models from
# its usual port; the same adapter is what this test exercises.
_CANDIDATE_BASE_URLS = (
    "http://127.0.0.1:11434/v1",  # Ollama's documented /v1 layer
    "http://127.0.0.1:1234/v1",  # LM Studio default
    "http://127.0.0.1:8080/v1",  # llama.cpp common default
    "http://127.0.0.1:8000/v1",  # vLLM default
)


class _FixtureHandler(BaseHTTPRequestHandler):
    """Serves the fixture server's configured shapes on every request."""

    def do_GET(self) -> None:
        server = cast("_FixtureServer", self.server)
        server.requests.append((self.path, dict(self.headers)))
        if server.requires_auth and (
            self.headers.get("Authorization") != f"Bearer {server.api_key}"
        ):
            self._respond(401, b"unauthorized", "text/plain")
            return
        if self.path == server.models_path:
            self._respond(200, server.models_body, "application/json")
            return
        self._respond(404, b"not found", "text/plain")

    def do_POST(self) -> None:
        server = cast("_FixtureServer", self.server)
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length))
        server.requests.append((self.path, dict(self.headers)))
        if server.requires_auth and (
            self.headers.get("Authorization") != f"Bearer {server.api_key}"
        ):
            self._respond(401, b'{"error":"unauthorized"}', "application/json")
            return
        if self.path == "/v1/chat/completions":
            if payload.get("stream") is True:
                body = (
                    b'data: {"choices":[{"delta":{"content":"Hello"},"finish_reason":null}]}\n\n'
                    b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
                    b"data: [DONE]\n\n"
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            body = (
                b'{"id":"chatcmpl-fixture","object":"chat.completion","choices":'
                b'[{"index":0,"message":{"role":"assistant","content":"Hello"},'
                b'"finish_reason":"stop"}],"usage":{"prompt_tokens":5,'
                b'"completion_tokens":1,"total_tokens":6}}'
            )
            self._respond(200, body, "application/json")
            return
        self._respond(404, b"not found", "text/plain")

    def log_message(self, *args: Any) -> None:
        """Keep the pytest output clean."""

    def _respond(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class _FixtureServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        *,
        models_body: bytes = _FIXTURE_MODELS,
        models_path: str = "/v1/models",
        requires_auth: bool = False,
        api_key: str = _FIXTURE_API_KEY,
    ) -> None:
        super().__init__(("127.0.0.1", 0), _FixtureHandler)
        self.models_body = models_body
        self.models_path = models_path
        self.requires_auth = requires_auth
        self.api_key = api_key
        self.requests: list[tuple[str, dict[str, str]]] = []

    @property
    def base_url(self) -> str:
        host, port = self.server_address[0], self.server_address[1]
        return f"http://{host!s}:{port}"


@contextmanager
def fixture_server(**kwargs: Any) -> Iterator[_FixtureServer]:
    server = _FixtureServer(**kwargs)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _adapter(base_url: str, *, api_key: str | None = None) -> OpenAICompatibleProviderAdapter:
    return OpenAICompatibleProviderAdapter(
        endpoint=EndpointConfig(base_url=base_url), api_key=api_key
    )


class TestFixtureServer:
    def test_full_adapter_flow_against_real_sockets(self) -> None:
        with fixture_server() as server:
            adapter = _adapter(f"{server.base_url}/v1")
            health = adapter.health_check()
            assert health.status is HealthStatus.REACHABLE, health.message
            models = adapter.list_models()
            assert [model.model_id for model in models] == [
                "Library/Some-Model-Q4_K_M",
                "phi4-mini:latest",
            ]
            assert models[0].attributes == {"owned_by": "organization_owner"}
            described = adapter.describe_model("phi4-mini:latest")
            assert described.model_id == "phi4-mini:latest"
            # Only the documented list endpoint was contacted.
            assert [path for path, _headers in server.requests] == ["/v1/models"] * 3

    def test_chat_generation_and_streaming_against_real_sockets(self) -> None:
        with fixture_server() as server:
            adapter = _adapter(f"{server.base_url}/v1")
            result = adapter.generate(
                model_id="phi4-mini:latest",
                messages=[{"role": "user", "content": "Hi"}],
            )
            assert result.content == "Hello"
            assert result.prompt_tokens == 5
            assert result.completion_tokens == 1

            chunks = list(
                adapter.stream_generate(
                    model_id="phi4-mini:latest",
                    messages=[{"role": "user", "content": "Hi"}],
                )
            )
            assert "".join(chunk.content for chunk in chunks) == "Hello"

    def test_auth_required_endpoint_maps_to_auth_failed_then_works_with_key(self) -> None:
        with fixture_server(requires_auth=True) as server:
            base_url = f"{server.base_url}/v1"
            without_key = _adapter(base_url).health_check()
            assert without_key.status is HealthStatus.AUTH_FAILED, without_key.message
            with_key = _adapter(base_url, api_key=_FIXTURE_API_KEY)
            assert with_key.health_check().status is HealthStatus.REACHABLE
            assert len(with_key.list_models()) == 2

    def test_wrong_base_url_reports_misconfigured(self) -> None:
        with fixture_server() as server:
            # Pointing at the server root instead of the API root: /models is 404.
            health = _adapter(server.base_url).health_check()
            assert health.status is HealthStatus.MISCONFIGURED
            assert health.message is not None

    def test_non_openai_body_is_reachable_with_a_warning(self) -> None:
        with fixture_server(models_path="/v1/models", models_body=b"<html>hello</html>") as server:
            health = _adapter(f"{server.base_url}/v1").health_check()
            assert health.status is HealthStatus.REACHABLE
            assert health.message is not None
            assert "not an OpenAI-compatible" in health.message


def _first_reachable_real_server() -> tuple[OpenAICompatibleProviderAdapter, str]:
    for base_url in _CANDIDATE_BASE_URLS:
        adapter = _adapter(base_url)
        if adapter.health_check().status is not HealthStatus.REACHABLE:
            continue
        # Health only proves something answers; require an actual model list so
        # a random HTTP service on a common port is not mistaken for an
        # OpenAI-compatible server.
        try:
            models = adapter.list_models()
        except Exception as exc:
            _LOGGER.debug("Skipping %s: %s", base_url, exc)
            continue
        if models:
            return adapter, base_url
    pytest.skip(
        "no real OpenAI-compatible server is listening on the common local ports "
        "(" + ", ".join(_CANDIDATE_BASE_URLS) + "); fixture-server coverage only"
    )


class TestRealLocalServer:
    def test_real_server_lists_models_with_unknown_capabilities(self) -> None:
        adapter, base_url = _first_reachable_real_server()
        models = adapter.list_models()
        assert models, f"{base_url} reported an empty model list"
        for model in models:
            assert model.model_id.strip() == model.model_id
            for capability in ModelCapability:
                assert model.capabilities.state_of(capability) is CapabilityState.UNKNOWN
        described = adapter.describe_model(models[0].model_id)
        assert described.model_id == models[0].model_id

        with pytest.raises(UnknownModelError, match="missing-model"):
            adapter.describe_model("missing-model")

    def test_switch_through_real_opencode_uses_the_endpoint_verbatim(self, tmp_path: Path) -> None:
        if shutil.which("opencode") is None:
            pytest.skip("the opencode CLI is not installed; live platform checks need it")
        adapter, base_url = _first_reachable_real_server()
        models = adapter.list_models()
        if not models:
            pytest.skip(f"{base_url} reported an empty model list")
        ids = [model.model_id for model in models]
        model_id = "qwen2.5-coder:7b" if "qwen2.5-coder:7b" in ids else ids[0]

        config_dir = tmp_path / "opencode-config"
        config_dir.mkdir()
        (config_dir / "opencode.jsonc").write_text(
            '{\n  "$schema": "https://opencode.ai/config.json"\n}\n', encoding="utf-8"
        )
        platform = OpenCodeAdapter(config_dir=config_dir)
        profile = ConnectionProfile(
            name="live openai-compatible switch",
            provider_id="openai-compatible",
            model_id=model_id,
            platform_id="opencode",
            endpoint=EndpointConfig(base_url=base_url),
        )
        paths = AppPaths(
            config_dir=tmp_path / "mb-cfg",
            data_dir=tmp_path / "mb-data",
            cache_dir=tmp_path / "mb-cache",
        )
        engine = ConfigurationTransactionEngine(paths=paths, audit=AuditLog(paths.audit_log_path))
        outcome = engine.switch(
            provider=adapter,
            platform=platform,
            profile=profile,
            approve=lambda *_args: True,
        )
        result = outcome.result
        assert result.outcome is OperationOutcome.SUCCESS, (
            result.message + " | " + " | ".join(result.diagnostics)
        )
        assert outcome.verification is not None
        assert outcome.verification.verified is True
        assert outcome.verification.depth is VerificationDepth.LIVE_CONNECTION

        config_path = config_dir / "opencode.jsonc"
        document = parse_config_text(config_path.read_text(encoding="utf-8"), path=config_path)
        assert document["model"] == f"openai-compatible/{model_id}"
        assert model_id in document["provider"]["openai-compatible"]["models"]
        written_base_url = document["provider"]["openai-compatible"]["options"]["baseURL"]
        assert written_base_url == base_url
        assert not written_base_url.endswith("/v1/v1")
        assert outcome.backups, "the pre-existing configuration must have been backed up"
        events = AuditLog(paths.audit_log_path).events()
        assert len(events) == 1
        assert events[0].outcome is OperationOutcome.SUCCESS
        assert events[0].verification_depth is VerificationDepth.LIVE_CONNECTION

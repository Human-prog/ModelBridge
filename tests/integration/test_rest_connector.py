"""Tests for the RESTConnector (Phase 3)."""

from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from modelbridge.contracts.connector_v1 import (
    AuthScheme,
    CapabilityState,
    ConnectorCapability,
    ConnectorType,
)
from modelbridge.integration.rest_connector import RESTConnector


class _TestHandler(BaseHTTPRequestHandler):
    """Simple HTTP test handler that echoes back path, method, and body."""

    def do_GET(self) -> None:
        self._respond(200, {"method": "GET", "path": self.path})

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw.decode("utf-8")) if raw else None
        except Exception:
            body = raw.decode("utf-8", errors="replace")
        self._respond(201, {"method": "POST", "path": self.path, "body": body})

    def _respond(self, status: int, payload: object) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        """Suppress request logging."""


class TestRESTConnector(unittest.TestCase):
    server: HTTPServer
    port: int

    _thread: threading.Thread

    @classmethod
    def setUpClass(cls) -> None:
        cls.server = HTTPServer(("127.0.0.1", 0), _TestHandler)
        cls.port = cls.server.server_address[1]
        cls._thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def test_connector_identity(self) -> None:
        conn = RESTConnector(
            connector_id="test-rest",
            base_url=self.base_url(),
            display_name="Test REST",
        )
        assert conn.connector_id == "test-rest"
        assert conn.display_name == "Test REST"
        assert conn.connector_type == ConnectorType.REST
        assert conn.discover().auth_scheme == AuthScheme.NONE.value

    def test_health_check_reachable(self) -> None:
        conn = RESTConnector(connector_id="test-rest", base_url=self.base_url())
        health = conn.health_check()
        assert health.reachable
        assert "reachable" in health.message

    def test_list_capabilities_empty_by_default(self) -> None:
        conn = RESTConnector(connector_id="test-rest", base_url=self.base_url())
        assert conn.list_capabilities() == []

    def test_invoke_get(self) -> None:
        cap = self._make_cap("rest.GET./items", "GET", "/items")
        conn = RESTConnector(
            connector_id="test-rest",
            base_url=self.base_url(),
            capabilities=[cap],
        )
        result = conn.invoke(cap.id, {})
        assert result.ok
        assert result.result["status"] == 200
        assert result.result["body"]["method"] == "GET"
        assert result.result["body"]["path"] == "/items"

    def test_invoke_post_with_json(self) -> None:
        cap = self._make_cap("rest.POST./items", "POST", "/items")
        conn = RESTConnector(
            connector_id="test-rest",
            base_url=self.base_url(),
            capabilities=[cap],
        )
        result = conn.invoke(
            cap.id,
            {"json": {"name": "widget", "qty": 3}},
        )
        assert result.ok
        assert result.result["status"] == 201
        assert result.result["body"]["body"]["name"] == "widget"
        assert result.result["body"]["body"]["qty"] == 3

    def test_invoke_with_query_params(self) -> None:
        cap = self._make_cap("rest.GET./search", "GET", "/search")
        conn = RESTConnector(
            connector_id="test-rest",
            base_url=self.base_url(),
            capabilities=[cap],
        )
        result = conn.invoke(
            cap.id,
            {"q": "hello", "limit": 10},
        )
        assert result.ok
        assert "q=hello" in result.result["body"]["path"]
        assert "limit=10" in result.result["body"]["path"]

    def test_invoke_unknown_capability(self) -> None:
        conn = RESTConnector(connector_id="test-rest", base_url=self.base_url())
        result = conn.invoke("rest.GET./unknown", {})
        assert not result.ok
        assert result.error is not None
        assert "Unknown capability" in result.error

    def test_health_check_unreachable(self) -> None:
        conn = RESTConnector(connector_id="dead", base_url="http://127.0.0.1:1")
        health = conn.health_check()
        assert not health.reachable
        assert "unreachable" in health.message

    @staticmethod
    def _make_cap(interface: str, method: str, path: str) -> ConnectorCapability:
        return ConnectorCapability.create(
            name=f"REST {method} {path}",
            interface=interface,
            description=f"{method} {path}",
            state=CapabilityState.SUPPORTED,
            metadata={"method": method, "path": path},
        )


if __name__ == "__main__":
    unittest.main()

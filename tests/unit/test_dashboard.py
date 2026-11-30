"""Unit tests for the local dashboard (Phase 18).

Verifies the loopback-only posture, lifecycle, status shape, and that the
dashboard page is self-contained (local assets only, no external requests).
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

import pytest

from modelbridge.api.server import LocalAPIServer
from modelbridge.dashboard import (
    DASHBOARD_HOST,
    DASHBOARD_PORT,
    LocalDashboard,
    create_dashboard,
)


class TestFactory:
    def test_create_dashboard_defaults(self) -> None:
        dashboard = create_dashboard()
        assert isinstance(dashboard, LocalDashboard)
        assert dashboard.host == DASHBOARD_HOST
        assert dashboard.port == DASHBOARD_PORT
        assert dashboard.api_server is None

    def test_create_dashboard_with_api_server(self) -> None:
        sentinel = object()
        dashboard = create_dashboard(api_server=sentinel)
        assert dashboard.api_server is sentinel


class TestLifecycle:
    def test_start(self) -> None:
        dashboard = LocalDashboard(port=0)
        assert dashboard.is_running is False
        dashboard.start()
        try:
            assert dashboard.get_status()["is_running"] is True
            assert dashboard.port > 0
        finally:
            dashboard.stop()

    def test_stop(self) -> None:
        dashboard = LocalDashboard(port=0)
        dashboard.start()
        dashboard.stop()
        assert dashboard.get_status()["is_running"] is False

    def test_start_is_idempotent(self) -> None:
        dashboard = LocalDashboard(port=0)
        dashboard.start()
        try:
            dashboard.start()  # no error, still running
            assert dashboard.get_status()["is_running"] is True
        finally:
            dashboard.stop()

    def test_non_loopback_is_always_refused(self) -> None:
        dashboard = LocalDashboard(host="0.0.0.0", port=0)  # noqa: S104 - testing refusal
        with pytest.raises(ValueError, match="loopback-only"):
            dashboard.start()
        assert dashboard.is_running is False


class TestLoopbackPolicy:
    def test_default_host_is_loopback(self) -> None:
        assert DASHBOARD_HOST in ("127.0.0.1", "localhost", "::1")

    def test_status_reports_loopback_only(self) -> None:
        dashboard = LocalDashboard()
        status = dashboard.get_status()
        assert status["loopback_only"] is True

    def test_status_reports_non_loopback_honestly(self) -> None:
        dashboard = LocalDashboard(host="0.0.0.0")  # noqa: S104 - exercising the policy flag
        status = dashboard.get_status()
        assert status["loopback_only"] is False

    def test_status_shape(self) -> None:
        dashboard = LocalDashboard()
        status = dashboard.get_status()
        assert status["host"] == DASHBOARD_HOST
        assert status["port"] == DASHBOARD_PORT
        assert status["is_running"] is False
        # Honest mirror of whether a static assets directory exists on disk.
        assert isinstance(status["static_assets"], bool)
        assert status["schema_version"] == 1


class TestDashboardPage:
    def test_page_is_self_contained_html(self) -> None:
        dashboard = LocalDashboard()
        html = dashboard.get_dashboard_html()
        assert html.startswith("<!DOCTYPE html>")
        assert "</html>" in html

    def test_page_has_no_external_dependencies(self) -> None:
        """Local assets only: no URL is fetched from a third-party host."""
        dashboard = LocalDashboard()
        html = dashboard.get_dashboard_html()
        urls = re.findall(r"https?://[^\s\"'<)`]+", html)
        external = [
            url
            for url in urls
            if not url.startswith(("http://127.0.0.1", "http://localhost", "http://${API_HOST}"))
        ]
        assert external == []

    def test_credentials_page_does_not_accept_key_input(self) -> None:
        html = LocalDashboard().get_dashboard_html()
        assert "Add API key" not in html
        assert 'id="key-input"' not in html
        assert "modelbridge credential store" in html
        assert "intentionally loopback-only" in html

    def test_remote_api_status_does_not_claim_authentication_is_disabled(self) -> None:
        html = LocalDashboard().get_dashboard_html()
        assert "Bearer authentication required" in html
        assert "(no authentication)" not in html

    def test_api_bearer_token_is_page_memory_only_and_sent_with_requests(self) -> None:
        html = LocalDashboard().get_dashboard_html()
        assert 'id="api-token-input"' in html
        assert "Authorization: `Bearer ${apiBearerToken}`" in html
        assert html.count("apiRequestHeaders") >= 3
        # localStorage is used for non-secret UI preferences (theme, density,
        # refresh interval) only; the bearer token itself must never be
        # persisted there.
        assert "sessionStorage" not in html
        assert "localStorage.setItem(`modelbridge-" in html

    def test_page_includes_layout_markers(self) -> None:
        dashboard = LocalDashboard()
        html = dashboard.get_dashboard_html()
        assert "<style" in html or "stylesheet" in html.lower()
        assert re.search(r"<script(\s|>|$)", html, re.IGNORECASE) is not None

    def test_page_uses_request_hostname_not_loopback(self) -> None:
        """The browser uses its local dashboard hostname for API requests."""
        html = LocalDashboard().get_dashboard_html()
        assert "window.location.hostname" in html
        assert "const API_BASE = 'http://127.0.0.1" not in html

    def test_page_injects_the_api_port(self) -> None:
        api = LocalAPIServer(port=0)
        api.start()
        try:
            html = LocalDashboard(api_server=api).get_dashboard_html()
            assert f":{api.port}`" in html
        finally:
            api.stop()

    def test_switch_card_passes_relative_api_paths_to_request_helpers(self) -> None:
        html = LocalDashboard().get_dashboard_html()
        assert "fetchJSON(`${API_BASE}/api/providers`)" not in html
        assert "fetchJSON('/api/providers')" in html
        assert "fetchJSON('/api/models')" in html
        assert "fetchJSON('/api/platforms')" in html
        assert "postJSON('/api/switch/approve'" in html


class TestHTTPSurface:
    """The dashboard really binds a socket and serves the page."""

    def test_root_serves_the_dashboard(self) -> None:
        dashboard = LocalDashboard(port=0)
        dashboard.start()
        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{dashboard.port}/", timeout=5
            ) as response:
                body = response.read().decode("utf-8")
                assert response.status == 200
                assert response.headers.get_content_type() == "text/html"
                assert "ModelBridge Dashboard" in body
        finally:
            dashboard.stop()

    def test_status_endpoint(self) -> None:
        dashboard = LocalDashboard(port=0)
        dashboard.start()
        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{dashboard.port}/api/status", timeout=5
            ) as response:
                payload = json.load(response)
                assert response.status == 200
                assert payload["is_running"] is True
                assert payload["port"] == dashboard.port
        finally:
            dashboard.stop()

    def test_unknown_route_is_404(self) -> None:
        dashboard = LocalDashboard(port=0)
        dashboard.start()
        try:
            with pytest.raises(urllib.error.HTTPError) as excinfo:
                urllib.request.urlopen(f"http://127.0.0.1:{dashboard.port}/nope", timeout=5)
            assert excinfo.value.code == 404
        finally:
            dashboard.stop()

    def test_stop_closes_the_socket(self) -> None:
        dashboard = LocalDashboard(port=0)
        dashboard.start()
        port = dashboard.port
        dashboard.stop()
        with pytest.raises(urllib.error.URLError):
            urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5)

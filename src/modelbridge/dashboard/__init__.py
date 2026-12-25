"""ModelBridge local dashboard.

Phase 18: a local UI over the same tested core.

Deliverables:
  - loopback-only web dashboard (status, providers/models,
    profiles, switch preview/approve, operation history, audit view,
    resource view)
  - served by the local API process
  - no dashboard-level authentication; non-loopback binds are rejected
  - no privileged action originates from UI input alone
  - local assets only

Acceptance criteria:
  - The dashboard binds only to loopback; non-loopback binds are rejected
  - Every action maps to the same backend authorization and transaction
    paths as CLI/API (no UI-only shortcuts)
  - The UI can preview and approve but never performs file/system
    operations outside the transaction engine
  - Unavailable or stale state is displayed honestly; no placeholder data
  - The dashboard works with no internet connection
"""

from __future__ import annotations

import json
import logging
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

DASHBOARD_HOST = "127.0.0.1"
DASHBOARD_PORT = 8766
"""Default loopback host and port for the local dashboard."""

API_PORT_FALLBACK = 8765
"""API port used when the dashboard is created without an API server."""

DASHBOARD_PATH = Path(__file__).parent / "assets"
"""Path to the bundled dashboard assets (HTML, CSS, and JS fragments)."""

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
LOGGER = logging.getLogger(__name__)


class LocalDashboard:
    """Local web dashboard served by the local API process.

    The dashboard binds only to loopback and provides read-only views
    of system state plus preview/approve actions that map to the same
    backend authorization and transaction paths as the CLI/API.

    Attributes:
        host: The loopback host to bind to.
        port: The port to bind to.
        api_server: The local API server instance this dashboard serves.
    """

    def __init__(
        self,
        *,
        host: str = DASHBOARD_HOST,
        port: int = DASHBOARD_PORT,
        api_server: Any | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.api_server = api_server
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._is_running = False

    @property
    def is_running(self) -> bool:
        """Return whether the dashboard is currently running."""
        return self._is_running

    def start(self) -> None:
        """Bind the socket and serve the dashboard on a background thread.

        The dashboard has no independent authentication and must bind to loopback.
        """
        if self._is_running:
            return
        if self.host not in _LOOPBACK_HOSTS:
            raise ValueError(
                f"refusing to bind the dashboard to non-loopback host {self.host!r}: "
                "dashboard binding is loopback-only; remote dashboard access is unsupported."
            )
        server = _DashboardServer((self.host, self.port), _DashboardRequestHandler, self)
        self._server = server
        self.port = int(server.server_address[1])
        self._thread = threading.Thread(
            target=server.serve_forever,
            name="modelbridge-dashboard",
            daemon=True,
        )
        self._thread.start()
        self._is_running = True
        LOGGER.info("Serving dashboard on http://%s:%s", self.host, self.port)

    def stop(self) -> None:
        """Stop serving and close the socket."""
        if not self._is_running or self._server is None:
            return
        self._server.shutdown()
        self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._server = None
        self._thread = None
        self._is_running = False

    def get_status(self) -> dict[str, Any]:
        """Return the current status of the dashboard server.

        Returns:
            A dict with dashboard status information.
        """
        return {
            "host": self.host,
            "port": self.port,
            "is_running": self.is_running,
            "loopback_only": self.host in _LOOPBACK_HOSTS,
            "static_assets": DASHBOARD_PATH.exists(),
            "schema_version": 1,
        }

    def get_dashboard_html(self) -> str:
        """Return the dashboard HTML page.

        Returns a self-contained HTML page with embedded CSS and JS that
        works without internet connection (local assets only).  The API port
        is injected so the page also works when the dashboard is reached
        through the dashboard's loopback host.

        Returns:
            HTML string for the dashboard page.
        """
        api_port = getattr(self.api_server, "port", API_PORT_FALLBACK)
        return _DASHBOARD_HTML.replace("__API_PORT__", str(api_port))


class _DashboardServer(ThreadingHTTPServer):
    """HTTP server carrying the dashboard instance the handler serves."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler: type[BaseHTTPRequestHandler],
        dashboard: LocalDashboard,
    ) -> None:
        self.dashboard = dashboard
        super().__init__(server_address, handler)


class _DashboardRequestHandler(BaseHTTPRequestHandler):
    """Serve the self-contained dashboard page and its own status."""

    server: _DashboardServer

    def log_message(self, format: str, *args: object) -> None:
        LOGGER.debug("dashboard %s - %s", self.address_string(), format % args)

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        dashboard = self.server.dashboard
        if path in ("/", "/index.html"):
            body = dashboard.get_dashboard_html().encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                "connect-src 'self' http://127.0.0.1:* http://localhost:*;",
            )
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/status":
            body = json.dumps(dashboard.get_status(), default=str).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(HTTPStatus.NOT_FOUND)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(b'{"error": "not found"}')


# Self-contained dashboard HTML assembled from local asset fragments.
# All assets are bundled inline - no external dependencies required.
_DASHBOARD_ASSET_DIR = Path(__file__).parent / "assets"
_DASHBOARD_CSS_FILES = ("dashboard.css", "motion-additions.css")
_DASHBOARD_JS_FILES = ("core.js", "views-data.js", "views-ops.js", "app.js", "motion.js")


def _load_dashboard_html() -> str:
    """Assemble the self-contained dashboard page from local assets."""
    shell = (_DASHBOARD_ASSET_DIR / "index.html").read_text(encoding="utf-8")
    styles = "\n".join(
        (_DASHBOARD_ASSET_DIR / name).read_text(encoding="utf-8") for name in _DASHBOARD_CSS_FILES
    )
    scripts = "\n".join(
        (_DASHBOARD_ASSET_DIR / name).read_text(encoding="utf-8") for name in _DASHBOARD_JS_FILES
    )
    return shell.replace("/*__DASHBOARD_CSS__*/", styles).replace("/*__DASHBOARD_JS__*/", scripts)


_DASHBOARD_HTML = _load_dashboard_html()


def create_dashboard(
    *,
    host: str = DASHBOARD_HOST,
    port: int = DASHBOARD_PORT,
    api_server: Any | None = None,
) -> LocalDashboard:
    """Create a local dashboard instance.

    Args:
        host: The loopback host to bind to.
        port: The port to bind to.
        api_server: The local API server instance this dashboard serves.

    Returns:
        A configured LocalDashboard instance.
    """
    return LocalDashboard(
        host=host,
        port=port,
        api_server=api_server,
    )

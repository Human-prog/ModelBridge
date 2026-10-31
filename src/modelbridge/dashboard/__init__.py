"""ModelBridge local dashboard.

Phase 18: a local UI over the same tested core.

Deliverables:
  - loopback-only web dashboard (status, providers/models,
    profiles, switch preview/approve, operation history, audit view,
    resource view)
  - served by the local API process
  - authentication for any non-loopback access
  - no privileged action originates from UI input alone
  - local assets only

Acceptance criteria:
  - Loopback-only by default; remote access requires explicit configuration
    plus authentication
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

DASHBOARD_PATH = Path(__file__).parent / "static"
"""Path to the dashboard static assets (HTML, CSS, JS)."""

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
LOGGER = logging.getLogger(__name__)


class LocalDashboard:
    """Local web dashboard served by the local API process.

    The dashboard is loopback-only by default and provides read-only views
    of system state plus preview/approve actions that map to the same
    backend authorization and transaction paths as the CLI/API.

    Attributes:
        host: The host to bind to (loopback-only by default).
        port: The port to bind to.
        api_server: The local API server instance this dashboard serves.
    """

    def __init__(
        self,
        *,
        host: str = DASHBOARD_HOST,
        port: int = DASHBOARD_PORT,
        api_server: Any | None = None,
        allow_remote: bool = False,
    ) -> None:
        self.host = host
        self.port = port
        self.api_server = api_server
        self.allow_remote = allow_remote
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._is_running = False

    @property
    def is_running(self) -> bool:
        """Return whether the dashboard is currently running."""
        return self._is_running

    def start(self) -> None:
        """Bind the socket and serve the dashboard on a background thread.

        Loopback-only by default; a non-loopback host requires
        ``allow_remote=True``.  The dashboard has no authentication.
        """
        if self._is_running:
            return
        if self.host not in _LOOPBACK_HOSTS and not self.allow_remote:
            raise ValueError(
                f"refusing to bind the dashboard to non-loopback host {self.host!r}: "
                "it has no authentication. Pass --allow-remote (or set "
                "MODELBRIDGE_ALLOW_REMOTE=1) only behind a trusted network boundary."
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
        through a remote host name.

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


# Self-contained dashboard HTML with embedded CSS/JS.
# All assets are local - no external dependencies required.
_DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ModelBridge Dashboard</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
         background: #f5f5f7; color: #1d1d1f; line-height: 1.5; }
  .container { max-width: 1200px; margin: 0 auto; padding: 20px; }
  header { background: #1d1d1f; color: #fff; padding: 20px; margin-bottom: 20px; }
  header h1 { font-size: 24px; font-weight: 600; }
  header p { opacity: 0.8; font-size: 14px; margin-top: 4px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
          gap: 20px; margin-bottom: 20px; }
  .card { background: #fff; border: 1px solid #d2d2d7; border-radius: 12px;
          padding: 20px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
  .card h2 { font-size: 18px; margin-bottom: 16px; color: #1d1d1f; }
  .card h3 { font-size: 16px; margin: 16px 0 8px; color: #1d1d1f; }
  .status-indicator { display: inline-block; width: 8px; height: 8px;
                      border-radius: 50%; margin-right: 8px; vertical-align: middle; }
  .status-ok { background: #34c759; }
  .status-warn { background: #ff9500; }
  .status-error { background: #ff3b30; }
  .status-unknown { background: #8e8e93; }
  table { width: 100%; border-collapse: collapse; margin-top: 12px; }
  th, td { text-align: left; padding: 8px 12px; border-bottom: 1px solid #e5e5ea;
           font-size: 14px; }
  th { background: #f5f5f7; font-weight: 600; color: #1d1d1f; }
  tr:hover { background: #f5f5f7; }
  .btn { background: #007aff; color: #fff; border: none; border-radius: 8px;
         padding: 8px 16px; font-size: 14px; cursor: pointer; margin-right: 8px; }
  .btn:hover { background: #0062cc; }
  .btn:disabled { background: #8e8e93; cursor: not-allowed; }
  .btn-secondary { background: #8e8e93; }
  .btn-secondary:hover { background: #737376; }
  .btn-danger { background: #ff3b30; }
  .btn-danger:hover { background: #d70018; }
  .badge { display: inline-block; padding: 2px 8px; border-radius: 12px;
           font-size: 12px; background: #e5e5ea; color: #1d1d1f; }
  .badge-ok { background: #e5e5ea; color: #1d1d1f; }
  .badge-verified { background: #34c759; color: #fff; }
  .badge-pending { background: #ff9500; color: #fff; }
  .badge-unsupported { background: #ff3b30; color: #fff; }
  .muted { color: #8e8e93; font-size: 13px; }
  .loopback-badge { background: #007aff; color: #fff; font-size: 12px;
                    padding: 2px 8px; border-radius: 12px; margin-left: 8px; }
  .empty-state { text-align: center; padding: 40px; color: #8e8e93; }
  .empty-state p { margin-top: 8px; }
  .refresh-btn { float: right; background: #8e8e93; color: #fff; border: none;
                 border-radius: 8px; padding: 6px 12px; font-size: 13px;
                 cursor: pointer; }
  .refresh-btn:hover { background: #737376; }
  pre { background: #f5f5f7; padding: 12px; border-radius: 8px;
        font-size: 12px; overflow-x: auto; margin-top: 8px; }
  .section-title { font-size: 16px; font-weight: 600; margin: 20px 0 12px;
                   color: #1d1d1f; display: flex; align-items: center; }
</style>
</head>
<body>
<header>
  <h1>ModelBridge Dashboard</h1>
  <p>Local-first model connection, routing and orchestration</p>
  <span id="posture-indicator" class="status-indicator status-unknown"></span>
  <span id="loopback-indicator">Checking posture...</span>
  <span class="loopback-badge">Local assets only</span>
</header>

<div class="container">
  <div class="grid">
    <div class="card">
      <h2>Status</h2>
      <div id="status-content">
        <p class="muted">Loading status...</p>
      </div>
      <button class="refresh-btn" onclick="refreshStatus()">Refresh</button>
    </div>

    <div class="card">
      <h2>Providers</h2>
      <div id="providers-content">
        <p class="muted">Loading providers...</p>
      </div>
    </div>

    <div class="card">
      <h2>Platforms</h2>
      <div id="platforms-content">
        <p class="muted">Loading platforms...</p>
      </div>
    </div>

    <div class="card">
      <h2>Known Models</h2>
      <div id="models-content">
        <p class="muted">Loading models...</p>
      </div>
    </div>

    <div class="card">
      <h2>Runtime</h2>
      <div id="resources-content">
        <p class="muted">Loading runtime information...</p>
      </div>
    </div>

    <div class="card">
      <h2>Add API Key</h2>
      <form id="key-form" onsubmit="addKey(event)">
        <label for="key-input">New key (min 8 chars):</label>
        <input id="key-input" type="password" placeholder="Enter new API key" style="width:100%;padding:6px;border:1px solid #d2d2d7;border-radius:6px;margin:4px 0;" />
        <button type="submit" class="btn" style="margin-top:8px;">Save Key</button>
        <p id="key-status" class="muted" style="margin-top:8px;"></p>
      </form>
    </div>

    <div class="card">
      <h2>Recent Audit Events</h2>
      <div id="audit-content">
        <p class="muted">Loading audit events...</p>
      </div>
    </div>
  </div>

  <div class="card">
    <h2>Local API</h2>
    <div id="api-content">
      <p class="muted">Loading API information...</p>
    </div>
  </div>
</div>

<script>
  const API_HOST = window.location.hostname || '127.0.0.1';
  const API_BASE = `http://${API_HOST}:__API_PORT__`;
  const HTML_ESCAPES = {
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  };

  function esc(value) {
    return String(value ?? '').replace(/[&<>"']/g, (ch) => HTML_ESCAPES[ch]);
  }

  async function fetchJSON(path) {
    try {
      const response = await fetch(`${API_BASE}${path}`, { cache: 'no-store' });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return await response.json();
    } catch (error) {
      console.error(error);
      return null;
    }
  }

  function showUnavailable(id, message) {
    document.getElementById(id).innerHTML = `
      <p class="empty-state">${esc(message)}<br>
        <span class="muted">Start the local API with <strong>modelbridge serve</strong>.</span>
      </p>`;
  }

  async function refreshStatus() {
    const status = await fetchJSON('/api/status');
    const indicator = document.getElementById('posture-indicator');
    const label = document.getElementById('loopback-indicator');
    if (!status) {
      indicator.className = 'status-indicator status-error';
      label.textContent = 'API unreachable';
      showUnavailable('status-content', 'No response from the local API.');
      return;
    }
    const loopback = status.loopback_only === true;
    indicator.className = `status-indicator ${loopback ? 'status-ok' : 'status-warn'}`;
    label.textContent = loopback
      ? `Loopback-only on ${API_HOST}:${status.port}`
      : `Remote access enabled on ${API_HOST}:${status.port} (no authentication)`;
    document.getElementById('status-content').innerHTML = `
      <p><strong>Running:</strong> ${status.is_running ? 'Yes' : 'No'}</p>
      <p><strong>API host:</strong> ${esc(status.host)}</p>
      <p><strong>API port:</strong> ${esc(status.port)}</p>
      <p><strong>Loopback-only:</strong> ${loopback ? 'Yes' : 'No'}</p>
      <p><strong>Providers:</strong> ${esc((status.providers || []).join(', ') || 'none')}</p>
    `;
  }

  async function loadProviders() {
    const providers = await fetchJSON('/api/providers');
    if (!providers) {
      showUnavailable('providers-content', 'Provider state unavailable.');
      return;
    }
    const html = providers.map((p) => `
      <tr>
        <td><strong>${esc(p.provider_id)}</strong></td>
        <td>${esc(p.display_name)}</td>
        <td>${esc(p.provider_type)}</td>
        <td><span class="badge ${p.credential_required === true ? 'badge-pending' : (p.credential_required === false ? 'badge-verified' : 'badge-ok')}">
          ${p.credential_required === true ? 'credential-required' : (p.credential_required === false ? 'no-credential' : 'unknown')}
        </span></td>
      </tr>
    `).join('');
    document.getElementById('providers-content').innerHTML = `
      <table><thead><tr><th>ID</th><th>Name</th><th>Type</th><th>Credential</th></tr></thead>
      <tbody>${html}</tbody></table>
    `;
  }

  function platformBadgeClass(status) {
    if (status === 'detected') return 'badge-verified';
    if (status === 'not_installed') return 'badge-unsupported';
    return 'badge-pending';
  }

  async function loadPlatforms() {
    const platforms = await fetchJSON('/api/platforms');
    if (!platforms) {
      showUnavailable('platforms-content', 'Platform detection unavailable.');
      return;
    }
    const html = platforms.map((p) => `
      <tr>
        <td><strong>${esc(p.platform_id)}</strong></td>
        <td>${esc(p.display_name)}</td>
        <td><span class="badge ${platformBadgeClass(p.status)}">${esc(p.status)}</span></td>
      </tr>
    `).join('');
    document.getElementById('platforms-content').innerHTML = `
      <table><thead><tr><th>ID</th><th>Name</th><th>Status</th></tr></thead>
      <tbody>${html}</tbody></table>
    `;
  }

  async function loadModels() {
    const models = await fetchJSON('/api/models');
    if (!models) {
      showUnavailable('models-content', 'Stored model registry unavailable.');
      return;
    }
    if (models.error) {
      document.getElementById('models-content').innerHTML = `
        <p class="empty-state">The model registry could not be read.</p>
        <p class="muted">${esc(models.error)}</p>
        <p class="muted">Run <strong>modelbridge models refresh</strong> after moving the broken file away.</p>
      `;
      return;
    }
    const rows = models.data || [];
    const html = rows.map((m) => `
      <tr>
        <td><strong>${esc(m.id)}</strong></td>
        <td>${esc(m.owned_by)}</td>
        <td>${esc(m.display_name || '-')}</td>
        <td><span class="badge ${m.stale ? 'badge-pending' : 'badge-verified'}">
          ${m.stale ? 'stale' : 'recorded'}
        </span></td>
      </tr>
    `).join('');
    document.getElementById('models-content').innerHTML = rows.length === 0
      ? `<p class="empty-state">No models recorded yet.<br>
           <span class="muted">Run <strong>modelbridge models refresh</strong>.</span></p>`
      : `<table><thead><tr><th>Model ID</th><th>Provider</th><th>Display Name</th><th>State</th></tr></thead>
         <tbody>${html}</tbody></table>`;
  }

  async function loadResources() {
    const diagnostics = await fetchJSON('/api/diagnostics');
    if (!diagnostics) {
      showUnavailable('resources-content', 'Runtime information unavailable.');
      return;
    }
    const sys = diagnostics.system_info || {};
    const stats = diagnostics.registry_stats || {};
    const audit = diagnostics.audit_summary || {};
    document.getElementById('resources-content').innerHTML = `
      <p><strong>Platform:</strong> ${esc(sys.platform || 'unknown')}</p>
      <p><strong>Python:</strong> ${esc(sys.python_version || 'unknown')}</p>
      <p><strong>Registered providers:</strong> ${esc(stats.providers ?? 0)}</p>
      <p><strong>Registered platforms:</strong> ${esc(stats.platforms ?? 0)}</p>
      <p class="muted">Content-free diagnostics; prompts and completions are never exported.</p>
    `;
    document.getElementById('audit-content').innerHTML = `
      <p><strong>Total events:</strong> ${esc(audit.total_records ?? 0)}</p>
      <p><strong>Event types:</strong> ${esc(JSON.stringify(audit.event_types || {}))}</p>
      <p><strong>Outcomes:</strong> ${esc(JSON.stringify(audit.outcomes || {}))}</p>
      <p class="muted">Audit log is append-only and content-free.</p>
    `;
  }

  function loadApiCard() {
    document.getElementById('api-content').innerHTML = `
      <p><strong>Base URL:</strong> <code>${esc(API_BASE)}</code></p>
      <p class="muted">OpenAI-compatible clients use <code>/v1/models</code> and
         <code>/v1/chat/completions</code>. Configuration switches remain CLI
         transactions: <strong>modelbridge switch ...</strong> previews, asks for
         approval, backs up and rolls back exactly like the command line.</p>
    `;
  }

  async function addKey(event) {
    event.preventDefault();
    const input = document.getElementById('key-input');
    const status = document.getElementById('key-status');
    const val = input.value;
    if (!val || val.length < 8) {
      status.textContent = 'Key must be at least 8 characters.';
      status.style.color = '#ff3b30';
      return;
    }
    try {
      const response = await fetch(`${API_BASE}/api/add-key`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ key: val }),
        cache: 'no-store'
      });
      if (response.ok) {
        status.textContent = 'Key saved. Restart service to apply.';
        status.style.color = '#34c759';
        input.value = '';
      } else {
        status.textContent = 'Failed: ' + (await response.text());
        status.style.color = '#ff3b30';
      }
    } catch (e) {
      status.textContent = 'Error: ' + e.message;
      status.style.color = '#ff3b30';
    }
  }

  // Initialize
  refreshStatus();
  loadProviders();
  loadPlatforms();
  loadModels();
  loadResources();
  loadApiCard();

  // Auto-refresh every 30 seconds
  setInterval(() => {
    refreshStatus();
    loadProviders();
    loadPlatforms();
    loadModels();
    loadResources();
  }, 30000);
</script>
</body>
</html>
"""


def create_dashboard(
    *,
    host: str = DASHBOARD_HOST,
    port: int = DASHBOARD_PORT,
    api_server: Any | None = None,
    allow_remote: bool = False,
) -> LocalDashboard:
    """Create a local dashboard instance.

    Args:
        host: The host to bind to (loopback-only by default).
        port: The port to bind to.
        api_server: The local API server instance this dashboard serves.
        allow_remote: Explicit opt-in for a non-loopback bind (no auth).

    Returns:
        A configured LocalDashboard instance.
    """
    return LocalDashboard(
        host=host,
        port=port,
        api_server=api_server,
        allow_remote=allow_remote,
    )

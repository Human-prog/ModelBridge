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
  :root {
    --bg: #0b0e13;
    --card: #111827;
    --card-hover: #161e30;
    --border: #374151;
    --border-hover: #4b5563;
    --text: #e5e7eb;
    --text-muted: #9ca3af;
    --accent: #60a5fa;
    --accent-hover: #3b82f6;
    --success: #4ade80;
    --warning: #fbbf24;
    --danger: #f87171;
    --muted-bg: #1f2937;
    --code-bg: #0b1120;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
         background: var(--bg); color: var(--text); line-height: 1.5; }
  .container { max-width: 1000px; margin: 0 auto; padding: 24px; }
  header { padding: 0 0 28px; border-bottom: 1px solid var(--border); margin-bottom: 24px; }
  header h1 { font-size: 26px; font-weight: 700; letter-spacing: -0.5px; }
  header p { color: var(--text-muted); font-size: 14px; margin-top: 6px; }
  .status-indicator { display: inline-block; width: 8px; height: 8px;
                      border-radius: 50%; margin-right: 8px; vertical-align: middle; flex-shrink: 0; }
  .status-ok { background: var(--success); box-shadow: 0 0 0 4px rgba(74, 222, 128, 0.2); }
  .status-warn { background: var(--warning); box-shadow: 0 0 0 4px rgba(251, 191, 36, 0.2); }
  .status-error { background: var(--danger); box-shadow: 0 0 0 4px rgba(248, 113, 113, 0.2); }
  .status-unknown { background: var(--text-muted); box-shadow: 0 0 0 4px rgba(156, 163, 175, 0.2); }
  .loopback-badge { display: inline-flex; align-items: center; gap: 6px; margin-left: 10px;
                    background: var(--muted-bg); border: 1px solid var(--border);
                    color: var(--accent); font-size: 11px; font-weight: 600;
                    padding: 2px 8px; border-radius: 10px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
          gap: 16px; margin-bottom: 24px; }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 12px;
          padding: 20px; transition: border-color 0.2s, box-shadow 0.2s; }
  .card:hover { border-color: var(--border-hover); box-shadow: 0 8px 24px -4px rgba(0,0,0,0.35); }
  .card h2 { font-size: 17px; font-weight: 700; margin-bottom: 8px; color: var(--text); letter-spacing: -0.3px; }
  .card h3 { font-size: 14px; font-weight: 600; margin: 14px 0 6px; color: var(--text); }
  .card p { font-size: 13.5px; color: var(--text-muted); line-height: 1.6; }
  .muted { color: var(--text-muted); font-size: 12.5px; }
  .section-title { font-size: 12px; font-weight: 700; letter-spacing: 0.5px; text-transform: uppercase;
                   color: var(--text-muted); margin: 18px 0 8px; display: flex; align-items: center; gap: 8px; }
  table { width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 13px; }
  th, td { text-align: left; padding: 10px 12px; border-bottom: 1px solid var(--border); color: var(--text); }
  th { font-weight: 700; color: var(--text-muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.4px; }
  tr:hover { background: rgba(255,255,255,0.03); }
  .btn { display: inline-flex; align-items: center; gap: 6px; background: var(--accent); color: #07142c;
         border: none; border-radius: 8px; padding: 7px 14px; font-size: 13px; font-weight: 700;
         cursor: pointer; transition: background 0.15s, transform 0.05s; }
  .btn:hover { background: var(--accent-hover); }
  .btn:active { transform: translateY(0.5px); }
  .btn:disabled { background: #475569; color: #94a3b8; cursor: not-allowed; }
  .btn-secondary { background: transparent; color: var(--text); border: 1px solid var(--border);
                   border-radius: 8px; padding: 7px 14px; font-size: 13px; font-weight: 600;
                   cursor: pointer; transition: all 0.15s; }
  .btn-secondary:hover { border-color: var(--border-hover); background: var(--muted-bg); }
  .btn-secondary:disabled { opacity: 0.5; cursor: not-allowed; }
  .btn-outline { background: transparent; color: var(--accent); border: 1px solid var(--accent);
                 border-radius: 8px; padding: 7px 14px; font-size: 13px; font-weight: 700;
                 cursor: pointer; transition: all 0.15s; }
  .btn-outline:hover { background: var(--accent); color: #07142c; }
  .badge { display: inline-flex; align-items: center; gap: 6px; padding: 2px 10px; border-radius: 999px;
           font-size: 11px; font-weight: 700; letter-spacing: 0.3px; border: 1px solid transparent; }
  .badge-ok { background: rgba(74, 222, 128, 0.12); color: var(--success); border-color: rgba(74, 222, 128, 0.35); }
  .badge-verified { background: rgba(74, 222, 128, 0.12); color: var(--success); border-color: rgba(74, 222, 128, 0.35); }
  .badge-pending { background: rgba(251, 191, 36, 0.12); color: var(--warning); border-color: rgba(251, 191, 36, 0.35); }
  .badge-unsupported { background: rgba(248, 113, 113, 0.12); color: var(--danger); border-color: rgba(248, 113, 113, 0.35); }
  label { display: block; font-size: 12px; font-weight: 700; color: var(--text); margin-bottom: 4px; letter-spacing: 0.3px; }
  select, input { width: 100%; background: var(--muted-bg); border: 1px solid var(--border);
                  color: var(--text); border-radius: 8px; padding: 8px 12px; font-size: 13px;
                  appearance: none; transition: border-color 0.15s, box-shadow 0.15s; }
  select:focus, input:focus { outline: none; border-color: var(--accent); box-shadow: 0 0 0 3px rgba(96, 165, 250, 0.15); }
  select option { background: var(--card); color: var(--text); }
  select[multiple], select[size] { height: auto; }
  .result-panel { background: var(--code-bg); border: 1px solid var(--border); border-radius: 10px;
                  padding: 14px; margin-top: 12px; font-size: 12.5px; color: var(--text); }
  .result-panel p { margin: 6px 0; }
  .result-panel pre { background: transparent; padding: 0; margin: 8px 0 0; font-size: 11.5px;
                      color: var(--text-muted); overflow-x: auto; border: none; white-space: pre-wrap; word-break: break-all; }
  .result-panel pre code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
  .empty-state { text-align: center; padding: 52px 24px; color: var(--text-muted); }
  .empty-state p { margin-top: 12px; font-size: 13px; }
  .refresh-btn { background: transparent; color: var(--text-muted); border: 1px solid var(--border);
                 border-radius: 8px; padding: 6px 12px; font-size: 12px; cursor: pointer; transition: all 0.15s; }
  .refresh-btn:hover { border-color: var(--border-hover); color: var(--text); background: var(--muted-bg); }
  pre { background: var(--code-bg); border: 1px solid var(--border); border-radius: 8px;
        padding: 12px; font-size: 11.5px; overflow-x: auto; margin-top: 8px; color: var(--text-muted); }
  .section-title { font-size: 13px; font-weight: 700; letter-spacing: 0.4px; text-transform: uppercase;
                   color: var(--text-muted); margin: 20px 0 10px; display: flex; align-items: center; }
  .field-row { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 10px; }
  .switch-field { flex: 1 1 150px; min-width: 150px; display: flex; flex-direction: column; gap: 4px; }
  .action-row { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; }
</style>
</head>
<body>
<header>
  <h1>ModelBridge Dashboard</h1>
  <p>Local-first model connection, routing and orchestration</p>
  <span id="posture-indicator" class="status-indicator status-unknown"></span>
  <span id="loopback-indicator">Checking posture...</span>
  <span class="loopback-badge">Loopback only</span>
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
        <input id="key-input" type="password" placeholder="Enter new API key" />
        <button type="submit" class="btn" style="margin-top:8px;">Save Key</button>
        <p id="key-status" class="muted" style="margin-top:8px;"></p>
      </form>
    </div>

    <div class="card">
      <h2>Switch Preview / Approve</h2>
      <p class="muted" style="margin-bottom:10px;">Preview a configuration switch before applying it. Nothing is written until you approve.</p>
      <div class="field-row">
        <label class="switch-field">
          Provider
          <select id="switch-provider">
            <option value="">Select provider</option>
          </select>
        </label>
        <label class="switch-field">
          Model
          <select id="switch-model">
            <option value="">Select model</option>
          </select>
        </label>
        <label class="switch-field">
          Platform
          <select id="switch-platform">
            <option value="">Select platform</option>
          </select>
        </label>
      </div>
      <div class="action-row">
        <button class="btn" onclick="previewSwitch()">Preview</button>
        <button class="btn btn-secondary" id="switch-approve" onclick="approveSwitch()" disabled>Approve</button>
        <button class="btn btn-secondary" onclick="loadSwitchCard()">Refresh</button>
      </div>
      <div id="switch-result"></div>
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

  <div class="card">
    <h2>Analytics</h2>
    <div id="analytics-content">
      <p class="muted">Loading metrics...</p>
    </div>
  </div>

  <div class="card">
    <h2>Estimated Cost</h2>
    <div id="cost-content">
      <p class="muted">Loading cost breakdown...</p>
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

  async function loadAnalytics() {
    const envelope = await fetchJSON('/api/analytics/metrics');
    if (!envelope) {
      document.getElementById('analytics-content').innerHTML =
        '<p class="muted">Analytics unavailable.</p>';
      return;
    }
    const metrics = envelope?.metrics || {};
    const tokens = metrics.tokens || {};
    const modelsUsed = metrics.models_used || {};
    const modelRows = Object.entries(modelsUsed).map(([model, m]) => `
      <tr>
        <td><strong>${esc(model)}</strong></td>
        <td>${esc(m.requests ?? 0)}</td>
        <td>${esc(m.prompt_tokens ?? 0)}</td>
        <td>${esc(m.completion_tokens ?? 0)}</td>
        <td>${esc(m.total_tokens ?? 0)}</td>
      </tr>
    `).join('');
    document.getElementById('analytics-content').innerHTML = `
      <p><strong>Total requests:</strong> ${esc(metrics.total_requests ?? 0)}</p>
      <p><strong>Successful:</strong> ${esc((metrics.total_requests ?? 0) - (metrics.total_errors ?? 0))}</p>
      <p><strong>Failures:</strong> ${esc(metrics.total_errors ?? 0)}</p>
      <p><strong>Total tokens:</strong> ${esc(tokens.total ?? 0)}
         (prompt: ${esc(tokens.prompt ?? 0)}, completion: ${esc(tokens.completion ?? 0)})</p>
      <div style="margin-top:12px;">
        <table><thead><tr><th>Model</th><th>Requests</th><th>Prompt Tokens</th><th>Completion Tokens</th><th>Total Tokens</th></tr></thead>
        <tbody>${modelRows || '<tr><td colspan="5" class="empty-state">No model usage yet.</td></tr>'}</tbody></table>
      </div>
      <p class="muted">Request and token counts are content-free; prompts and completions are never logged.</p>
    `;
  }

  async function loadCostEstimation() {
    const cost = await fetchJSON('/api/analytics/cost');
    if (!cost) {
      document.getElementById('cost-content').innerHTML =
        '<p class="muted">Cost estimation unavailable.</p>';
      return;
    }
    const byModel = cost.by_model || [];
    const modelRows = byModel.map((m) => `
      <tr>
        <td><strong>${esc(m.model)}</strong></td>
        <td>${esc(m.requests ?? 0)}</td>
        <td>${esc(m.total_tokens ?? 0)}</td>
        <td>$${Number(m.estimated_usd ?? 0).toFixed(4)}</td>
        <td><span class="muted">${esc(m.pricing_basis || 'estimate')}</span></td>
      </tr>
    `).join('');
    document.getElementById('cost-content').innerHTML = `
      <p><strong>Estimated total:</strong> $${Number(cost.estimated_total_usd ?? 0).toFixed(4)} USD</p>
      <p><strong>Pricing basis:</strong> ${esc(String(cost.default_pricing_per_1k?.prompt ?? 'N/A'))} prompt / ${esc(String(cost.default_pricing_per_1k?.completion ?? 'N/A'))} completion per 1K tokens (default)</p>
      <div style="margin-top:12px;">
        <table><thead><tr><th>Model</th><th>Requests</th><th>Tokens</th><th>Estimated Cost</th><th>Basis</th></tr></thead>
        <tbody>${modelRows || '<tr><td colspan="5" class="empty-state">No cost data yet.</td></tr>'}</tbody></table>
      </div>
      <p class="muted">${esc(cost.note || 'Planning estimates only; actual provider pricing may differ.')}</p>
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

  /* ---------- Switch preview / approve ---------- */

  async function postJSON(path, body) {
    try {
      const response = await fetch(`${API_BASE}${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
        cache: 'no-store',
      });
      let json;
      try { json = await response.json(); } catch { json = {}; }
      if (!response.ok) {
        return { error: json.error || `HTTP ${response.status}` };
      }
      return json;
    } catch (error) {
      console.error('switch request failed:', error);
      return null;
    }
  }

  function escSwitch(text) {
    if (text == null) return '';
    return String(text)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function badgeFor(outcome) {
    const o = String(outcome || '').toLowerCase();
    if (o === 'success') return 'badge-verified';
    if (o === 'refused') return 'badge-unsupported';
    if (o === 'failed') return 'badge-unsupported';
    if (o === 'pending') return 'badge-pending';
    return 'badge-ok';
  }

  function renderSwitchResult(result) {
    // Everything inserted via innerHTML passes through escSwitch() (HTML entity escaping)
    // first, so untrusted strings can never execute as markup.
    const out = result.outcome || {};
    const oOutcome = String(out.outcome || 'unknown');
    const oPhase = String(out.phase || '');
    const oMessage = String(out.message || '');
    let html = `<p><strong>Outcome:</strong> <span class="badge ${badgeFor(oOutcome)}">${escSwitch(oOutcome)}</span></p>`;
    if (oPhase) html += `<p><strong>Phase:</strong> ${escSwitch(oPhase)}</p>`;
    if (oMessage) html += `<p><strong>Message:</strong> ${escSwitch(oMessage)}</p>`;
    ['pre_validation', 'post_validation'].forEach((label) => {
      const v = result[label];
      if (v) {
        const passed = v.passed ?? v.result ?? v;
        html += `<p><strong>${label.replace(/_/g, ' ').toUpperCase()}:</strong> ${escSwitch(String(passed))}</p>`;
      }
    });
    if (result.plan) {
      html += `<p><strong>Plan:</strong></p><pre class="switch-assessment">${escSwitch(JSON.stringify(result.plan, null, 2))}</pre>`;
    }
    if (result.assessment) {
      html += `<p><strong>Assessment:</strong></p><pre class="switch-assessment">${escSwitch(JSON.stringify(result.assessment, null, 2))}</pre>`;
    }
    document.getElementById('switch-result').innerHTML =
      `<div class="result-panel">${html}</div>`;
  }

  async function loadSwitchCard() {
    const resultArea = document.getElementById('switch-result');
    resultArea.innerHTML = '';
    document.getElementById('switch-approve').disabled = true;
    try {
      const [providers, models, platforms] = await Promise.all([
        fetchJSON(`${API_BASE}/api/providers`),
        fetchJSON(`${API_BASE}/api/models`),
        fetchJSON(`${API_BASE}/api/platforms`),
      ]);
      const provSel = document.getElementById('switch-provider');
      const modSel = document.getElementById('switch-model');
      const platSel = document.getElementById('switch-platform');
      provSel.innerHTML = '<option value="">Select provider</option>' +
        ((providers || []).map((p) => `<option value="${escSwitch(String(p.provider_id))}">${escSwitch(String(p.display_name || p.provider_id))}</option>`).join(''));
      platSel.innerHTML = '<option value="">Select platform</option>' +
        ((platforms || []).map((p) => `<option value="${escSwitch(String(p.platform_id))}">${escSwitch(String(p.display_name || p.platform_id))}</option>`).join(''));
      const allModels = Array.isArray(models) ? models : (models && models.data) || [];
      provSel.onchange = () => {
        modSel.innerHTML = '<option value="">Select model</option>';
        const pid = provSel.value;
        if (!pid) return;
        const filtered = allModels.filter((m) => m && String(m.owned_by) === pid);
        modSel.innerHTML += filtered.map((m) => `<option value="${escSwitch(String(m.id))}">${escSwitch(String(m.display_name || m.id))}</option>`).join('');
      };
    } catch (error) {
      resultArea.innerHTML = `<p class="empty-state">Unable to load switch options: ${escSwitch(error.message)}</p>`;
    }
  }

  async function previewSwitch() {
    const provider = document.getElementById('switch-provider').value;
    const model = document.getElementById('switch-model').value;
    const platform = document.getElementById('switch-platform').value;
    const resultArea = document.getElementById('switch-result');
    if (!provider || !model || !platform) {
      resultArea.innerHTML = '<p class="empty-state">Please select a provider, model and platform.</p>';
      document.getElementById('switch-approve').disabled = true;
      return;
    }
    const url = `${API_BASE}/api/switch/preview?provider=${encodeURIComponent(provider)}&model=${encodeURIComponent(model)}&platform=${encodeURIComponent(platform)}`;
    let result;
    try {
      result = await fetchJSON(url);
    } catch (error) {
      result = null;
    }
    document.getElementById('switch-approve').disabled = true;
    if (!result) {
      resultArea.innerHTML = '<p class="empty-state">Preview failed. Is the local API server running?</p>';
      return;
    }
    if (result.error) {
      resultArea.innerHTML = `<p class="empty-state">${escSwitch(result.error)}</p>`;
      return;
    }
    renderSwitchResult(result);
    if (result.outcome && String(result.outcome.outcome || '').toLowerCase() === 'success') {
      document.getElementById('switch-approve').disabled = false;
    }
  }

  async function approveSwitch() {
    const provider = document.getElementById('switch-provider').value;
    const model = document.getElementById('switch-model').value;
    const platform = document.getElementById('switch-platform').value;
    const btn = document.getElementById('switch-approve');
    const resultArea = document.getElementById('switch-result');
    btn.disabled = true;
    btn.textContent = 'Applying...';
    let result;
    try {
      result = await postJSON(`${API_BASE}/api/switch/approve`, {
        provider, model, platform,
      });
    } catch (error) {
      result = null;
    }
    btn.textContent = 'Approve';
    if (!result) {
      resultArea.innerHTML = '<p class="empty-state">Apply failed. Is the local API server running?</p>';
      btn.disabled = false;
      return;
    }
    if (result.error) {
      resultArea.innerHTML = `<p class="empty-state">${escSwitch(result.error)}</p>`;
      btn.disabled = false;
      return;
    }
    renderSwitchResult(result);
    const ok = result.outcome && String(result.outcome.outcome || '').toLowerCase() === 'success';
    btn.disabled = ok; // applied successfully; otherwise allow retry
  }

  // Initialize
  refreshStatus();
  loadProviders();
  loadPlatforms();
  loadModels();
  loadResources();
  loadSwitchCard();
  loadApiCard();
  loadAnalytics();
  loadCostEstimation();

  // Auto-refresh every 30 seconds
  setInterval(() => {
    refreshStatus();
    loadProviders();
    loadPlatforms();
    loadModels();
    loadResources();
    loadSwitchCard();
    loadAnalytics();
    loadCostEstimation();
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

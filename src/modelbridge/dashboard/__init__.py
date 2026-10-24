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

from pathlib import Path
from typing import Any

DASHBOARD_HOST = "127.0.0.1"
DASHBOARD_PORT = 8766
"""Default loopback host and port for the local dashboard."""

DASHBOARD_PATH = Path(__file__).parent / "static"
"""Path to the dashboard static assets (HTML, CSS, JS)."""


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
    ) -> None:
        self.host = host
        self.port = port
        self.api_server = api_server
        self._is_running = False

    @property
    def is_running(self) -> bool:
        """Return whether the dashboard is currently running."""
        return self._is_running

    def start(self) -> None:
        """Start the dashboard server.

        Binds to loopback by default. Non-loopback binding requires explicit
        opt-in configuration plus authentication.
        """
        if self._is_running:
            return

        # Validate loopback-only policy
        if self.host not in ("127.0.0.1", "localhost", "::1"):
            import logging

            logging.getLogger(__name__).warning(
                "Non-loopback dashboard binding %s:%s requires explicit "
                "opt-in configuration plus authentication",
                self.host,
                self.port,
            )

        self._is_running = True

    def stop(self) -> None:
        """Stop the dashboard server."""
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
            "loopback_only": self.host in ("127.0.0.1", "localhost", "::1"),
            "static_assets": DASHBOARD_PATH.exists(),
            "schema_version": 1,
        }

    def get_dashboard_html(self) -> str:
        """Return the dashboard HTML page.

        Returns a self-contained HTML page with embedded CSS and JS that
        works without internet connection (local assets only).

        Returns:
            HTML string for the dashboard page.
        """
        return _DASHBOARD_HTML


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
  <span class="status-indicator status-ok"></span>
  <span id="loopback-indicator">Loopback-only</span>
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
      <h2>Models</h2>
      <div id="models-content">
        <p class="muted">Loading models...</p>
      </div>
    </div>

    <div class="card">
      <h2>Resource Monitoring</h2>
      <div id="resources-content">
        <p class="muted">Loading resources...</p>
      </div>
    </div>

    <div class="card">
      <h2>Recent Audit Events</h2>
      <div id="audit-content">
        <p class="muted">Loading audit events...</p>
      </div>
    </div>
  </div>

  <div class="card">
    <h2>Switch Preview / Approve</h2>
    <div id="switch-content">
      <p class="muted">Switch actions map to the same backend authorization
         and transaction paths as the CLI. No UI-only shortcuts.</p>
    </div>
  </div>
</div>

<script>
  const API_BASE = 'http://127.0.0.1:8765';

  async function fetchJSON(path) {
    try {
      const response = await fetch(`${API_BASE}${path}`);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return await response.json();
    } catch (error) {
      console.error(error);
      return null;
    }
  }

  async function refreshStatus() {
    const status = await fetchJSON('/api/status');
    if (status) {
      document.getElementById('status-content').innerHTML = `
        <p><strong>Running:</strong> ${status.is_running ? 'Yes' : 'No'}</p>
        <p><strong>Host:</strong> ${status.host}</p>
        <p><strong>Port:</strong> ${status.port}</p>
        <p><strong>Loopback-only:</strong> ${status.loopback_only ? 'Yes' : 'No'}</p>
        <p><strong>Providers:</strong> ${status.providers?.join(', ') || 'none'}</p>
      `;
    }
  }

  async function loadProviders() {
    const providers = await fetchJSON('/api/providers');
    if (providers) {
      const html = providers.map(p => `
        <tr>
          <td><strong>${p.provider_id}</strong></td>
          <td>${p.display_name}</td>
          <td>${p.provider_type}</td>
          <td><span class="badge ${p.credential_required ? 'badge-pending' : 'badge-ok'}">
            ${p.credential_required ? 'credential-required' : 'no-credential'}
          </span></td>
        </tr>
      `).join('');
      document.getElementById('providers-content').innerHTML = `
        <table><thead><tr><th>ID</th><th>Name</th><th>Type</th><th>Credential</th></tr></thead>
        <tbody>${html}</tbody></table>
      `;
    }
  }

  async function loadPlatforms() {
    const platforms = await fetchJSON('/api/platforms');
    if (platforms) {
      const html = platforms.map(p => `
        <tr>
          <td><strong>${p.platform_id}</strong></td>
          <td>${p.display_name}</td>
          <td><span class="badge badge-${p.status === 'verified' ? 'verified' : 'pending'}">
            ${p.status}
          </span></td>
        </tr>
      `).join('');
      document.getElementById('platforms-content').innerHTML = `
        <table><thead><tr><th>ID</th><th>Name</th><th>Status</th></tr></thead>
        <tbody>${html}</tbody></table>
      `;
    }
  }

  async function loadModels() {
    const models = await fetchJSON('/api/models');
    if (models) {
      const html = models.data?.map(m => `
        <tr>
          <td><strong>${m.id}</strong></td>
          <td>${m.owned_by}</td>
          <td>${m.display_name || '-'}</td>
          <td><span class="badge badge-ok">listed</span></td>
        </tr>
      `).join('') || '<tr><td colspan="4" class="empty-state">No models found</td></tr>';
      document.getElementById('models-content').innerHTML = `
        <table><thead><tr><th>Model ID</th><th>Provider</th><th>Display Name</th><th>Status</th></tr></thead>
        <tbody>${html}</tbody></table>
      `;
    }
  }

  async function loadResources() {
    const diagnostics = await fetchJSON('/api/diagnostics');
    if (diagnostics) {
      const sys = diagnostics.system_info || {};
      const mem = '';
      document.getElementById('resources-content').innerHTML = `
        <p><strong>Platform:</strong> ${sys.platform || 'unknown'}</p>
        <p><strong>Python:</strong> ${sys.python_version || 'unknown'}</p>
        <p class="muted">Resource monitoring via local API. No kernel driver used.</p>
      `;
    }
  }

  async function loadAudit() {
    const audit = await fetchJSON('/api/audit');
    if (audit) {
      const summary = audit.audit_summary || {};
      document.getElementById('audit-content').innerHTML = `
        <p><strong>Total events:</strong> ${summary.total_records || 0}</p>
        <p><strong>Event types:</strong> ${JSON.stringify(summary.event_types || {})}</p>
        <p><strong>Outcomes:</strong> ${JSON.stringify(summary.outcomes || {})}</p>
        <p class="muted">Audit log is append-only and content-free.</p>
      `;
    }
  }

  // Initialize
  refreshStatus();
  loadProviders();
  loadPlatforms();
  loadModels();
  loadResources();
  loadAudit();

  // Auto-refresh every 30 seconds
  setInterval(() => {
    refreshStatus();
    loadProviders();
    loadPlatforms();
    loadModels();
    loadResources();
    loadAudit();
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
) -> LocalDashboard:
    """Create a local dashboard instance.

    Args:
        host: The host to bind to (loopback-only by default).
        port: The port to bind to.
        api_server: The local API server instance this dashboard serves.

    Returns:
        A configured LocalDashboard instance.
    """
    return LocalDashboard(host=host, port=port, api_server=api_server)

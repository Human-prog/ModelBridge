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

DASHBOARD_PATH = Path(__file__).parent / "static"
"""Path to the dashboard static assets (HTML, CSS, JS)."""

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
    --bg: #0D0E10;
    --surface: #16181B;
    --surface-2: #1D2024;
    --border: #262A2E;
    --text: #F2F1ED;
    --text-dim: #99988F;
    --accent: #E8A33D;
    --ok: #4CAF6D;
    --ask: #E8A33D;
    --deny: #E85D4C;
    --hair: rgba(242,241,237,.045);
    --card: #172235;
    --card-hover: #1d2b3f;
    --border-hover: #3a4a5d;
    --surface-hover: #162237;
    --success: #34D399;
    --warning: #FBBF24;
    --danger: #F87171;
    --muted-bg: #172235;
    --code-bg: #0C121D;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Helvetica Neue', Arial, sans-serif;
         background: radial-gradient(circle at 76% -10%, rgba(14,124,75,.10), transparent 34%),
                     radial-gradient(circle at 10% 20%, rgba(14,124,75,.06), transparent 28%), var(--bg);
         color: var(--text); line-height: 1.5; }
  body { min-height: 100vh; }
  header { max-width:none; margin-left:220px; padding:14px 28px 16px; border-bottom:1px solid var(--border); background:var(--surface); }
  .brand-row { display:flex; align-items:center; justify-content:space-between; gap:20px; }
  .brand-mark { display:inline-flex; align-items:center; gap:10px; color:var(--text); font-weight:750; letter-spacing:-.02em; }
  .brand-dot { width:10px; height:10px; border-radius:50%; background:var(--accent); box-shadow:0 0 0 5px rgba(14,124,75,.13); }
  header h1 { font-size: 23px; font-weight: 750; letter-spacing: -0.03em; margin-top:13px; }
  header p { color: var(--text-muted); font-size: 12px; margin-top: 3px; max-width: 62ch; }
  .top-actions { display:flex; align-items:center; gap:10px; }
  .command-bar { margin-top:14px; width:min(440px,100%); display:flex; align-items:center; gap:9px; background:var(--surface); border:1px solid var(--border); border-radius:7px; padding:9px 12px; color:var(--text-muted); font-size:12px; }
  button.command-bar { margin-top:0; text-align:left; cursor:text; }
  .command-bar kbd { margin-left:auto; color:var(--text-muted); background:var(--card); border:1px solid var(--border); border-radius:4px; padding:2px 6px; font-size:10px; }
  .top-nav { position:fixed; z-index:3; inset:0 auto 0 0; width:220px; padding:18px 12px 74px; display:flex; flex-direction:column; gap:2px; overflow:auto; background:var(--surface); border-right:1px solid var(--border); }
  .top-nav::before { content:'MODELBRIDGE'; color:#eef6ff; font-size:14px; font-weight:800; letter-spacing:-.03em; padding:4px 11px 24px; }
  .top-nav::after { content:'Local workspace  ·  v0.6'; position:absolute; bottom:18px; left:14px; color:#71839b; font-size:10px; }
  .top-nav a { color:#8191a8; text-decoration:none; font-size:12px; font-weight:650; padding:9px 11px; border-radius:6px; white-space:nowrap; }
  .top-nav a:hover, .top-nav a:focus-visible { color:var(--text); background:var(--surface-hover); outline:none; }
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
  .container { max-width: none; margin-left:220px; padding: 26px 28px 56px; }
  .overview { display:grid; grid-template-columns:repeat(3,1fr); gap:14px; margin-bottom:24px; }
  .metric { position:relative; overflow:hidden; background:var(--card); border:1px solid var(--border); border-radius:10px; padding:22px 18px; min-height:112px; transition:transform .22s cubic-bezier(.16,1,.3,1), border-color .22s, box-shadow .22s; }
  .metric::after { content:''; position:absolute; width:120px; height:120px; right:-45px; top:-55px; border-radius:50%; border:1px solid rgba(14,124,75,.10); box-shadow:0 0 0 16px rgba(14,124,75,.025), 0 0 0 32px rgba(14,124,75,.018); pointer-events:none; }
  .metric:hover { transform:translateY(-2px); border-color:#36536d; box-shadow:0 14px 30px -18px rgba(0,0,0,.8); }
  .metric-label { color:var(--text-muted); font-size:11px; text-transform:uppercase; letter-spacing:.08em; font-weight:700; }
  .metric-value { margin-top:8px; font-size:30px; font-weight:760; letter-spacing:-.04em; }
  .metric-note { margin-top:3px; color:var(--text-muted); font-size:11px; }
  .grid { display: grid; grid-template-columns: repeat(12, 1fr); gap: 14px; margin-bottom: 18px; }
  .grid > .card { grid-column: span 4; }
  .grid > .card:nth-child(6), .grid > .card:nth-child(7), .grid > .card:nth-child(8) { grid-column: span 6; }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 12px;
          padding: 18px; transition: border-color 0.2s, box-shadow 0.2s, transform .2s cubic-bezier(.16,1,.3,1); }
  .card:hover { border-color: var(--border-hover); box-shadow: 0 16px 34px -20px rgba(0,0,0,.8); transform:translateY(-1px); }
  .card h2 { font-size: 15px; font-weight: 720; margin-bottom: 9px; color: var(--text); letter-spacing: -0.02em; }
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
  select, input { width: 100%; background: #18222d; border: 1px solid var(--border);
                  color: var(--text); border-radius: 12px; padding: 10px 38px 10px 13px; font-size: 13px;
                  appearance: none; transition: border-color 0.16s, background 0.16s, box-shadow 0.16s, transform 0.16s; }
  select { background-image: linear-gradient(45deg, transparent 50%, #9aa7b4 50%), linear-gradient(135deg, #9aa7b4 50%, transparent 50%);
           background-position: calc(100% - 17px) 52%, calc(100% - 12px) 52%; background-size: 5px 5px, 5px 5px; background-repeat:no-repeat; }
  select:hover, input:hover { border-color: var(--border-hover); background-color: var(--muted-bg); }
  select:focus, input:focus { outline: none; border-color: var(--accent); box-shadow: 0 0 0 4px rgba(14, 124, 75, 0.13); background-color: var(--muted-bg); }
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
  input.api-token-input { padding-right: 13px; }
  .action-row { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; }
  .section-heading { display:flex; align-items:end; justify-content:space-between; gap:16px; margin:24px 0 14px; }
  .section-heading h2 { font-size:26px; letter-spacing:-.04em; }
  .section-heading p { color:var(--text-muted); font-size:12px; }
  .route-view > .section-heading { display:none; }
  .workspace-mark { display:grid; grid-template-columns:10px 1fr; column-gap:9px; align-items:center; padding:8px 10px 26px; color:#eef6ff; font-size:14px; font-weight:800; letter-spacing:-.03em; }
  .workspace-mark .brand-dot { grid-row:span 2; align-self:center; }
  .workspace-mark small { color:#62748a; font-size:9px; font-weight:700; letter-spacing:.1em; margin-top:2px; }
  .nav-group { display:flex; flex-direction:column; gap:2px; margin-bottom:20px; }
  .nav-label { color:#53667d; font-size:9px; font-weight:750; letter-spacing:.14em; padding:0 10px 7px; }
  .top-nav a em { margin-left:auto; color:#7e8da1; font-style:normal; font-size:9px; opacity:.7; }
  .top-nav a { display:flex; align-items:center; gap:8px; }
  .top-nav .nav-group a[href="#overview"]::before, .top-nav .nav-group a[href="#models"]::before, .top-nav .nav-group a[href="#providers"]::before, .top-nav .nav-group a[href="#platforms"]::before { content:'◼'; color:#60738b; font-size:8px; }
  .top-nav::before, .top-nav::after { display:none; content:none; }
  .top-nav a[href="#overview"]:target, .top-nav a.active { background:var(--surface-hover); color:var(--text); box-shadow:inset 2px 0 var(--accent); }
  .workspace-footer { position:absolute; bottom:0; left:0; right:0; display:flex; align-items:center; gap:9px; padding:15px 14px; border-top:1px solid var(--border); color:var(--text-muted); font-size:11px; }
  .workspace-footer small { display:block; color:#6d7e94; font-size:10px; margin-top:3px; }
  .workspace-avatar, .top-avatar { display:grid; place-items:center; flex:none; width:27px; height:27px; border-radius:7px; color:#8edcff; background:#103247; font-size:9px; font-weight:800; }
  .topbar { position:relative; z-index:2; }
  .topbar-row { display:flex; align-items:center; justify-content:space-between; gap:16px; max-width:1180px; }
  .workspace-switcher { position:relative; display:flex; align-items:center; gap:9px; color:#dfe9f1; background:#111922; border:1px solid #263340; border-radius:12px; padding:7px 10px; cursor:pointer; font-size:12px; }
  .workspace-switcher:hover { border-color:#405263; background:#16212b; }
  .workspace-switcher .chevron { color:#7d91a3; font-size:10px; }
  .top-actions { position:relative; }
  .user-menu { position:absolute; z-index:20; top:42px; right:0; width:210px; padding:7px; border:1px solid #304152; border-radius:14px; background:#151f29; box-shadow:0 18px 44px rgba(0,0,0,.42); opacity:0; transform:translateY(-5px); pointer-events:none; transition:opacity .16s ease, transform .16s ease; }
  .user-menu.open { opacity:1; transform:translateY(0); pointer-events:auto; }
  .user-menu button { width:100%; display:flex; align-items:center; gap:9px; border:0; border-radius:9px; background:transparent; color:#dfe7ee; padding:9px 10px; text-align:left; cursor:pointer; font-size:12px; }
  .user-menu button:hover { background:#1d2a36; }
  .user-menu strong { display:block; font-size:12px; }.user-menu small { display:block; color:#8797a6; font-size:10px; margin-top:2px; }
  .user-menu .menu-divider { height:1px; background:#263542; margin:5px 4px; }
  .top-avatar { cursor:pointer; border:1px solid #2d4a5a; }
  .live-strip { display:flex; align-items:center; gap:9px; color:#70d79a; font:600 11px ui-monospace, SFMono-Regular, Menlo, monospace; margin-bottom:12px; }
  .live-dot { width:7px; height:7px; border-radius:50%; background:#57db83; box-shadow:0 0 0 4px rgba(87,219,131,.12); animation:live-pulse 2.4s ease-in-out infinite; }
  @keyframes live-pulse { 0%,100% { box-shadow:0 0 0 3px rgba(87,219,131,.12); } 50% { box-shadow:0 0 0 7px rgba(87,219,131,.03), 0 0 14px rgba(87,219,131,.3); } }
  .strip-divider { width:1px; height:13px; background:#294133; margin:0 4px; }
  .top-icon { color:#71849b; font-size:16px; }
  .top-avatar { border-radius:50%; width:28px; height:28px; }
  .page-heading { display:flex; align-items:end; justify-content:space-between; gap:18px; margin-bottom:24px; }
  .page-heading h1 { font-size:32px; font-weight:760; letter-spacing:-.05em; }
  .page-heading p { color:var(--text-muted); font-size:13px; margin-top:5px; }
  .heading-actions { display:flex; gap:8px; align-items:center; }
  .route-view[hidden] { display:none; }
  .route-view:not([hidden]) { animation: route-in 300ms cubic-bezier(.16,1,.3,1); }
  .route-view:not([hidden]) .card, .route-view:not([hidden]) .metric { animation: content-in 420ms cubic-bezier(.16,1,.3,1) both; }
  .route-view:not([hidden]) .card:nth-child(2), .route-view:not([hidden]) .metric:nth-child(2) { animation-delay:35ms; }
  .route-view:not([hidden]) .card:nth-child(3), .route-view:not([hidden]) .metric:nth-child(3) { animation-delay:70ms; }
  @keyframes route-in { from { opacity:.35; transform:translate3d(0,8px,0); filter:blur(2px); } to { opacity:1; transform:translate3d(0,0,0); filter:blur(0); } }
  @keyframes content-in { from { opacity:0; transform:translateY(5px); } to { opacity:1; transform:translateY(0); } }
  .tab-strip { display:flex; align-items:center; gap:4px; margin:0 0 20px; padding:4px; border:1px solid #22303d; border-radius:13px; background:#101720; width:max-content; max-width:100%; overflow-x:auto; scrollbar-width:thin; }
  .tab-strip button { border:0; border-radius:9px; background:transparent; color:#91a1af; padding:7px 11px; font-size:12px; font-weight:700; white-space:nowrap; cursor:pointer; transition:color .16s, background .16s, box-shadow .16s; }
  .tab-strip button:hover { color:#e7eff5; background:#17212b; }
  .tab-strip button.active { color:#edf5fa; background:#1d2b37; box-shadow:inset 0 0 0 1px #304454; }
  .settings-tabs { display:flex; gap:4px; margin-bottom:14px; padding:4px; border-radius:12px; background:#101820; width:max-content; }
  .settings-tab { border:0; border-radius:8px; background:transparent; color:#91a1af; padding:7px 10px; font-size:12px; cursor:pointer; }
  .settings-tab.active { background:#1b2a36; color:#edf5fa; }
  .settings-panel[hidden] { display:none; }
  .dashboard-grid { display:grid; grid-template-columns:1.3fr 1fr; gap:14px; margin-bottom:14px; }
  .lower-grid { grid-template-columns:1fr 1fr; }
  .chart-card { min-height:248px; }
  .card-heading { display:flex; justify-content:space-between; gap:14px; align-items:flex-start; margin-bottom:18px; }
  .card-heading h2 { margin-bottom:4px; }
  .card-heading p { color:var(--text-muted); font-size:11px; }
  .data-chip { color:#63df8b; background:rgba(73,207,126,.1); border:1px solid rgba(73,207,126,.25); border-radius:999px; padding:3px 7px; font-size:9px; font-weight:800; letter-spacing:.1em; }
  .activity-chart { height:112px; display:flex; align-items:end; gap:6px; padding:0 6px 8px; border-bottom:1px solid #263549; background:linear-gradient(to top, rgba(57,132,255,.08), transparent 70%); }
  .activity-chart i { flex:1; min-height:10px; border-radius:2px 2px 0 0; background:linear-gradient(180deg,#18c8d8,#3153b8); opacity:.9; }
  .activity-chart i:nth-child(1){height:26%}.activity-chart i:nth-child(2){height:48%}.activity-chart i:nth-child(3){height:36%}.activity-chart i:nth-child(4){height:72%}.activity-chart i:nth-child(5){height:42%}.activity-chart i:nth-child(6){height:82%}.activity-chart i:nth-child(7){height:54%}.activity-chart i:nth-child(8){height:65%}.activity-chart i:nth-child(9){height:30%}.activity-chart i:nth-child(10){height:70%}.activity-chart i:nth-child(11){height:52%}.activity-chart i:nth-child(12){height:88%}
  .chart-footer { display:flex; justify-content:space-between; color:var(--text-muted); font-size:11px; padding-top:10px; }.chart-footer strong { color:var(--text); font-size:14px; }
  .activity-card { min-height:248px; }.activity-list { display:grid; gap:2px; }.activity-item { display:grid; grid-template-columns:9px 1fr auto; gap:10px; align-items:center; padding:10px 0; border-bottom:1px solid #1c2a3b; font-size:11px; }.activity-item:last-child { border-bottom:0; }.activity-item > span:first-child { width:7px; height:7px; border-radius:50%; background:#49d27d; }.activity-item small { display:block; color:#71839a; font-size:10px; margin-top:3px; }.activity-status { color:#70d79a; font-size:10px; }
  .card-link { color:var(--accent); font-size:11px; text-decoration:none; }.card-link:hover { color:var(--accent-hover); }
  .list-row { display:flex; align-items:center; gap:10px; min-height:45px; padding:8px 0; border-bottom:1px solid #1c2a3b; font-size:12px; }.list-row:last-child { border-bottom:0; }.list-row > span:nth-child(2) { flex:1; }.list-row small { display:block; color:#71839a; font:10px ui-monospace, SFMono-Regular, Menlo, monospace; margin-top:3px; }.model-dot { width:7px; height:7px; flex:none; border-radius:50%; background:#27c7d8; box-shadow:0 0 0 3px rgba(39,199,216,.1); }
  .table-card { overflow:hidden; padding:0; }.table-card > h2,.table-card > div > h2 { padding:18px 18px 0; }
  .action-card { padding:22px; }.planned-state { min-height:360px; display:grid; place-items:center; align-content:center; gap:11px; }.planned-icon { color:#7388a2; font-size:34px; }.planned-state h2 { font-size:20px; }.planned-state p { max-width:45ch; }
  .security-grid { display:grid; grid-template-columns:repeat(4,1fr); gap:12px; margin-bottom:14px; }.security-card { display:grid; grid-template-columns:auto 1fr; gap:10px; align-items:start; background:#0d1622; border:1px solid var(--border); border-radius:9px; padding:16px; min-height:112px; }.security-card h2 { font-size:13px; margin-bottom:4px; }.security-card p { color:var(--text-muted); font-size:10px; line-height:1.4; }.security-card strong { grid-column:2; color:#70d79a; font-size:11px; }.security-icon { display:grid; place-items:center; width:27px; height:27px; border-radius:7px; color:#7fcaff; background:#102c43; font-size:14px; }.security-detail { padding:20px; }
  .overlay { position:fixed; inset:0; z-index:50; display:grid; place-items:start center; padding-top:12vh; background:rgba(2,6,12,.72); backdrop-filter:blur(4px); }.overlay[hidden] { display:none; }.palette { width:min(600px,calc(100vw - 32px)); overflow:hidden; background:#101a27; border:1px solid #2a4058; border-radius:12px; box-shadow:0 22px 70px rgba(0,0,0,.55); }.palette input { border:0; border-bottom:1px solid #24384d; border-radius:0; background:#0e1723; padding:15px 17px; font-size:14px; }.palette-list { max-height:380px; overflow:auto; padding:7px; }.palette-item { width:100%; display:flex; align-items:center; justify-content:space-between; gap:14px; border:0; border-radius:7px; background:transparent; color:#dce9f7; text-align:left; padding:11px 12px; cursor:pointer; }.palette-item:hover,.palette-item:focus { background:#17304a; outline:none; }.palette-item small { color:#7f91a8; }.notification-center { position:absolute; right:55px; top:38px; width:280px; display:none; padding:14px; background:#101a27; border:1px solid #2a4058; border-radius:10px; box-shadow:0 20px 50px rgba(0,0,0,.5); }.notification-center.open { display:block; }.notification-center h3 { font-size:12px; margin-bottom:10px; }.notification-row { padding:9px 0; border-top:1px solid #1d2c3d; color:#b4c4d6; font-size:11px; }.notification-row small { display:block; color:#6e829a; margin-top:3px; }
  code { color:#b8d2ff; font-family:ui-monospace, SFMono-Regular, Menlo, monospace; font-size:11px; }
  :focus-visible { outline:2px solid var(--accent); outline-offset:3px; }
  ::selection { background:rgba(14,124,75,.28); color:var(--text); }
  body[data-density="compact"] .card { padding:14px; } body[data-density="compact"] .metric { padding:17px 15px; min-height:96px; }
  body[data-theme="ink"] { --bg:#080b11; --surface:#0d141d; --card:#111923; --border:#273646; }
  body[data-theme="midnight"] { --bg:#07111b; --surface:#0b1724; --card:#0e1c2a; --border:#223b51; }
  body[data-theme="light"] { --bg:#F8FAFC; --surface:#FFFFFF; --surface-2:#F1F5F9; --border:#E2E8F0; --border-hover:#CBD5E1; --text:#0F172A; --text-dim:#64748B; --accent:#E8A33D; --ok:#4CAF6D; --ask:#E8A33D; --deny:#E85D4C; --hair:rgba(15,23,42,.045); --surface-hover:#F1F5F9; --card:#FFFFFF; --card-hover:#FFFFFF; --success:#10B981; --warning:#FBBF24; --danger:#F87171; --muted-bg:#F1F5F9; --code-bg:#0F172A; }
  .toast { position:fixed; right:22px; bottom:22px; z-index:80; max-width:320px; padding:11px 14px; border:1px solid var(--border); border-radius:10px; background:var(--surface); color:var(--text); box-shadow:0 18px 42px rgba(0,0,0,.45); animation:toast-in .25s cubic-bezier(.16,1,.3,1); font-size:12px; }
  @keyframes toast-in { from { opacity:0; transform:translateY(8px); } to { opacity:1; transform:translateY(0); } }

  /* ---------- Design direction components ---------- */
  .nav-link {
    display: block;
    padding: 9px 12px;
    border-radius: 8px;
    font-size: 14px;
    color: var(--text-dim);
    margin-bottom: 2px;
    text-decoration: none;
    transition: background 150ms cubic-bezier(.16,1,.3,1), color 150ms;
  }
  .nav-link:hover {
    background: var(--surface-2);
    color: var(--text);
  }
  .nav-link.active {
    background: var(--surface-2);
    color: var(--text);
    font-weight: 500;
  }
  .nav-link:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }

  .policy {
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px 12px;
    font-size: 13px;
    margin-bottom: 8px;
  }
  .chip {
    display: inline-block;
    font-size: 11px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 999px;
    border: 1px solid transparent;
  }
  .chip[style*="var(--ok)"], .chip-ok { color: var(--ok); border-color: rgba(76,175,109,.35); background: rgba(76,175,109,.12); }
  .chip[style*="var(--ask)"], .chip-ask { color: var(--ask); border-color: rgba(232,163,61,.35); background: rgba(232,163,61,.12); }
  .chip[style*="var(--deny)"], .chip-deny { color: var(--deny); border-color: rgba(232,93,76,.35); background: rgba(232,93,76,.12); }

  .dot {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
  }

  .press {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: transparent;
    border: 1px solid var(--border);
    border-radius: 100px;
    color: var(--text);
    font-size: 12px;
    padding: 7px 14px;
    cursor: pointer;
    transition: background 150ms cubic-bezier(.16,1,.3,1), border-color 150ms, transform 100ms;
  }
  .press:hover {
    background: var(--surface-2);
    border-color: var(--border-hover);
  }
  .press:active {
    transform: scale(0.96);
  }
  .press[aria-pressed="true"] {
    background: var(--accent);
    border-color: var(--accent);
    color: #07142c;
  }
  .press:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }

  .grid-bg {
    background-image: linear-gradient(to right, var(--hair) 1px, transparent 1px);
    background-size: 25% 100%;
  }

  .tagline {
    font-family: 'Space Grotesk', sans-serif;
    font-weight: 600;
    font-size: 17px;
    padding: 0 10px 26px;
  }

  .approval-banner {
    position: relative;
    font-size: 12px;
    color: var(--text-dim);
    margin: 0 0 14px;
    padding: 10px 12px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 8px;
  }

  .business-switcher {
    position: relative;
    display: flex;
    align-items: center;
    gap: 9px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 7px 10px;
    cursor: pointer;
    font-size: 12px;
    color: var(--text);
  }
  .business-switcher:hover {
    border-color: var(--border-hover);
  }
  .business-switcher [role="listbox"] {
    position: absolute;
    top: 100%;
    left: 0;
    margin-top: 4px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    box-shadow: 0 8px 20px -8px rgba(0,0,0,.4);
    padding: 0;
    list-style: none;
    min-width: 200px;
    z-index: 20;
  }
  .business-switcher [role="listbox"] [role="option"] {
    padding: 8px 12px;
    cursor: pointer;
    font-size: 13px;
    color: var(--text);
  }
  .business-switcher [role="listbox"] [role="option"]:hover {
    background: var(--surface-2);
  }

  @media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation-duration:.001ms !important; animation-iteration-count:1 !important; scroll-behavior:auto !important; transition-duration:.001ms !important; } .card:hover,.metric:hover { transform:none; } }
  @media (max-width: 900px) { .overview { grid-template-columns:repeat(2,1fr); } .dashboard-grid,.lower-grid { grid-template-columns:1fr; } .security-grid { grid-template-columns:repeat(2,1fr); } .grid > .card, .grid > .card:nth-child(6), .grid > .card:nth-child(7), .grid > .card:nth-child(8) { grid-column:span 6; } }
  @media (max-width: 620px) { .top-nav { position:static; width:auto; height:auto; flex-direction:row; padding:8px 12px; border-right:0; border-bottom:1px solid #172536; } .top-nav::before,.top-nav::after { display:none; } header,.container { margin-left:0; padding-left:16px; padding-right:16px; } .top-nav a::before { display:none !important; } .overview { grid-template-columns:1fr 1fr; } .grid > .card, .grid > .card:nth-child(6), .grid > .card:nth-child(7), .grid > .card:nth-child(8) { grid-column:span 12; } .brand-row { align-items:flex-start; flex-direction:column; } }
  @media (max-width: 620px) {
    .top-nav { position:sticky; top:0; z-index:30; width:100%; height:58px; flex-direction:row; align-items:center; gap:6px; padding:8px 12px; overflow-x:auto; overflow-y:hidden; background:rgba(11,15,22,.96); }
    .workspace-mark, .workspace-footer { display:none; }
    .top-nav .nav-group { display:none; }
    .top-nav .nav-group:nth-of-type(2) { display:flex; flex-direction:row; align-items:center; gap:4px; margin:0; }
    .top-nav .nav-group:nth-of-type(2) .nav-label { display:none; }
    .top-nav .nav-group:nth-of-type(2) a { padding:8px 10px; font-size:11px; }
    header.topbar { margin-left:0; padding:10px 16px 12px; }
    .live-strip { margin-bottom:8px; overflow:hidden; white-space:nowrap; }
    .topbar-row { align-items:center; }
    .workspace-switcher { display:none; }
    .command-bar { width:auto; flex:1; min-width:0; margin:0; }
    .command-bar kbd { display:none; }
    .top-actions { flex:none; }
    .top-actions .top-icon { display:none; }
    .container { margin-left:0; padding:18px 16px 36px; }
    .page-heading { align-items:flex-start; margin-bottom:14px; }
    .page-heading h1 { font-size:27px; }
    .page-heading p { max-width:25ch; }
    .heading-actions .refresh-btn { display:none; }
    .heading-actions .btn { padding:8px 10px; font-size:11px; white-space:nowrap; }
    .tab-strip { width:100%; margin-bottom:14px; }
    .tab-strip button { flex:none; }
    .overview { grid-template-columns:1fr 1fr; gap:10px; }
    .metric { min-height:96px; padding:16px 13px; }
    .metric-value { font-size:26px; }
    .dashboard-grid, .lower-grid { grid-template-columns:1fr; }
    .security-grid { grid-template-columns:1fr; }
  }
  body[data-theme="light"] {
    --bg:#303030; --surface:#fff; --surface-hover:#edf2f7; --card:#fff; --card-hover:#fff;
    --border:#dfe3e8; --border-hover:#c6cdd5; --text:#20252b; --text-muted:#5c6670;
    --accent:#1769d2; --accent-hover:#1258b5; --success:#147849; --warning:#925900;
    --danger:#b4232f; --muted-bg:#f1f3f5; --code-bg:#f2f4f6;
  }
  body[data-theme="light"] { min-height:100vh; padding:18px; background:var(--bg); color:var(--text); }
  body[data-theme="light"] .top-nav {
    top:18px; right:auto; bottom:18px; left:18px; width:220px;
    background:#fff; border:0; border-right:1px solid var(--border); border-radius:0;
  }
  body[data-theme="light"] .workspace-mark { color:#17212b; }
  body[data-theme="light"] .workspace-mark small, body[data-theme="light"] .workspace-footer small,
  body[data-theme="light"] .nav-label { color:#68727d; }
  body[data-theme="light"] .top-nav a { color:#505c68; }
  body[data-theme="light"] .top-nav a:hover, body[data-theme="light"] .top-nav a.active {
    color:#174f92; background:#edf4fd; box-shadow:none;
  }
  body[data-theme="light"] .top-nav a::before { color:#687c91; }
  body[data-theme="light"] .workspace-footer { border-color:var(--border); color:#26313b; background:#fff; }
  body[data-theme="light"] .workspace-avatar, body[data-theme="light"] .top-avatar {
    color:#1759a4; background:#e9f2ff; border-color:#cddff4;
  }
  body[data-theme="light"] header.topbar { background:#fff; border-color:var(--border); color:var(--text); }
  body[data-theme="light"] .live-strip { color:#147849; }
  body[data-theme="light"] .strip-divider { background:#d5e5dc; }
  body[data-theme="light"] .workspace-switcher, body[data-theme="light"] .command-bar {
    color:#36414b; background:#fff; border-color:var(--border); border-radius:6px;
  }
  body[data-theme="light"] .workspace-switcher:hover,
  body[data-theme="light"] .command-bar:hover { background:#f6f8fa; border-color:var(--border-hover); }
  body[data-theme="light"] .command-bar kbd { color:#56616d; background:#f3f5f7; border-color:var(--border); }
  body[data-theme="light"] .top-icon { color:#56616d; }
  body[data-theme="light"] .container { margin-left:220px; padding:24px 24px 48px; background:#fff; }
  body[data-theme="light"] .page-heading h1 { color:#1e242a; }
  body[data-theme="light"] .page-heading p { color:#626d77; }
  body[data-theme="light"] .overview { grid-template-columns:repeat(4,minmax(0,1fr)); gap:10px; }
  body[data-theme="light"] .metric, body[data-theme="light"] .card {
    color:var(--text); background:#fff; border:1px solid var(--border); border-radius:7px;
    box-shadow:none; transition:border-color .16s ease-out;
  }
  body[data-theme="light"] .metric { min-height:104px; padding:16px; }
  body[data-theme="light"] .metric::after { display:none; }
  body[data-theme="light"] .metric:hover, body[data-theme="light"] .card:hover {
    transform:none; border-color:var(--border-hover); box-shadow:none;
  }
  body[data-theme="light"] .metric-label { color:#5f6973; font-size:10px; letter-spacing:.06em; }
  body[data-theme="light"] .metric-value { color:#1d252c; font-size:28px; }
  body[data-theme="light"] .metric-note, body[data-theme="light"] .muted,
  body[data-theme="light"] .card p, body[data-theme="light"] .card-heading p { color:#626d77; }
  body[data-theme="light"] .card h2, body[data-theme="light"] .card h3 { color:#20272e; }
  body[data-theme="light"] .btn {
    color:#fff; background:#1769d2; border:1px solid #1769d2; border-radius:5px;
  }
  body[data-theme="light"] .btn:hover { color:#fff; background:#1258b5; }
  body[data-theme="light"] .btn-secondary, body[data-theme="light"] .btn-outline,
  body[data-theme="light"] .refresh-btn {
    color:#34404b; background:#fff; border:1px solid var(--border); border-radius:5px;
  }
  body[data-theme="light"] .btn-secondary:hover, body[data-theme="light"] .btn-outline:hover,
  body[data-theme="light"] .refresh-btn:hover { color:#174f92; background:#f4f7fa; border-color:var(--border-hover); }
  body[data-theme="light"] .btn:disabled, body[data-theme="light"] .btn-secondary:disabled {
    color:#68727d; background:#e7eaee; border-color:#d6dbe0;
  }
  body[data-theme="light"] label { color:#333e48; }
  body[data-theme="light"] select, body[data-theme="light"] input {
    color:#1e272f; background-color:#fff; border-color:#cfd5dc; border-radius:5px;
  }
  body[data-theme="light"] select option { color:#1e272f; background:#fff; }
  body[data-theme="light"] select:hover, body[data-theme="light"] input:hover { background-color:#f8fafc; }
  body[data-theme="light"] select:focus, body[data-theme="light"] input:focus {
    border-color:#1769d2; box-shadow:0 0 0 3px rgb(23 105 210 / 16%); background:#fff;
  }
  body[data-theme="light"] table { color:#252d34; }
  body[data-theme="light"] th, body[data-theme="light"] td { color:#303a43; border-color:#e5e8eb; }
  body[data-theme="light"] th { color:#626d77; }
  body[data-theme="light"] tr:hover { background:#f5f8fa; }
  body[data-theme="light"] .list-row, body[data-theme="light"] .activity-item {
    border-color:#e6e9ec; color:#303a43;
  }
  body[data-theme="light"] .list-row small, body[data-theme="light"] .activity-item small { color:#68727d; }
  body[data-theme="light"] .activity-item > span:first-child { background:#16834f; }
  body[data-theme="light"] .activity-status, body[data-theme="light"] .card-link { color:#165ba8; }
  body[data-theme="light"] .badge-ok, body[data-theme="light"] .badge-verified {
    color:#12613b; background:#e9f6ef; border-color:#c9e8d5;
  }
  body[data-theme="light"] .badge-pending { color:#805000; background:#fff5df; border-color:#f1d89d; }
  body[data-theme="light"] .badge-unsupported { color:#9d202b; background:#fff0f0; border-color:#f0c5c8; }
  body[data-theme="light"] .loopback-badge, body[data-theme="light"] .data-chip {
    color:#1769d2; background:#eef5ff; border-color:#d2e3fa;
  }
  body[data-theme="light"] .tab-strip, body[data-theme="light"] .settings-tabs {
    background:#f4f6f8; border-color:#e0e4e8; border-radius:6px;
  }
  body[data-theme="light"] .tab-strip button, body[data-theme="light"] .settings-tab { color:#505c67; }
  body[data-theme="light"] .tab-strip button:hover { color:#174f92; background:#e9eef4; }
  body[data-theme="light"] .tab-strip button.active, body[data-theme="light"] .settings-tab.active {
    color:#174f92; background:#fff; box-shadow:0 1px 2px rgb(20 30 40 / 8%);
  }
  body[data-theme="light"] .security-card { color:#303a43; background:#f7f9fa; }
  body[data-theme="light"] .security-card h2 { color:#20272e; }
  body[data-theme="light"] .security-card p { color:#626d77; }
  body[data-theme="light"] .security-card strong { color:#12613b; }
  body[data-theme="light"] .security-icon { color:#1759a4; background:#e9f2ff; }
  body[data-theme="light"] .result-panel, body[data-theme="light"] pre {
    color:#303a43; background:#f3f5f7; border-color:#e0e4e8;
  }
  body[data-theme="light"] code { color:#174f92; }
  body[data-theme="light"] .user-menu, body[data-theme="light"] .notification-center,
  body[data-theme="light"] .palette {
    color:#20272e; background:#fff; border-color:#dfe3e8; box-shadow:0 12px 30px rgb(25 35 45 / 16%);
  }
  body[data-theme="light"] .user-menu button, body[data-theme="light"] .palette-item { color:#303a43; }
  body[data-theme="light"] .user-menu button:hover, body[data-theme="light"] .palette-item:hover {
    color:#174f92; background:#f1f5f9;
  }
  body[data-theme="light"] .user-menu .menu-divider { background:#e4e8eb; }
  body[data-theme="light"] .notification-row { color:#303a43; border-color:#e4e8eb; }
  body[data-theme="light"] .palette input { color:#20272e; background:#fff; border-color:#e4e8eb; }
  body[data-theme="light"] .palette-item small, body[data-theme="light"] .user-menu small { color:#68727d; }
  body[data-theme="light"] .toast { color:#20272e; background:#fff; border-color:#dfe3e8; box-shadow:0 8px 24px rgb(25 35 45 / 16%); }
  body[data-theme="light"] ::selection { color:#14375f; background:#cfe2fa; }
  body[data-theme="light"] :focus-visible { outline-color:#1769d2; }
  body[data-theme="light"] { caret-color:#1769d2; scrollbar-color:#b8c2cd #f1f3f5; }
  body[data-theme="light"] .top-nav .nav-group a::before { content:none; }
  body[data-theme="light"] .chevron {
    display:inline-block; width:6px; height:6px; margin:-3px 4px 0;
    border-right:1.5px solid currentColor; border-bottom:1.5px solid currentColor; transform:rotate(45deg);
  }
  body[data-theme="light"] .workspace-footer > span:nth-child(2) { flex:1; }
  body[data-theme="light"] .top-icon {
    display:grid; place-items:center; width:32px; height:32px; padding:0;
    border:1px solid var(--border); border-radius:5px; background:#fff; cursor:pointer;
  }
  body[data-theme="light"] .table-card > .card-heading { padding:18px 18px 0; }
  body[data-theme="light"] .table-card #overview-agents { padding:0 10px 12px; }
  body[data-theme="light"] .card-link { text-underline-offset:3px; }
  body[data-theme="light"] .search-icon { display:inline-flex; width:14px; height:14px; flex:none; }
  body[data-theme="light"] .search-icon svg { width:14px; height:14px; }
  @media (max-width:900px) { body[data-theme="light"] .overview { grid-template-columns:repeat(2,minmax(0,1fr)); } }
  @media (max-width:620px) {
    body[data-theme="light"] { padding:0; }
    body[data-theme="light"] .top-nav { top:0; right:auto; bottom:auto; left:auto; width:100%; border:0; border-bottom:1px solid var(--border); }
    body[data-theme="light"] header.topbar { margin-left:0; }
    body[data-theme="light"] .container { margin-left:0; padding:18px 16px 36px; }
    body[data-theme="light"] .overview { grid-template-columns:repeat(2,minmax(0,1fr)); }
    body[data-theme="light"] .live-strip .strip-divider,
    body[data-theme="light"] .live-strip > span:last-child { display:none; }
  }
  .usage-list, .distribution-list { display:grid; gap:12px; }
  .usage-row { display:grid; grid-template-columns:minmax(90px,1fr) minmax(70px,2fr) auto; align-items:center; gap:12px; font-size:11px; }
  .usage-model { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .usage-track, .distribution-track { height:8px; overflow:hidden; border-radius:5px; background:#e8edf2; }
  .usage-fill, .distribution-fill { display:block; height:100%; width:var(--bar-width); border-radius:inherit; background:#2478d4; }
  .usage-value { min-width:56px; color:#56616b; text-align:right; font-variant-numeric:tabular-nums; }
  .distribution-row { display:grid; grid-template-columns:minmax(80px,1fr) minmax(50px,2fr) auto; align-items:center; gap:10px; font-size:11px; }
  .distribution-fill { background:#21a16a; }
  .overview-table { margin-top:0; font-size:11px; }
  .overview-table th, .overview-table td { padding:9px 10px; }
  .overview-table th { font-size:9px; }
  @media (max-width:620px) {
    .usage-row, .distribution-row { grid-template-columns:minmax(70px,1fr) minmax(50px,1.3fr) auto; gap:8px; }
    .overview-table { min-width:440px; }
  }
  /* Operate surface: a quiet workbench inside a dark application frame. */
  body[data-theme="light"] {
    --bg:#303030; --surface:#ffffff; --surface-hover:#f4f7fa; --card:#ffffff;
    --border:#dfe4e9; --border-hover:#c4ced8; --text:#20272e; --text-muted:#64717d;
    --accent:#1769d2; --accent-hover:#1258b5; --success:#147849; --warning:#925900;
    --danger:#b4232f; --muted-bg:#f1f4f7; --code-bg:#f3f5f7;
  }
  body[data-theme="light"] { padding:20px; background:var(--bg); }
  body[data-theme="light"] .top-nav {
    top:20px; left:20px; bottom:20px; width:224px; padding:18px 12px 72px;
    border:1px solid #dce1e6; border-right:0; border-radius:10px 0 0 10px;
    box-shadow:0 16px 40px rgb(0 0 0 / 12%);
  }
  body[data-theme="light"] .workspace-mark { padding-bottom:28px; }
  body[data-theme="light"] .nav-group { margin-bottom:18px; }
  body[data-theme="light"] .nav-label { font-size:9px; letter-spacing:.16em; }
  body[data-theme="light"] .top-nav a { min-height:32px; padding:7px 10px; border-radius:5px; font-size:12px; }
  body[data-theme="light"] .top-nav a:hover,
  body[data-theme="light"] .top-nav a:focus-visible,
  body[data-theme="light"] .top-nav a.active { color:#174f92; background:#edf4fd; box-shadow:none; }
  body[data-theme="light"] header.topbar {
    margin-left:224px; padding:16px 26px 14px; background:#fff; border:1px solid #dfe4e9;
    border-left:0; border-radius:0 10px 0 0; box-shadow:0 8px 28px rgb(0 0 0 / 6%);
  }
  body[data-theme="light"] .container {
    margin-left:224px; padding:26px 26px 52px; background:#fff; border:1px solid #dfe4e9;
    border-top:0; border-left:0; border-radius:0 0 10px 0; min-height:calc(100vh - 104px);
  }
  body[data-theme="light"] .live-strip { color:#147849; }
  body[data-theme="light"] .live-dot { background:#1a9b5b; box-shadow:0 0 0 4px rgb(26 155 91 / 12%); }
  body[data-theme="light"] .workspace-switcher,
  body[data-theme="light"] .command-bar { border-radius:6px; }
  body[data-theme="light"] .page-heading { margin-bottom:22px; }
  body[data-theme="light"] .page-heading h1 { font-size:30px; letter-spacing:-.045em; }
  body[data-theme="light"] .page-heading p { font-size:12px; }
  body[data-theme="light"] .overview { gap:12px; }
  body[data-theme="light"] .metric { min-height:108px; padding:17px 16px; border-radius:7px; }
  body[data-theme="light"] .metric-label { color:#64717d; font-size:10px; }
  body[data-theme="light"] .metric-value { font-size:29px; }
  body[data-theme="light"] .card { border-radius:7px; }
  body[data-theme="light"] .card-heading { margin-bottom:15px; }
  body[data-theme="light"] .card h2 { font-size:15px; }
  body[data-theme="light"] .card-link { color:#1769d2; font-weight:650; }
  body[data-theme="light"] .section-heading { margin:8px 0 18px; }
  body[data-theme="light"] .section-heading h2 { font-size:24px; }
  body[data-theme="light"] .btn { min-height:34px; padding:7px 13px; border-radius:5px; }
  body[data-theme="light"] .refresh-btn { min-height:34px; }
  body[data-theme="light"] table { font-variant-numeric:tabular-nums; }
  body[data-theme="light"] th { font-size:10px; letter-spacing:.06em; }
  body[data-theme="light"] td { font-size:12px; }
  body[data-theme="light"] .security-card { border-radius:7px; }
  body[data-theme="light"] .workspace-footer { border-color:#e2e6ea; }
  body[data-theme="light"] .toast { border-radius:7px; }
  @media (max-width:900px) {
    body[data-theme="light"] { padding:12px; }
    body[data-theme="light"] .top-nav { top:12px; left:12px; bottom:12px; width:204px; }
    body[data-theme="light"] header.topbar,
    body[data-theme="light"] .container { margin-left:204px; }
  }
  @media (max-width:620px) {
    body[data-theme="light"] { padding:0; }
    body[data-theme="light"] .top-nav { top:0; left:0; bottom:auto; width:100%; border:0; border-bottom:1px solid var(--border); border-radius:0; box-shadow:none; }
    body[data-theme="light"] header.topbar,
    body[data-theme="light"] .container { margin-left:0; border-radius:0; border-left:0; }
    body[data-theme="light"] header.topbar { padding:10px 16px 12px; }
    body[data-theme="light"] .container { padding:18px 16px 36px; min-height:0; }
  }
  /* Horizon-inspired dashboard direction: soft canvas, compact rail, purple action system. */
  body[data-theme="light"] {
    --bg:#e9ebef; --surface:#ffffff; --surface-hover:#f5f6fb; --card:#ffffff;
    --border:#e8eaf1; --border-hover:#d6d8e4; --text:#1d2551; --text-muted:#7d829d;
    --accent:#5630ff; --accent-hover:#4320e8; --success:#20b981; --warning:#d89219;
    --danger:#dd5b65; --muted-bg:#f3f4fa; --code-bg:#f5f6fb;
  }
  body[data-theme="light"] { padding:28px 22px; background:var(--bg); }
  body[data-theme="light"] .top-nav {
    top:28px; left:22px; bottom:28px; width:178px; padding:18px 10px 70px;
    background:#f8f9fc; border:0; border-radius:9px 0 0 9px; box-shadow:none;
  }
  body[data-theme="light"] .workspace-mark { padding:2px 10px 28px; color:#17235c; }
  body[data-theme="light"] .brand-dot { width:8px; height:8px; background:#5630ff; box-shadow:none; }
  body[data-theme="light"] .workspace-mark small { color:#8b90a8; font-size:8px; }
  body[data-theme="light"] .nav-group { gap:3px; margin-bottom:17px; }
  body[data-theme="light"] .nav-label { padding:0 10px 6px; color:#a0a4b6; font-size:8px; }
  body[data-theme="light"] .top-nav a { min-height:30px; padding:7px 10px; border-radius:5px; color:#68708d; font-size:10px; font-weight:600; }
  body[data-theme="light"] .top-nav a:hover,
  body[data-theme="light"] .top-nav a:focus-visible,
  body[data-theme="light"] .top-nav a.active { color:#5630ff; background:#eceaff; box-shadow:none; }
  body[data-theme="light"] header.topbar {
    margin-left:178px; padding:16px 22px 12px; background:#fff; border:0; border-radius:0 9px 0 0;
    box-shadow:none;
  }
  body[data-theme="light"] .container {
    margin-left:178px; padding:16px 22px 30px; background:#fff; border:0;
    border-radius:0 0 9px 0; min-height:calc(100vh - 92px);
  }
  body[data-theme="light"] .live-strip { color:#7b819d; font-size:10px; }
  body[data-theme="light"] .live-strip strong { color:#242c62; }
  body[data-theme="light"] .live-dot { width:6px; height:6px; background:#20b981; box-shadow:0 0 0 3px rgb(32 185 129 / 12%); }
  body[data-theme="light"] .strip-divider { background:#e3e5ef; }
  body[data-theme="light"] .workspace-switcher,
  body[data-theme="light"] .command-bar { border:0; border-radius:16px; background:#f6f7fb; color:#78809e; }
  body[data-theme="light"] .workspace-switcher { background:transparent; }
  body[data-theme="light"] .command-bar kbd { display:none; }
  body[data-theme="light"] .top-icon,
  body[data-theme="light"] .top-avatar { border-color:#ececf5; background:#f5f6fb; color:#5f6786; }
  body[data-theme="light"] .page-heading { margin-bottom:16px; }
  body[data-theme="light"] .page-heading h1 { color:#20285f; font-size:25px; letter-spacing:-.05em; }
  body[data-theme="light"] .page-heading p { color:#8a8fa7; font-size:10px; }
  body[data-theme="light"] .heading-actions { gap:6px; }
  body[data-theme="light"] .overview { gap:8px; margin-bottom:10px; }
  body[data-theme="light"] .metric { min-height:62px; padding:12px 13px; border:0; border-radius:9px; background:#f7f8fc; }
  body[data-theme="light"] .metric:hover { border:0; box-shadow:none; transform:none; }
  body[data-theme="light"] .metric-label { color:#9a9fb4; font-size:8px; letter-spacing:.03em; }
  body[data-theme="light"] .metric-value { margin-top:4px; color:#2a3168; font-size:17px; letter-spacing:-.04em; }
  body[data-theme="light"] .metric-note { color:#a2a6b9; font-size:8px; }
  body[data-theme="light"] .dashboard-grid { gap:10px; margin-bottom:10px; }
  body[data-theme="light"] .card { border:0; border-radius:9px; background:#f7f8fc; box-shadow:none; padding:14px; }
  body[data-theme="light"] .card:hover { border:0; box-shadow:none; transform:none; }
  body[data-theme="light"] .card-heading { margin-bottom:10px; }
  body[data-theme="light"] .card h2 { color:#2b326a; font-size:12px; }
  body[data-theme="light"] .card-heading p,
  body[data-theme="light"] .card p,
  body[data-theme="light"] .muted { color:#8b90aa; font-size:9px; }
  body[data-theme="light"] .card-link { color:#5630ff; font-size:9px; }
  body[data-theme="light"] .usage-list,
  body[data-theme="light"] .distribution-list { gap:8px; }
  body[data-theme="light"] .usage-row,
  body[data-theme="light"] .distribution-row { gap:8px; font-size:9px; }
  body[data-theme="light"] .usage-track,
  body[data-theme="light"] .distribution-track { height:5px; background:#e8e9f3; }
  body[data-theme="light"] .usage-fill { background:#5630ff; }
  body[data-theme="light"] .distribution-fill { background:#4cc8f4; }
  body[data-theme="light"] .usage-value { color:#777d9b; font-size:9px; }
  body[data-theme="light"] .overview-table { font-size:9px; }
  body[data-theme="light"] .overview-table th,
  body[data-theme="light"] .overview-table td { padding:7px 8px; }
  body[data-theme="light"] .overview-table th { color:#9b9fb4; font-size:8px; }
  body[data-theme="light"] .overview-table td { color:#626987; font-size:9px; }
  body[data-theme="light"] .btn { min-height:29px; padding:6px 11px; border:0; border-radius:6px; background:#5630ff; color:#fff; font-size:10px; }
  body[data-theme="light"] .btn:hover { background:#4320e8; }
  body[data-theme="light"] .btn-secondary,
  body[data-theme="light"] .btn-outline,
  body[data-theme="light"] .refresh-btn { min-height:29px; padding:6px 10px; border:1px solid #e4e5ee; border-radius:6px; background:#fff; color:#6f7692; font-size:10px; }
  body[data-theme="light"] .btn-secondary:hover,
  body[data-theme="light"] .btn-outline:hover,
  body[data-theme="light"] .refresh-btn:hover { border-color:#c9c6f3; background:#f5f2ff; color:#5630ff; }
  body[data-theme="light"] .activity-item,
  body[data-theme="light"] .list-row { border-color:#e9eaf2; color:#636a87; font-size:9px; }
  body[data-theme="light"] .activity-item small,
  body[data-theme="light"] .list-row small { color:#9a9eb3; font-size:8px; }
  body[data-theme="light"] .activity-status { color:#20a978; font-size:8px; }
  body[data-theme="light"] .badge { font-size:8px; padding:2px 6px; }
  body[data-theme="light"] .badge-ok,
  body[data-theme="light"] .badge-verified { color:#16865f; background:#e7f8f1; border-color:#c9efe0; }
  body[data-theme="light"] .badge-pending { color:#9a6718; background:#fff5df; border-color:#f1dfb8; }
  body[data-theme="light"] .security-card { border:0; border-radius:9px; background:#f7f8fc; }
  body[data-theme="light"] .security-icon { color:#5630ff; background:#eceaff; }
  body[data-theme="light"] .top-nav .nav-group a::before { content:none; }
  @media (max-width:900px) {
    body[data-theme="light"] { padding:14px; }
    body[data-theme="light"] .top-nav { top:14px; left:14px; bottom:14px; width:170px; }
    body[data-theme="light"] header.topbar,
    body[data-theme="light"] .container { margin-left:170px; }
  }
  @media (max-width:620px) {
    body[data-theme="light"] { padding:0; }
    body[data-theme="light"] .top-nav { top:0; left:0; bottom:auto; width:100%; border:0; border-bottom:1px solid #e1e3eb; border-radius:0; }
    body[data-theme="light"] header.topbar,
    body[data-theme="light"] .container { margin-left:0; border-radius:0; }
    body[data-theme="light"] .container { padding:16px 12px 30px; }
    body[data-theme="light"] .metric { min-height:68px; }
  }

  /* ---------- Infrastructure map (connection diagram) ---------- */
  .infra-map { position:relative; width:100%; height:520px; border:1px solid var(--border); border-radius:12px; background:var(--card); overflow:hidden; }
  .infra-map svg { width:100%; height:100%; display:block; }
  .infra-map .node { cursor:pointer; transition:transform 180ms cubic-bezier(.16,1,.3,1), fill 180ms; }
  .infra-map .node:hover { transform:scale(1.08); }
  .infra-map .node rect, .infra-map .node circle { transition:fill 180ms, stroke 180ms; }
  .infra-map .node text { pointer-events:none; font:600 11px ui-monospace, SFMono-Regular, Menlo, monospace; fill:var(--text); }
  .infra-map .node-label { font-size:10px; fill:var(--text-muted); pointer-events:none; }
  .infra-map .node-count { font-size:12px; font-weight:700; fill:var(--accent); pointer-events:none; }
  .infra-map .link { stroke:var(--border); stroke-width:2; fill:none; transition:stroke 200ms, stroke-width 200ms; marker-end:url(#infra-arrow); }
  .infra-map .link:hover { stroke:var(--accent); stroke-width:3; }
  .infra-map .infra-legend { margin-top:12px; display:flex; flex-wrap:wrap; gap:14px; font-size:11px; color:var(--text-muted); }
  .infra-map .legend-item { display:flex; align-items:center; gap:6px; }
  .infra-map .legend-dot { width:10px; height:10px; border-radius:50%; }
  .infra-map .legend-link { width:16px; height:0; border-top:2px solid var(--border); }
  .infra-map.empty { display:flex; align-items:center; justify-content:center; height:520px; color:var(--text-muted); font-size:13px; }
  .infra-map .node-business { fill:#e2e8f0; stroke:#475569; stroke-width:2; }
  .infra-map .node-workspace { fill:#f1f5f9; stroke:#64748b; stroke-width:2; }
  .infra-map .node-project { fill:#eff6ff; stroke:#3b82f6; stroke-width:2; }
  .infra-map .node-agent { fill:#f0fdf4; stroke:#22c55e; stroke-width:2; }
  .infra-map .node-workflow { fill:#fef9c3; stroke:#eab308; stroke-width:2; }
  .infra-map .node-execution { fill:#fce7f3; stroke:#ec4899; stroke-width:2; }
  .infra-map .node-integration { fill:#fff1f2; stroke:#f43f5e; stroke-width:2; }
  .infra-map .node-connection { fill:#f3f4f6; stroke:#9ca3af; stroke-width:2; }
  .infra-map .node-approval { fill:#fef3c7; stroke:#d97706; stroke-width:2; }
  .infra-map .node-audit { fill:#e0e7ff; stroke:#6366f1; stroke-width:2; }
</style>
</head>
<body data-theme="light">
<aside class="top-nav" aria-label="Dashboard sections">
  <div class="workspace-mark"><span class="brand-dot"></span><span class="tagline">ModelBridge</span><small>LOCAL WORKSPACE</small></div>
  <div class="business-switcher" role="button" tabindex="0" onclick="toggleBizMenu(event)" onkeydown="if(event.key==='Enter'||event.key===' ')toggleBizMenu(event)">
    <span class="workspace-avatar">MB</span>
    <span id="active-biz-text">Local workspace</span>
    <span class="chevron" aria-hidden="true"></span>
    <ul role="listbox" id="biz-menu" hidden>
      <li role="option" onclick="selectBiz('local', this)">Local workspace</li>
      <li role="option" onclick="selectBiz('acme', this)">Acme Corp</li>
      <li role="option" onclick="selectBiz('globex', this)">Globex Inc.</li>
    </ul>
  </div>
  <div class="nav-group"><span class="nav-label">WORKSPACE</span><a href="#overview" class="nav-link">Overview</a><a href="#connections" class="nav-link">Connections</a><a href="#workspaces" class="nav-link">Workspaces</a></div>
  <div class="nav-group"><span class="nav-label">AI INFRASTRUCTURE</span><a href="#models" class="nav-link">Models</a><a href="#providers" class="nav-link">Providers</a><a href="#platforms" class="nav-link">Platforms</a><a href="#integrations" class="nav-link">Integrations</a></div>
  <div class="nav-group"><span class="nav-label">AGENT ECOSYSTEM</span><a href="#agents" class="nav-link">Agents</a><a href="#capabilities" class="nav-link">Capabilities</a><a href="#workflows" class="nav-link">Workflows</a></div>
  <div class="nav-group"><span class="nav-label">CONTEXT ENGINE</span><a href="#context-packages" class="nav-link">Context Packages</a><a href="#transfers" class="nav-link">Transfers</a><a href="#archives" class="nav-link">Archives</a><a href="#transformations" class="nav-link">Transformation History</a></div>
  <div class="nav-group"><span class="nav-label">OBSERVABILITY</span><a href="#activity" class="nav-link">Activity</a><a href="#analytics" class="nav-link">Analytics</a><a href="#system-health" class="nav-link">System Health</a></div>
  <div class="nav-group"><span class="nav-label">SECURITY</span><a href="#security" class="nav-link">Security</a><a href="#credentials" class="nav-link">Credentials</a><a href="#permissions" class="nav-link">Permissions</a><a href="#audit-logs" class="nav-link">Audit Logs</a></div>
  <div class="nav-group"><span class="nav-label">CONFIGURATION</span><a href="#settings" class="nav-link">Settings</a><a href="#api" class="nav-link">Local API</a></div>
  <div class="nav-group"><span class="nav-label">BUSINESS</span><a href="#business" class="nav-link">Business</a><a href="#team" class="nav-link">Team</a><a href="#members" class="nav-link">Members</a><a href="#billing" class="nav-link">Billing</a></div>
  <div class="nav-group"><span class="nav-label">INFRASTRUCTURE</span><a href="#infrastructure-map" class="nav-link">Connection Map</a></div>
  <div class="workspace-footer" role="button" tabindex="0" onclick="toggleUserMenu(event)" onkeydown="if(event.key==='Enter'||event.key===' ')toggleUserMenu(event)"><span class="workspace-avatar">MB</span><span><strong>Local user</strong><small>Loopback workspace</small></span><span class="chevron" aria-hidden="true"></span></div>
</aside>
<header class="topbar">
  <div class="live-strip"><span class="live-dot"></span><strong>Local runtime</strong><span id="loopback-indicator">Checking posture...</span><span class="strip-divider"></span><span>Provider-independent routing</span></div>
  <div class="topbar-row"><button class="workspace-switcher" type="button" onclick="toggleUserMenu(event)"><span class="workspace-avatar">MB</span><span>Local workspace</span><span class="chevron" aria-hidden="true"></span></button><button class="command-bar" type="button" aria-label="Open command palette" onclick="openCommandPalette()"><span class="search-icon" aria-hidden="true"><svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="8.5" cy="8.5" r="5.5"/><path d="m12.5 12.5 4 4"/></svg></span><span>Search or run command...</span><kbd>Ctrl K</kbd></button><div class="top-actions"><span id="posture-indicator" class="status-indicator status-unknown"></span><button class="top-icon" type="button" aria-label="Open notifications" onclick="toggleNotifications(event)"><svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M18 9a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9"/><path d="M10 21h4"/></svg></button><button class="top-avatar" type="button" aria-label="Open user menu" aria-expanded="false" onclick="toggleUserMenu(event)">MB</button><div id="notification-center" class="notification-center" role="status"><h3>Notifications</h3><div id="notification-list"><div class="notification-row">Loading diagnostics...<small>Local runtime</small></div></div></div><div id="user-menu" class="user-menu" role="menu"><strong>Local user</strong><small>ModelBridge workspace</small><div class="menu-divider"></div><button type="button" role="menuitem" onclick="showRoute('settings')">User settings</button><button type="button" role="menuitem" onclick="showRoute('security')">Security & posture</button><div class="menu-divider"></div><button type="button" role="menuitem" onclick="toggleUserMenu(event)">Close menu</button></div></div></div>
</header>

<div id="command-palette" class="overlay" hidden onclick="if(event.target===this)closeCommandPalette()"><div class="palette" role="dialog" aria-modal="true" aria-label="Command palette"><input id="command-input" type="search" placeholder="Search pages and actions..." oninput="renderCommandPalette(this.value)" /><div id="command-list" class="palette-list"></div></div></div>

<main class="container">
  <section class="page-heading"><div><h1 id="page-title">Overview</h1><p id="page-subtitle">System health and connected AI infrastructure.</p></div><div class="heading-actions"><button class="refresh-btn" onclick="refreshAll()">Refresh</button><button class="btn" onclick="showRoute('connections')">Connect provider</button></div></section>
  <section id="route-overview" class="route-view" aria-labelledby="page-title">
    <div class="overview" aria-label="System summary">
      <div class="metric"><div class="metric-label">System posture</div><div class="metric-value" id="metric-posture">Checking</div><div class="metric-note">Local runtime status</div></div>
      <div class="metric"><div class="metric-label">Providers</div><div class="metric-value" id="metric-providers">—</div><div class="metric-note">Registered connections</div></div>
      <div class="metric"><div class="metric-label">Models</div><div class="metric-value" id="metric-models">—</div><div class="metric-note">Recorded in registry</div></div>
      <div class="metric"><div class="metric-label">API requests</div><div class="metric-value" id="metric-requests">—</div><div class="metric-note">Since API process start</div></div>
    </div>
    <div class="dashboard-grid">
      <div class="card chart-card"><div class="card-heading"><div><h2>Usage by model</h2><p>Process-local token totals; reset on API restart.</p></div><a class="card-link" href="#analytics">Full analytics</a></div><div id="overview-usage"><p class="muted">Loading usage...</p></div></div>
      <div class="card"><div class="card-heading"><div><h2>Model distribution</h2><p>Recorded models by provider.</p></div><a class="card-link" href="#models">All models</a></div><div id="overview-distribution"><p class="muted">Loading model registry...</p></div></div>
    </div>
    <div class="dashboard-grid lower-grid">
      <div class="card table-card"><div class="card-heading"><div><h2>Agents</h2><p>Registered agents and current state.</p></div><a class="card-link" href="#agents">All agents</a></div><div id="overview-agents"><p class="muted">Loading agents...</p></div></div>
      <div class="card"><div class="card-heading"><div><h2>Recent activity</h2><p>Content-free audit summary.</p></div><a class="card-link" href="#activity">View activity</a></div><div id="audit-content"><p class="muted">Loading audit events...</p></div></div>
    </div>
  </section>

  <section id="route-models" class="route-view" hidden><div class="section-heading"><div><h2>Models</h2><p>Manage and inspect models available to the routing engine.</p></div><button class="btn" onclick="loadModels()">Refresh registry</button></div><div class="overview"><div class="metric"><div class="metric-label">Total models</div><div class="metric-value" id="models-total">—</div><div class="metric-note">Known to ModelBridge</div></div><div class="metric"><div class="metric-label">Route status</div><div class="metric-value">Ready</div><div class="metric-note">Capability discovery</div></div><div class="metric"><div class="metric-label">API</div><div class="metric-value" id="metric-api">Local</div><div class="metric-note">OpenAI-compatible surface</div></div></div><div class="card table-card"><div class="card-heading"><div><h2>All models</h2><p>Canonical registry data from <code>/api/models</code>.</p></div></div><div id="models-content"><p class="muted">Loading models...</p></div></div></section>

  <section id="route-providers" class="route-view" hidden><div class="section-heading"><div><h2>Providers</h2><p>Connection state and credential requirements.</p></div><button class="btn" onclick="loadProviders()">Refresh providers</button></div><div class="card table-card"><div id="providers-content"><p class="muted">Loading providers...</p></div></div></section>
  <section id="route-platforms" class="route-view" hidden><div class="section-heading"><div><h2>Platforms</h2><p>Supported AI development environments and detection state.</p></div><button class="btn" onclick="loadPlatforms()">Refresh platforms</button></div><div class="card table-card"><div id="platforms-content"><p class="muted">Loading platforms...</p></div></div></section>

  <section id="route-connections" class="route-view" hidden><div class="section-heading"><div><h2>Connections</h2><p>Preview a safe configuration change before anything is written.</p></div></div><div class="card action-card"><h2>Switch preview / approve</h2><p class="muted">Preview uses the existing transaction engine. Nothing is written until approval.</p><div class="field-row"><label class="switch-field">Provider<select id="switch-provider"><option value="">Select provider</option></select></label><label class="switch-field">Model<select id="switch-model"><option value="">Select model</option></select></label><label class="switch-field">Platform<select id="switch-platform"><option value="">Select platform</option></select></label></div><div class="action-row"><button class="btn" onclick="previewSwitch()">Preview change</button><button class="btn btn-secondary" id="switch-approve" onclick="approveSwitch()" disabled>Approve change</button><button class="btn btn-secondary" onclick="loadSwitchCard()">Reload</button></div><div id="switch-result"></div></div><div class="card"><h2>Runtime</h2><div id="resources-content"><p class="muted">Loading runtime information...</p></div></div></section>

  <section id="route-activity" class="route-view" hidden><div class="section-heading"><div><h2>Activity</h2><p>Operational metadata without prompts or completions.</p></div></div><div class="dashboard-grid"><div class="card"><h2>Audit events</h2><div id="activity-audit"><p class="muted">Loading audit events...</p></div></div><div class="card"><h2>Local API</h2><div id="api-content"><p class="muted">Loading API information...</p></div></div></div></section>
  <section id="route-system-health" class="route-view" hidden><div class="dashboard-grid"><div class="card"><h2>System health</h2><p class="muted">Live status from the local API process.</p><div id="health-status"><p class="muted">Loading status...</p></div></div><div class="card"><h2>Runtime diagnostics</h2><p class="muted">Content-free runtime and registry state.</p><div id="health-runtime"><p class="muted">Loading diagnostics...</p></div></div></div></section>
  <section id="route-analytics" class="route-view" hidden><div class="section-heading"><div><h2>Analytics</h2><p>Usage and planning estimates from the local observability layer.</p></div></div><div class="card table-card"><div id="analytics-content"><p class="muted">Loading metrics...</p></div></div><div class="card table-card"><h2>Estimated cost</h2><div id="cost-content"><p class="muted">Loading cost breakdown...</p></div></div></section>
  <section id="route-settings" class="route-view" hidden>
    <div class="section-heading"><div><h2>Settings</h2><p>Personalize your local workspace and manage API access.</p></div></div>
    <nav class="settings-tabs" aria-label="Settings tabs">
      <button type="button" class="settings-tab active" data-settings-tab="general" onclick="showSettingsTab('general')">General</button>
      <button type="button" class="settings-tab" data-settings-tab="api" onclick="showSettingsTab('api')">API access</button>
      <button type="button" class="settings-tab" data-settings-tab="credentials" onclick="showSettingsTab('credentials')">Credentials</button>
    </nav>
    <div id="settings-general" class="settings-panel">
      <div class="dashboard-grid">
        <div class="card"><h2>Workspace</h2><p class="muted">Local-first workspace preferences.</p><label class="switch-field" style="margin-top:14px">Theme<select id="theme-setting"><option>Dark — Ink</option><option>Dark — Midnight</option><option>Light</option></select></label><label class="switch-field" style="margin-top:12px">Density<select id="density-setting"><option>Comfortable</option><option>Compact</option></select></label></div>
        <div class="card"><h2>Refresh</h2><p class="muted">Choose how often live status is checked.</p><label class="switch-field" style="margin-top:14px">Auto-refresh<select id="refresh-setting"><option>Every 30 seconds</option><option>Every 60 seconds</option><option>Never</option></select></label></div>
      </div>
    </div>
    <div id="settings-api-panel" class="settings-panel" hidden><div class="dashboard-grid"><div class="card"><h2>API access</h2><form class="api-auth-form" onsubmit="connectApi(event)"><label for="api-token-input">API bearer token</label><input id="api-token-input" class="api-token-input" type="password" autocomplete="off" spellcheck="false"><label for="api-totp-input" style="margin-top:12px">TOTP code (2FA)</label><input id="api-totp-input" class="api-token-input" type="text" autocomplete="one-time-code" spellcheck="false" placeholder="6-digit code from authenticator app" maxlength="6"><div class="action-row"><button class="btn" type="submit">Connect</button><button class="btn btn-secondary" type="button" onclick="clearApiToken()">Clear token</button></div><p id="api-auth-status" class="muted" aria-live="polite">Enter a token only when the API requires bearer authentication. It stays in this page's memory and clears when the page reloads.</p></form><div id="settings-api-info"><p class="muted">Loading API information...</p></div></div><div class="card"><h2>Connection posture</h2><div id="settings-posture"><p class="muted">Loading posture...</p></div></div></div></div>
    <div id="settings-credentials" class="settings-panel" hidden><div class="dashboard-grid"><div class="card"><h2>Credential management</h2><p class="muted">Provider credentials are not accepted or displayed in this dashboard. Store them in the OS-native vault with <code>modelbridge credential store</code>, then reference them from a connection profile.</p></div><div class="card"><h2>Security</h2><p class="muted">The dashboard has no separate authentication and is intentionally loopback-only. The API bearer token authenticates API requests only; it does not enable remote dashboard access.</p></div></div></div>
  </section>
  <section id="route-agents" class="route-view" hidden><div class="section-heading"><div><h2>Agents</h2><p>Registered AI agents and their capabilities.</p></div><button class="btn" onclick="loadAgents()">Refresh</button></div><div class="card table-card"><div id="agents-content"><p class="muted">Loading agents...</p></div></div></section>
  <section id="route-context-packages" class="route-view" hidden><div class="section-heading"><div><h2>Context Packages</h2><p>Stored context packages for transfer.</p></div><button class="btn" onclick="loadContextPackages()">Refresh</button></div><div class="card table-card"><div id="context-packages-content"><p class="muted">Loading packages...</p></div></div></section>
  <section id="route-transfers" class="route-view" hidden><div class="section-heading"><div><h2>Transfers</h2><p>Context transfer history.</p></div><button class="btn" onclick="loadContextTransfers()">Refresh</button></div><div class="card table-card"><div id="transfers-content"><p class="muted">Loading transfers...</p></div></div></section>
  <section id="route-workflows" class="route-view" hidden><div class="section-heading"><div><h2>Workflows</h2><p>Workflow definitions and execution status.</p></div><button class="btn" onclick="loadWorkflows()">Refresh</button></div><div class="card table-card"><div id="workflows-content"><p class="muted">Loading workflows...</p></div></div></section>
  <section id="route-integrations" class="route-view" hidden><div class="section-heading"><div><h2>Integrations</h2><p>Registered integrations and connectors.</p></div><button class="btn" onclick="loadIntegrations()">Refresh</button></div><div class="card table-card"><div id="integrations-content"><p class="muted">Loading integrations...</p></div></div></section>
  <section id="route-permissions" class="route-view" hidden>
    <div class="section-heading">
      <div>
        <h2>Permissions &amp; Policies</h2>
        <p>What agents can do on their own, what needs your sign-off, and what's always blocked.</p>
      </div>
      <div style="display:flex;align-items:center;gap:12px;margin-bottom:16px;">
        <label for="policy-search" style="position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);">Search policies or agents</label>
        <input id="policy-search" type="search" placeholder="Search policies or agents." style="background:var(--surface-2);border:1px solid var(--border);border-radius:8px;color:var(--text);font-size:13px;padding:9px 12px;min-width:240px;">
        <button type="button" class="press" aria-pressed="true" onclick="filterBiz('all')">All agents</button>
        <button type="button" class="btn btn-secondary" onclick="loadPermissions()">Refresh</button>
      </div>
      <div style="position:relative;display:grid;grid-template-columns:repeat(3,1fr);gap:20px;margin-bottom:28px;">
        <div class="card" style="padding:18px;border-top:3px solid var(--ok);">
          <h2 style="font-size:14px;font-weight:600;">Allow — autonomous</h2>
          <div id="permissions-allow">
            <div class="empty-state">Loading policies…</div>
          </div>
        </div>
        <div class="card" style="padding:18px;border-top:3px solid var(--ask);">
          <span class="dot" style="background:var(--ask);"></span>
          <h2 style="font-size:14px;font-weight:600;">Ask for approval</h2>
          <div id="permissions-ask">
            <div class="empty-state">Loading policies…</div>
          </div>
        </div>
        <div class="card" style="padding:18px;border-top:3px solid var(--deny);">
          <span class="dot" style="background:var(--deny);"></span>
          <h2 style="font-size:14px;font-weight:600;">Deny — always blocked</h2>
          <div id="permissions-deny">
            <div class="empty-state">Loading policies…</div>
          </div>
        </div>
      </div>
      <div class="card" style="padding:20px;">
        <h2 style="font-size:15px;font-weight:600;margin-bottom:14px;">Approval history</h2>
        <div id="permissions-history">
          <div class="empty-state">Loading approval history…</div>
        </div>
      </div>
    </div>
  </section>
  <section id="route-notifications" class="route-view" hidden><div class="section-heading"><div><h2>Notifications</h2><p>System notifications and alerts.</p></div><button class="btn" onclick="loadNotifications()">Refresh</button></div><div class="card table-card"><div id="notifications-content"><p class="muted">Loading notifications...</p></div></div></section>
  <section id="route-workspaces" class="route-view" hidden><div class="section-heading"><div><h2>Workspaces</h2><p>Workspace management.</p></div><button class="btn" onclick="loadWorkspaces()">Refresh</button></div><div class="card table-card"><div id="workspaces-content"><p class="muted">Loading workspaces...</p></div></div></section>
  <section id="route-archives" class="route-view" hidden><div class="section-heading"><div><h2>Archives</h2><p>Immutable context archives.</p></div><button class="btn" onclick="loadArchives()">Refresh</button></div><div class="card table-card"><div id="archives-content"><p class="muted">Loading archives...</p></div></div></section>
  <section id="route-transformations" class="route-view" hidden><div class="section-heading"><div><h2>Transformation History</h2><p>Context transformation records.</p></div><button class="btn" onclick="loadTransformations()">Refresh</button></div><div class="card table-card"><div id="transformations-content"><p class="muted">Loading transformations...</p></div></div></section>

  <section id="route-security" class="route-view" hidden><div class="security-grid"><div class="security-card"><span class="security-icon">◉</span><div><h2>Network</h2><p>Exposure and network configuration</p></div><strong id="security-network">Checking</strong></div><div class="security-card"><span class="security-icon">◆</span><div><h2>Credentials</h2><p>Provider credential state</p></div><strong id="security-credentials">Checking</strong></div><div class="security-card"><span class="security-icon">◌</span><div><h2>Permissions</h2><p>Authorization boundary</p></div><strong id="security-permissions">Review</strong></div><div class="security-card"><span class="security-icon">≡</span><div><h2>Audit logs</h2><p>Content-free security events</p></div><strong id="security-audit">Checking</strong></div></div><div class="card security-detail"><div class="card-heading"><div><h2>Security center</h2><p>Verified posture from the existing local API and diagnostics.</p></div><span class="data-chip">NO SECRETS EXPOSED</span></div><div id="security-content"><p class="muted">Loading diagnostics...</p></div></div></section>
  <section id="route-capabilities" class="route-view" hidden><div class="section-heading"><div><h2>Agent Capabilities</h2><p>Capabilities exposed by locally running agents.</p></div></div><button class="btn" onclick="loadAgents()">Refresh</button><div class="card table-card"><div id="capabilities-content"><p class="muted">Loading agent capabilities...</p></div></div></section>
  <section id="route-credentials" class="route-view" hidden><div class="section-heading"><div><h2>Credentials</h2><p>Provider credential state and management.</p></div></div><div class="card"><h2>Credential surface</h2><p class="muted">Provider credentials are held in the local credential store and are never written to disk in plain text.</p><div id="credentials-content"><p class="muted">Loading credential state...</p></div></div></section>
  <section id="route-audit-logs" class="route-view" hidden><div class="section-heading"><div><h2>Audit Logs</h2><p>Content-free security events from the local API process.</p></div></div><div class="card"><h2>Audit events</h2><div id="audit-logs-content"><p class="muted">Loading audit events...</p></div></div></section>
  <section id="route-api" class="route-view" hidden><div class="section-heading"><div><h2>Local API</h2><p>Local API endpoint status and configuration.</p></div></div><div class="card"><h2>API status</h2><div id="api-info-content"><p class="muted">Loading API information...</p></div></div></section>

  <section id="route-business" class="route-view" hidden><div class="section-heading"><div><h2>Business</h2><p>Business profile, settings, and configuration.</p></div></div><div class="card"><h2>Business Profile</h2><p class="muted">Business information and branding will appear here.</p><div id="business-content"><p class="muted">Loading business data...</p></div></div></section>

  <section id="route-team" class="route-view" hidden><div class="section-heading"><div><h2>Team</h2><p>Team structure and collaboration settings.</p></div></div><div class="card"><h2>Team Settings</h2><p class="muted">Team configuration and permissions will appear here.</p><div id="team-content"><p class="muted">Loading team data...</p></div></div></section>

  <section id="route-members" class="route-view" hidden><div class="section-heading"><div><h2>Members</h2><p>Team members and their roles.</p></div></div><div class="card"><h2>Member Management</h2><p class="muted">Member list and role assignments will appear here.</p><div id="members-content"><p class="muted">Loading members...</p></div></div></section>

  <section id="route-billing" class="route-view" hidden><div class="section-heading"><div><h2>Billing</h2><p>Subscription, usage, and billing history.</p></div></div><div class="card"><h2>Billing Overview</h2><p class="muted">Billing information and subscription details will appear here.</p><div id="billing-content"><p class="muted">Loading billing data...</p></div></div></section>

  <!-- Infrastructure Map: connection diagram -->
  <section id="route-infrastructure-map" class="route-view" hidden>
    <div class="section-heading">
      <div>
        <h2>Infrastructure Map</h2>
        <p>How ModelBridge resources connect — businesses, workspaces, projects, agents, workflows, executions, integrations, and approvals. Node counts come from the local API.</p>
      </div>
      <button class="btn" onclick="loadInfrastructureMap()">Refresh map</button>
    </div>
    <div class="infra-map" id="infrastructure-map-canvas">
      <div class="empty">Loading connection map…</div>
    </div>
    <div class="infra-legend" id="infrastructure-map-legend"></div>
    <div class="muted" id="infrastructure-map-hint" style="margin-top:8px;"></div>
  </section>
</main>

<script>
  const API_HOST = window.location.hostname || '127.0.0.1';
  const API_BASE = `http://${API_HOST}:__API_PORT__`;
  let apiBearerToken = '';
  let apiTotpCode = '';
  let apiAuthenticationRequired = false;
  let apiTotpRequired = false;
  const HTML_ESCAPES = {
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  };

  function esc(value) {
    return String(value ?? '').replace(/[&<>"']/g, (ch) => HTML_ESCAPES[ch]);
  }

  function apiRequestHeaders(headers = {}) {
    const h = apiBearerToken
      ? { ...headers, Authorization: `Bearer ${apiBearerToken}` }
      : headers;
    if (apiTotpCode) {
      h['X-TOTP'] = apiTotpCode;
    }
    return h;
  }

  function setApiAuthStatus(message) {
    const status = document.getElementById('api-auth-status');
    if (status) status.textContent = message;
  }

  function showToast(message) {
    const existing = document.querySelector('.toast');
    if (existing) existing.remove();
    const toast = document.createElement('div');
    toast.className = 'toast';
    toast.setAttribute('role', 'status');
    toast.textContent = message;
    document.body.appendChild(toast);
    window.setTimeout(() => toast.remove(), 2800);
  }

  function applyPreferences() {
    const theme = localStorage.getItem('modelbridge-theme') || 'light';
    const density = localStorage.getItem('modelbridge-density') || 'comfortable';
    document.body.dataset.theme = theme;
    document.body.dataset.density = density;
    const themeField = document.getElementById('theme-setting');
    const densityField = document.getElementById('density-setting');
    if (themeField) themeField.value = theme === 'ink' ? 'Dark — Ink' : theme === 'light' ? 'Light' : 'Dark — Midnight';
    if (densityField) densityField.value = density === 'compact' ? 'Compact' : 'Comfortable';
  }

  function savePreference(name, value) {
    localStorage.setItem(`modelbridge-${name}`, value);
    applyPreferences();
    showToast(`${name[0].toUpperCase()}${name.slice(1)} preference updated`);
  }

  function configureSettings() {
    applyPreferences();
    const theme = document.getElementById('theme-setting');
    const density = document.getElementById('density-setting');
    const refresh = document.getElementById('refresh-setting');
    if (theme) theme.addEventListener('change', () => savePreference('theme', theme.value.includes('Ink') ? 'ink' : theme.value === 'Light' ? 'light' : 'midnight'));
    if (density) density.addEventListener('change', () => savePreference('density', density.value === 'Compact' ? 'compact' : 'comfortable'));
    if (refresh) {
      const saved = localStorage.getItem('modelbridge-refresh') || '30';
      refresh.value = saved === '60' ? 'Every 60 seconds' : saved === 'never' ? 'Never' : 'Every 30 seconds';
      refresh.addEventListener('change', () => {
        const value = refresh.value === 'Every 60 seconds' ? '60' : refresh.value === 'Never' ? 'never' : '30';
        localStorage.setItem('modelbridge-refresh', value);
        configureRefreshTimer();
        showToast(value === 'never' ? 'Auto-refresh paused' : `Auto-refresh set to every ${value} seconds`);
      });
    }
  }

  let refreshTimer = null;
  function configureRefreshTimer() {
    if (refreshTimer) window.clearInterval(refreshTimer);
    const value = localStorage.getItem('modelbridge-refresh') || '30';
    if (value !== 'never') refreshTimer = window.setInterval(refreshAll, Number(value) * 1000);
  }

  function connectApi(event) {
    event.preventDefault();
    const field = document.getElementById('api-token-input');
    const token = field.value.trim();
    field.value = '';
    const totpField = document.getElementById('api-totp-input');
    const totpCode = totpField ? totpField.value.trim() : '';
    if (!token) {
      setApiAuthStatus('Enter a bearer token, or clear the token to use unauthenticated loopback access.');
      field.focus();
      return;
    }
    apiBearerToken = token;
    apiTotpCode = totpCode;
    apiAuthenticationRequired = false;
    apiTotpRequired = false;
    setApiAuthStatus('Checking API access. The token remains only in this page memory.');
    refreshAll();
  }

  function clearApiToken() {
    apiBearerToken = '';
    apiTotpCode = '';
    apiAuthenticationRequired = false;
    apiTotpRequired = false;
    const field = document.getElementById('api-token-input');
    const totpField = document.getElementById('api-totp-input');
    if (field) field.value = '';
    if (totpField) totpField.value = '';
    setApiAuthStatus('Token cleared from this page.');
    refreshAll();
  }

  const FETCH_TIMEOUT_MS = 10000;

  async function fetchJSON(path) {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);
    try {
      const response = await fetch(`${API_BASE}${path}`, {
        headers: apiRequestHeaders(),
        cache: 'no-store',
        signal: controller.signal,
      });
      clearTimeout(timeoutId);
      if (response.status === 401) {
        const text = await response.text();
        let message;
        try {
          const data = JSON.parse(text);
          message = data.detail || text;
        } catch {
          message = text;
        }
        // Check if TOTP is required
        if (message.toLowerCase().includes('totp') || message.toLowerCase().includes('2fa')) {
          apiTotpRequired = true;
          setApiAuthStatus('This API requires a TOTP code. Enter it in Settings > API access.');
        } else {
          apiAuthenticationRequired = true;
          setApiAuthStatus(
            apiBearerToken
              ? 'The API rejected this bearer token. Check it and reconnect.'
              : 'This API requires a bearer token. Enter it in Settings > API access.',
          );
        }
      }
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      apiAuthenticationRequired = false;
      apiTotpRequired = false;
      if (apiBearerToken) setApiAuthStatus('API request succeeded. The token remains only in this page memory.');
      return await response.json();
    } catch (error) {
      clearTimeout(timeoutId);
      console.error(error);
      return null;
    }
  }

  function showUnavailable(id, message, detail = 'Start the local API with modelbridge serve.') {
    document.getElementById(id).innerHTML = `
      <p class="empty-state">${esc(message)}<br>
        <span class="muted">${esc(detail)}</span>
      </p>`;
  }

  async function refreshStatus() {
    const status = await fetchJSON('/api/status');
    const indicator = document.getElementById('posture-indicator');
    const label = document.getElementById('loopback-indicator');
    if (!status) {
      indicator.className = 'status-indicator status-error';
      label.textContent = apiAuthenticationRequired ? 'API authentication required' : 'API unreachable';
      document.getElementById('metric-posture').textContent =
        apiAuthenticationRequired ? 'Auth required' : 'Offline';
      showUnavailable(
        'status-content',
        apiAuthenticationRequired ? 'The API requires a valid bearer token.' : 'No response from the local API.',
        apiAuthenticationRequired
          ? 'Enter the token in Settings > API access.'
          : 'Start the local API with modelbridge serve.',
      );
      return;
    }
    const loopback = status.loopback_only === true;
    indicator.className = `status-indicator ${loopback ? 'status-ok' : 'status-warn'}`;
    label.textContent = loopback
      ? `Loopback-only on ${API_HOST}:${status.port}`
      : `Remote API on ${API_HOST}:${status.port} (Bearer authentication required)`;
    document.getElementById('metric-posture').textContent = loopback ? 'Healthy' : 'Review';
    document.getElementById('metric-api').textContent = `${API_HOST}:${status.port}`;
    const statusMarkup = `
      <p><strong>Running:</strong> ${status.is_running ? 'Yes' : 'No'}</p>
      <p><strong>API host:</strong> ${esc(status.host)}</p>
      <p><strong>API port:</strong> ${esc(status.port)}</p>
      <p><strong>Loopback-only:</strong> ${loopback ? 'Yes' : 'No'}</p>
      <p><strong>Providers:</strong> ${esc((status.providers || []).join(', ') || 'none')}</p>
    `;
    ['status-content', 'health-status'].forEach((id) => {
      const target = document.getElementById(id);
      if (target) target.innerHTML = statusMarkup;
    });
    const network = document.getElementById('security-network');
    if (network) network.textContent = loopback ? 'Loopback only' : 'Review exposure';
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
    document.getElementById('metric-providers').textContent = providers.length;
    const credentialState = document.getElementById('security-credentials');
    if (credentialState) {
      const required = providers.filter((provider) => provider.credential_required === true).length;
      credentialState.textContent = required ? `${required} require review` : (providers.length ? 'Requirements known' : 'No providers');
    }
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

  async function loadAgents() {
    const data = await fetchJSON('/api/agents');
    const overviewTarget = document.getElementById('overview-agents');
    if (!data) {
      showUnavailable('agents-content', 'Agent data unavailable.');
      if (overviewTarget) {
        overviewTarget.innerHTML = '<p class="empty-state">Agent data unavailable.</p>';
      }
      return;
    }
    const overviewHtml = data.slice(0, 5).map((a) => `<tr><td><strong>${esc(a.name)}</strong></td><td>${esc(a.framework)}</td><td><span class="badge badge-ok">${esc(a.status)}</span></td></tr>`).join('');
    document.getElementById('agents-content').innerHTML = data.length === 0
      ? '<p class="empty-state">No agents registered yet.</p>'
      : `<table><thead><tr><th>ID</th><th>Name</th><th>Framework</th><th>Status</th></tr></thead><tbody>${data.map((a) => `<tr><td><strong>${esc(a.agent_id)}</strong></td><td>${esc(a.name)}</td><td>${esc(a.framework)}</td><td><span class="badge badge-ok">${esc(a.status)}</span></td></tr>`).join('')}</tbody></table>`;
    if (overviewTarget) {
      overviewTarget.innerHTML = data.length === 0
        ? '<p class="empty-state">No agents registered yet.</p>'
        : `<div style="overflow-x:auto;"><table class="overview-table"><thead><tr><th>Name</th><th>Framework</th><th>Status</th></tr></thead><tbody>${overviewHtml}</tbody></table></div>`;
    }
  }

  async function loadContextPackages() {
    const data = await fetchJSON('/api/context/packages');
    if (!data) { showUnavailable('context-packages-content', 'Context packages unavailable.'); return; }
    const html = (data || []).map((p) => `<tr><td><strong>${esc(p.package_id)}</strong></td><td>${esc(p.source)}</td><td>${esc(p.source_type)}</td></tr>`).join('');
    document.getElementById('context-packages-content').innerHTML = (data || []).length === 0
      ? '<p class="empty-state">No context packages yet.</p>'
      : `<table><thead><tr><th>ID</th><th>Source</th><th>Type</th></tr></thead><tbody>${html}</tbody></table>`;
  }

  async function loadContextTransfers() {
    const data = await fetchJSON('/api/context/transfers');
    if (!data) { showUnavailable('transfers-content', 'Transfers unavailable.'); return; }
    const html = (data || []).map((t) => `<tr><td><strong>${esc(t.transfer_id)}</strong></td><td>${esc(t.source_agent)}</td><td>${esc(t.destination_agent)}</td><td><span class="badge badge-ok">${esc(t.status)}</span></td></tr>`).join('');
    document.getElementById('transfers-content').innerHTML = (data || []).length === 0
      ? '<p class="empty-state">No transfers yet.</p>'
      : `<table><thead><tr><th>ID</th><th>Source</th><th>Destination</th><th>Status</th></tr></thead><tbody>${html}</tbody></table>`;
  }

  async function loadWorkflows() {
    const data = await fetchJSON('/api/workflows');
    if (!data) { showUnavailable('workflows-content', 'Workflows unavailable.'); return; }
    const html = (data || []).map((w) => `<tr><td><strong>${esc(w.workflow_id)}</strong></td><td>${esc(w.name)}</td><td><span class="badge badge-ok">${esc(w.status)}</span></td></tr>`).join('');
    document.getElementById('workflows-content').innerHTML = (data || []).length === 0
      ? '<p class="empty-state">No workflows yet.</p>'
      : `<table><thead><tr><th>ID</th><th>Name</th><th>Status</th></tr></thead><tbody>${html}</tbody></table>`;
  }

  async function loadIntegrations() {
    const data = await fetchJSON('/api/integrations');
    if (!data) { showUnavailable('integrations-content', 'Integrations unavailable.'); return; }
    const html = (data || []).map((i) => `<tr><td><strong>${esc(i.integration_id)}</strong></td><td>${esc(i.name)}</td><td>${esc(i.type)}</td><td><span class="badge badge-verified">enabled</span></td></tr>`).join('');
    document.getElementById('integrations-content').innerHTML = (data || []).length === 0
      ? '<p class="empty-state">No integrations registered yet.</p>'
      : `<table><thead><tr><th>ID</th><th>Name</th><th>Type</th><th>Status</th></tr></thead><tbody>${html}</tbody></table>`;
  }

  async function loadPermissions() {
    const data = await fetchJSON('/api/permissions');
    if (!data) {
      ['permissions-allow', 'permissions-ask', 'permissions-deny', 'permissions-history'].forEach((id) => {
        const t = document.getElementById(id);
        if (t) t.innerHTML = '<div class="empty-state">Permissions unavailable.</div>';
      });
      return;
    }
    const list = Array.isArray(data) ? data : [];
    const allow = list.filter((p) => String(p.policy || '').toLowerCase() === 'allow');
    const ask = list.filter((p) => String(p.policy || '').toLowerCase() === 'ask');
    const deny = list.filter((p) => String(p.policy || '').toLowerCase() === 'deny');

    const policyItem = (p) => `
      <div class="policy">
        <strong>${esc(p.resource || '')}</strong>
        <div>
          <span class="chip ${String(p.policy || '').toLowerCase() === 'ok' ? 'chip-ok' : String(p.policy || '').toLowerCase() === 'ask' ? 'chip-ask' : 'chip-deny'}">${esc(String(p.policy || '').toUpperCase())}</span>
          <span class="chip">${esc(String(p.scope || '').toUpperCase())}</span>
        </div>
        <div style="font-size:11px;color:var(--text-dim);margin-top:4px;">${esc(p.principal || 'all agents')} · updated recently</div>
      </div>
    `;

    const render = (id, items) => {
      const t = document.getElementById(id);
      if (!t) return;
      t.innerHTML = items.length ? items.map(policyItem).join('') : '<div class="empty-state">No policies.</div>';
    };

    render('permissions-allow', allow);
    render('permissions-ask', ask);
    render('permissions-deny', deny);

    // Approval history
    const history = document.getElementById('permissions-history');
    if (history) {
      history.innerHTML = list.length
        ? `<table><thead><tr><th style="width:22%;">Agent</th><th>Action</th><th>Decision</th><th>When</th></tr></thead>
        <tbody>${list.map((p) => `
          <tr>
            <td><strong>${esc(p.principal || '')}</strong></td>
            <td>${esc(p.resource || '')}</td>
            <td><span class="dot" style="background:${String(p.policy || '').toLowerCase() === 'allow' ? 'var(--ok)' : String(p.policy || '').toLowerCase() === 'ask' ? 'var(--ask)' : 'var(--deny)'}"></span> ${esc(String(p.policy || '').toUpperCase())}</td>
            <td class="muted" style="font-size:11px;">recently</td>
          </tr>
        `).join('')}</tbody></table>`
        : '<div class="empty-state">No approval history yet.</div>';
    };
  }

  async function loadNotifications() {
    const data = await fetchJSON('/api/notifications');
    if (!data) { showUnavailable('notifications-content', 'Notifications unavailable.'); return; }
    const html = (data || []).map((n) => `<tr><td>${esc(n.severity || 'info')}</td><td>${esc(n.message || '')}</td><td>${esc(n.timestamp || '')}</td></tr>`).join('');
    document.getElementById('notifications-content').innerHTML = (data || []).length === 0
      ? '<p class="empty-state">No notifications.</p>'
      : `<table><thead><tr><th>Severity</th><th>Message</th><th>Time</th></tr></thead><tbody>${html}</tbody></table>`;
  }

  async function loadWorkspaces() {
    const data = await fetchJSON('/api/workspaces');
    if (!data) { showUnavailable('workspaces-content', 'Workspaces unavailable.'); return; }
    const html = (data || []).map((w) => `<tr><td><strong>${esc(w.id)}</strong></td><td>${esc(w.name)}</td></tr>`).join('');
    document.getElementById('workspaces-content').innerHTML = (data || []).length === 0
      ? '<p class="empty-state">No workspaces yet.</p>'
      : `<table><thead><tr><th>ID</th><th>Name</th></tr></thead><tbody>${html}</tbody></table>`;
  }

  async function loadArchives() {
    const data = await fetchJSON('/api/context/archives');
    if (!data) { showUnavailable('archives-content', 'Archives unavailable.'); return; }
    const html = (data || []).map((a) => `<tr><td><strong>${esc(a.archive_id || a.id || '')}</strong></td><td>${esc(a.source || '')}</td></tr>`).join('');
    document.getElementById('archives-content').innerHTML = (data || []).length === 0
      ? '<p class="empty-state">No archives yet.</p>'
      : `<table><thead><tr><th>ID</th><th>Source</th></tr></thead><tbody>${html}</tbody></table>`;
  }

  async function loadTransformations() {
    const data = await fetchJSON('/api/context/transformations');
    if (!data) { showUnavailable('transformations-content', 'Transformations unavailable.'); return; }
    const html = (data || []).map((t) => `<tr><td><strong>${esc(t.record_id || t.id || '')}</strong></td><td>${esc(t.transform_type || '')}</td><td>${esc(t.source_package_id || '')}</td></tr>`).join('');
    document.getElementById('transformations-content').innerHTML = (data || []).length === 0
      ? '<p class="empty-state">No transformation records yet.</p>'
      : `<table><thead><tr><th>ID</th><th>Type</th><th>Source</th></tr></thead><tbody>${html}</tbody></table>`;
  }

  async function loadModels() {
    const models = await fetchJSON('/api/models');
    if (!models) {
      showUnavailable('models-content', 'Stored model registry unavailable.');
      showUnavailable('overview-distribution', 'Model registry unavailable.');
      return;
    }
    if (models.error) {
      document.getElementById('models-content').innerHTML = `
        <p class="empty-state">The model registry could not be read.</p>
        <p class="muted">${esc(models.error)}</p>
        <p class="muted">Run <strong>modelbridge models refresh</strong> after moving the broken file away.</p>
      `;
      document.getElementById('overview-distribution').innerHTML = `
        <p class="empty-state">The model registry could not be read.</p>
        <p class="muted">${esc(models.error)}</p>
      `;
      return;
    }
    const rows = models.data || [];
    document.getElementById('metric-models').textContent = rows.length;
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
    const providerCounts = new Map();
    rows.forEach((model) => {
      const provider = model.owned_by || 'Unknown';
      providerCounts.set(provider, (providerCounts.get(provider) || 0) + 1);
    });
    const distributions = [...providerCounts.entries()].sort((a, b) => b[1] - a[1]);
    const maxProviderModels = Math.max(...distributions.map(([, count]) => count), 0);
    document.getElementById('overview-distribution').innerHTML = distributions.length
      ? `<div class="distribution-list">${distributions.map(([provider, count]) => `
          <div class="distribution-row">
            <span class="usage-model" title="${esc(provider)}">${esc(provider)}</span>
            <span class="distribution-track"><span class="distribution-fill" style="--bar-width:${Math.round((count / maxProviderModels) * 100)}%"></span></span>
            <strong class="usage-value">${esc(count)}</strong>
          </div>
        `).join('')}</div>`
      : '<p class="empty-state">No models recorded yet.</p>';
    const totalTarget = document.getElementById('models-total');
    if (totalTarget) totalTarget.textContent = rows.length;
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
    const runtimeMarkup = `
      <p><strong>Platform:</strong> ${esc(sys.platform || 'unknown')}</p>
      <p><strong>Python:</strong> ${esc(sys.python_version || 'unknown')}</p>
      <p><strong>Registered providers:</strong> ${esc(stats.providers ?? 0)}</p>
      <p><strong>Registered platforms:</strong> ${esc(stats.platforms ?? 0)}</p>
      <p class="muted">Content-free diagnostics; prompts and completions are never exported.</p>
    `;
    ['resources-content', 'health-runtime', 'audit-logs-content'].forEach((id) => {
      const target = document.getElementById(id);
      if (target) target.innerHTML = runtimeMarkup;
    });
    document.getElementById('audit-content').innerHTML = `
      <p><strong>Total events:</strong> ${esc(audit.total_records ?? 0)}</p>
      <p><strong>Event types:</strong> ${esc(JSON.stringify(audit.event_types || {}))}</p>
      <p><strong>Outcomes:</strong> ${esc(JSON.stringify(audit.outcomes || {}))}</p>
      <p class="muted">Audit log is append-only and content-free.</p>
    `;
    const activityAudit = document.getElementById('activity-audit');
    if (activityAudit) activityAudit.innerHTML = document.getElementById('audit-content').innerHTML;
    const activityTarget = document.getElementById('system-activity');
    if (activityTarget) {
      const eventTypes = Object.entries(audit.event_types || {});
      const items = eventTypes.length
        ? eventTypes.slice(0, 5).map(([name, count]) => `<div class="activity-item"><span></span><div><strong>${esc(name)}</strong><small>${esc(count)} recorded event${Number(count) === 1 ? '' : 's'}</small></div><span class="activity-status">Recorded</span></div>`).join('')
        : '<p class="empty-state">No audit events recorded yet.</p>';
      activityTarget.innerHTML = `<div class="activity-list">${items}</div>`;
    }
    const auditCount = document.getElementById('security-audit');
    if (auditCount) auditCount.textContent = `${audit.total_records ?? 0} records`;
    const notifications = document.getElementById('notification-list');
    if (notifications) {
      const total = Number(audit.total_records ?? 0);
      notifications.innerHTML = total
        ? `<div class="notification-row">${esc(total)} content-free audit event${total === 1 ? '' : 's'} recorded<small>Diagnostics summary</small></div><div class="notification-row">Runtime diagnostics available<small>${esc(sys.platform || 'Unknown platform')}</small></div>`
        : '<div class="notification-row">No audit events recorded<small>Local runtime</small></div>';
    }
    const security = document.getElementById('security-content');
    if (security) security.innerHTML = `<p><strong>Diagnostics:</strong> ${statusText(sys)}</p><p><strong>Audit records:</strong> ${esc(audit.total_records ?? 0)}</p><p class="muted">Secrets and unrestricted prompt content are not exported by diagnostics.</p>`;
  }

  function statusText(systemInfo) {
    return systemInfo && systemInfo.platform ? 'Available' : 'Unknown';
  }

  function loadApiCard() {
    const content = `
      <p><strong>Base URL:</strong> <code>${esc(API_BASE)}</code></p>
      <p class="muted">OpenAI-compatible clients use <code>/v1/models</code> and
         <code>/v1/chat/completions</code>. Configuration switches remain CLI
         transactions: <strong>modelbridge switch ...</strong> previews, asks for
         approval, backs up and rolls back exactly like the command line.</p>
      <p class="muted">When the API requires bearer authentication, the token above is added to API requests only. It is not saved and clears when this page reloads. The dashboard itself remains loopback-only.</p>
    `;
    ['api-content', 'settings-api-info', 'api-info-content'].forEach((id) => {
      const target = document.getElementById(id);
      if (target) target.innerHTML = content;
    });
  }

  async function loadAnalytics() {
    const envelope = await fetchJSON('/api/analytics/metrics');
    if (!envelope) {
      document.getElementById('analytics-content').innerHTML =
        '<p class="muted">Analytics unavailable.</p>';
      document.getElementById('overview-usage').innerHTML =
        '<p class="muted">Usage metrics unavailable.</p>';
      document.getElementById('metric-requests').textContent = '—';
      return;
    }
    const metrics = envelope?.metrics || {};
    const tokens = metrics.tokens || {};
    const modelsUsed = metrics.models_used || {};
    const totalRequests = Number(metrics.total_requests ?? 0);
    const totalTokens = Number(tokens.total_tokens ?? 0);
    document.getElementById('metric-requests').textContent = totalRequests.toLocaleString();
    const sortedModels = Object.entries(modelsUsed)
      .sort(([, a], [, b]) => Number(b.total_tokens ?? 0) - Number(a.total_tokens ?? 0));
    const maxModelTokens = Math.max(
      ...sortedModels.map(([, model]) => Number(model.total_tokens ?? 0)),
      0,
    );
    const usageRows = sortedModels.slice(0, 6).map(([model, entry]) => {
      const modelTokens = Number(entry.total_tokens ?? 0);
      const width = maxModelTokens ? Math.round((modelTokens / maxModelTokens) * 100) : 0;
      return `
        <div class="usage-row">
          <span class="usage-model" title="${esc(model)}">${esc(model)}</span>
          <span class="usage-track" role="progressbar" aria-label="${esc(model)} token usage" aria-valuemin="0" aria-valuemax="${esc(maxModelTokens)}" aria-valuenow="${esc(modelTokens)}"><span class="usage-fill" style="--bar-width:${width}%"></span></span>
          <strong class="usage-value">${modelTokens.toLocaleString()}</strong>
        </div>
      `;
    }).join('');
    document.getElementById('overview-usage').innerHTML = usageRows
      ? `<div class="usage-list">${usageRows}</div>`
      : '<p class="empty-state">No model usage recorded yet.</p>';
    const modelRows = sortedModels.map(([model, m]) => `
      <tr>
        <td><strong>${esc(model)}</strong></td>
        <td>${esc(m.requests ?? 0)}</td>
        <td>${esc(m.prompt_tokens ?? 0)}</td>
        <td>${esc(m.completion_tokens ?? 0)}</td>
        <td>${esc(m.total_tokens ?? 0)}</td>
      </tr>
    `).join('');
    document.getElementById('analytics-content').innerHTML = `
      <p><strong>Total requests:</strong> ${esc(totalRequests)}</p>
      <p><strong>Successful:</strong> ${esc(totalRequests - Number(metrics.total_errors ?? 0))}</p>
      <p><strong>Failures:</strong> ${esc(metrics.total_errors ?? 0)}</p>
      <p><strong>Total tokens:</strong> ${esc(totalTokens)}
         (prompt: ${esc(tokens.prompt_tokens ?? 0)}, completion: ${esc(tokens.completion_tokens ?? 0)})</p>
      <div style="margin-top:12px;">
        <table><thead><tr><th>Model</th><th>Requests</th><th>Prompt Tokens</th><th>Completion Tokens</th><th>Total Tokens</th></tr></thead>
        <tbody>${modelRows || '<tr><td colspan="5" class="empty-state">No model usage yet.</td></tr>'}</tbody></table>
      </div>
      <p class="muted">Process-local metrics only; reset when the API restarts. Prompts and completions are never logged.</p>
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

  /* ---------- Switch preview / approve ---------- */

  async function postJSON(path, body) {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);
    try {
      const response = await fetch(`${API_BASE}${path}`, {
        method: 'POST',
        headers: apiRequestHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(body),
        cache: 'no-store',
        signal: controller.signal,
      });
      clearTimeout(timeoutId);
      try { json = await response.json(); } catch { json = {}; }
      if (!response.ok) {
        if (response.status === 401) {
          apiAuthenticationRequired = true;
          setApiAuthStatus(
            apiBearerToken
              ? 'The API rejected this bearer token. Check it and reconnect.'
              : 'This API requires a bearer token. Enter it in Settings > API access.',
          );
        }
        return { error: json.error || `HTTP ${response.status}` };
      }
      apiAuthenticationRequired = false;
      if (apiBearerToken) setApiAuthStatus('API request succeeded. The token remains only in this page memory.');
      return json;
    } catch (error) {
      clearTimeout(timeoutId);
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
        fetchJSON('/api/providers'),
        fetchJSON('/api/models'),
        fetchJSON('/api/platforms'),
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
    const url = `/api/switch/preview?provider=${encodeURIComponent(provider)}&model=${encodeURIComponent(model)}&platform=${encodeURIComponent(platform)}`;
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
      result = await postJSON('/api/switch/approve', {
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

  const COMMANDS = [
    ['Overview', 'overview', 'Go to command center'], ['Models', 'models', 'Inspect model registry'],
    ['Providers', 'providers', 'Inspect provider connections'], ['Platforms', 'platforms', 'Inspect detected platforms'],
    ['Agents', 'agents', 'View registered agents'], ['Workflows', 'workflows', 'View workflow definitions'],
    ['Context Packages', 'context-packages', 'View context packages'], ['Transfers', 'transfers', 'View context transfers'],
    ['Integrations', 'integrations', 'View registered integrations'], ['Permissions', 'permissions', 'View permissions'],
    ['Notifications', 'notifications', 'View notifications'], ['Workspaces', 'workspaces', 'View workspaces'],
    ['Connections', 'connections', 'Preview a configuration switch'], ['Activity', 'activity', 'View operational activity'],
    ['Analytics', 'analytics', 'View usage and cost estimates'], ['System Health', 'system-health', 'View runtime diagnostics'],
    ['Security', 'security', 'Review verified security posture'], ['Settings', 'settings', 'Manage local dashboard settings'],
    ['Capabilities', 'capabilities', 'View agent capabilities'], ['Credentials', 'credentials', 'Manage provider credentials'],
    ['Audit Logs', 'audit-logs', 'View content-free audit events'], ['Local API', 'api', 'View local API status'],
    ['Infrastructure Map', 'infrastructure-map', 'View how ModelBridge resources connect'],
  ];

  function renderCommandPalette(query = '') {
    const normalized = query.trim().toLowerCase();
    const matches = COMMANDS.filter(([name, route, description]) => `${name} ${route} ${description}`.toLowerCase().includes(normalized));
    const target = document.getElementById('command-list');
    if (!target) return;
    target.innerHTML = matches.length ? matches.map(([name, route, description]) => `<button class="palette-item" type="button" onclick="showRoute('${route}'); closeCommandPalette()"><span><strong>${esc(name)}</strong><small>${esc(description)}</small></span><small>Open</small></button>`).join('') : '<p class="empty-state">No matching pages or actions.</p>';
  }

  function openCommandPalette() {
    const palette = document.getElementById('command-palette');
    const input = document.getElementById('command-input');
    if (!palette || !input) return;
    palette.hidden = false;
    input.value = '';
    renderCommandPalette();
    input.focus();
  }

  function closeCommandPalette() {
    const palette = document.getElementById('command-palette');
    if (palette) palette.hidden = true;
  }

  function toggleNotifications(event) {
    if (event) event.stopPropagation();
    const panel = document.getElementById('notification-center');
    if (panel) panel.classList.toggle('open');
  }

  function toggleUserMenu(event) {
    if (event) event.stopPropagation();
    const menu = document.getElementById('user-menu');
    const trigger = document.querySelector('.top-avatar');
    if (!menu) return;
    const open = menu.classList.toggle('open');
    if (trigger) trigger.setAttribute('aria-expanded', open ? 'true' : 'false');
  }

  function showSettingsTab(tab) {
    document.querySelectorAll('.settings-tab').forEach((button) => {
      button.classList.toggle('active', button.dataset.settingsTab === tab);
    });
    document.querySelectorAll('.settings-panel').forEach((panel) => {
      panel.hidden = panel.id !== `settings-${tab === 'general' ? 'general' : tab === 'api' ? 'api-panel' : 'credentials'}`;
    });
  }

  document.addEventListener('click', (event) => {
    const menu = document.getElementById('user-menu');
    if (menu && !event.target.closest('.top-actions') && !event.target.closest('.workspace-switcher') && !event.target.closest('.workspace-footer')) {
      menu.classList.remove('open');
      const trigger = document.querySelector('.top-avatar');
      if (trigger) trigger.setAttribute('aria-expanded', 'false');
    }
    const notifications = document.getElementById('notification-center');
    if (notifications && !event.target.closest('.top-icon') && !event.target.closest('.notification-center')) notifications.classList.remove('open');
  });

  document.addEventListener('keydown', (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); openCommandPalette(); }
    if (event.key === 'Escape') closeCommandPalette();
  });

  const ROUTE_META = {
    overview: ['Overview', 'System health and connected AI infrastructure.'],
    models: ['Models', 'Manage and inspect models available to the routing engine.'],
    providers: ['Providers', 'Connection state and credential requirements.'],
    platforms: ['Platforms', 'Supported AI development environments and detection state.'],
    connections: ['Connections', 'Preview a safe configuration change before anything is written.'],
    activity: ['Activity', 'Operational metadata without prompts or completions.'],
    analytics: ['Analytics', 'Usage and planning estimates from the local observability layer.'],
    settings: ['Settings', 'Local API configuration and credential management.'],
    security: ['Security', 'Review the existing audit and local-only posture.'],
    'system-health': ['System Health', 'Live status and content-free runtime diagnostics.'],
    integrations: ['Integrations', 'Registered integrations and connectors.'],
    'context-packages': ['Context Packages', 'Stored context packages.'],
    transfers: ['Transfers', 'Context transfer history.'],
    archives: ['Archives', 'Immutable context archives.'],
    transformations: ['Transformation History', 'Transformation records.'],
    permissions: ['Permissions', 'Authorization policies and approval records.'],
    credentials: ['Credentials', 'Credential management via secure backend.'],
    'audit-logs': ['Audit Logs', 'Content-free audit history.'],
    agents: ['Agents', 'Registered AI agents and capabilities.'],
    workflows: ['Workflows', 'Workflow definitions and execution.'],
    context: ['Context Engine', 'Context extraction and transfer surfaces.'],
    workspaces: ['Workspaces', 'Workspace management.'],
    capabilities: ['Capabilities', 'Agent capability discovery.'],
    notifications: ['Notifications', 'System notifications and alerts.'],
    api: ['Local API', 'The existing loopback API contract used by clients and the dashboard.'],
    'infrastructure-map': ['Infrastructure Map', 'How ModelBridge resources connect — businesses, workspaces, projects, agents, workflows, executions, integrations, and approvals.'],
  };

  function showRoute(route) {
    const key = ROUTE_META[route] ? route : 'overview';
    const plannedRoutes = [];
    const viewKey = plannedRoutes.includes(key) ? 'planned' : key;
    document.querySelectorAll('.route-view').forEach((view) => { view.hidden = view.id !== `route-${viewKey}`; });
    document.querySelectorAll('.top-nav a').forEach((link) => link.classList.toggle('active', link.getAttribute('href') === `#${key}`));
    const menu = document.getElementById('user-menu');
    if (menu) menu.classList.remove('open');
    const meta = ROUTE_META[key];
    document.getElementById('page-title').textContent = meta[0];
    document.getElementById('page-subtitle').textContent = meta[1];
    if (key === 'models') loadModels();
    if (key === 'providers') loadProviders();
    if (key === 'platforms') loadPlatforms();
    if (key === 'agents') loadAgents();
    if (key === 'context-packages') loadContextPackages();
    if (key === 'transfers') loadContextTransfers();
    if (key === 'workflows') loadWorkflows();
    if (key === 'integrations') loadIntegrations();
    if (key === 'permissions') loadPermissions();
    if (key === 'notifications') loadNotifications();
    if (key === 'workspaces') loadWorkspaces();
    if (key === 'archives') loadArchives();
    if (key === 'transformations') loadTransformations();
    if (key === 'connections') { loadResources(); loadSwitchCard(); }
    if (key === 'activity') { loadResources(); loadApiCard(); }
    if (key === 'analytics') { loadAnalytics(); loadCostEstimation(); }
    if (key === 'security') loadResources();
    if (key === 'system-health') { refreshStatus(); loadResources(); }
    if (key === 'capabilities') loadAgents();
    if (key === 'credentials') { loadApiCard(); showSettingsTab('credentials'); }
    if (key === 'api') loadApiCard();
    if (key === 'settings') loadApiCard();
    if (key === 'audit-logs') loadResources();
    if (key === 'infrastructure-map') loadInfrastructureMap();
    if (window.location.hash !== `#${key}`) history.replaceState(null, '', `#${key}`);
  }

  function refreshAll() {
    refreshStatus(); loadProviders(); loadPlatforms(); loadModels(); loadAgents(); loadResources(); loadSwitchCard(); loadApiCard(); loadAnalytics(); loadCostEstimation(); loadInfrastructureMap();
  }

  /* ---------- Infrastructure map: connection diagram ---------- */

  const INFRA_LAYERS = [
    { key: 'businesses', label: 'Businesses', path: '/api/v1/businesses', countField: 'length', nodeClass: 'node-business' },
    { key: 'workspaces', label: 'Workspaces', path: '/api/v1/workspaces', countField: 'length', nodeClass: 'node-workspace' },
    { key: 'projects', label: 'Projects', path: '/api/v1/projects', countField: 'length', nodeClass: 'node-project' },
    { key: 'agents', label: 'Agents', path: '/api/v1/agents', countField: 'length', nodeClass: 'node-agent' },
    { key: 'workflows', label: 'Workflows', path: '/api/v1/workflows', countField: 'length', nodeClass: 'node-workflow' },
    { key: 'executions', label: 'Executions', path: '/api/v1/executions', countField: 'length', nodeClass: 'node-execution' },
    { key: 'integrations', label: 'Integrations', path: '/api/v1/integrations', countField: 'length', nodeClass: 'node-integration' },
    { key: 'connections', label: 'Connections', path: '/api/v1/connections', countField: 'length', nodeClass: 'node-connection' },
    { key: 'approvals', label: 'Approvals', path: '/api/v1/approvals', countField: 'length', nodeClass: 'node-approval' },
    { key: 'audits', label: 'Audit events', path: '/api/v1/audit', countField: 'length', nodeClass: 'node-audit' },
  ];

  const INFRA_ROUTE_MAP = {
    businesses: 'business', workspaces: 'workspaces', projects: 'projects',
    agents: 'agents', workflows: 'workflows', executions: 'executions',
    integrations: 'integrations', connections: 'connections',
    approvals: 'approvals', audits: 'audit-logs',
  };

  async function loadInfrastructureMap() {
    const canvas = document.getElementById('infrastructure-map-canvas');
    const legend = document.getElementById('infrastructure-map-legend');
    const hint = document.getElementById('infrastructure-map-hint');
    if (!canvas) return;
    canvas.innerHTML = '<div class="empty">Loading connection map…</div>';
    if (legend) legend.innerHTML = '';
    if (hint) hint.textContent = '';

    const counts = {};
    await Promise.allSettled(INFRA_LAYERS.map(async (layer) => {
      try {
        const data = await fetchJSON(layer.path);
        counts[layer.key] = Array.isArray(data) ? data.length : 0;
      } catch {
        counts[layer.key] = 0;
      }
    }));

    renderInfrastructureMap(counts, canvas, legend, hint);
  }

  function renderInfrastructureMap(counts, canvas, legend, hint) {
    if (!canvas) return;
    canvas.innerHTML = '';

    const total = Object.values(counts).reduce((a, b) => a + b, 0);
    if (total === 0) {
      canvas.innerHTML = '<div class="empty">No resources yet. Create businesses, workspaces, projects, agents, or integrations through the local API to populate the map.</div>';
      if (hint) hint.textContent = 'Start with /api/v1/businesses and /api/v1/projects.';
      return;
    }

    const svgNS = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(svgNS, 'svg');
    svg.setAttribute('viewBox', '0 0 1100 520');
    svg.setAttribute('preserveAspectRatio', 'xMidYMid meet');
    svg.style.width = '100%';
    svg.style.height = '100%';

    // Defs: arrow marker + gradient
    const defs = document.createElementNS(svgNS, 'defs');
    const marker = document.createElementNS(svgNS, 'marker');
    marker.setAttribute('id', 'infra-arrow');
    marker.setAttribute('markerWidth', '10');
    marker.setAttribute('markerHeight', '10');
    marker.setAttribute('refX', '9');
    marker.setAttribute('refY', '5');
    marker.setAttribute('orient', 'auto');
    marker.setAttribute('markerUnits', 'strokeWidth');
    const arrowPath = document.createElementNS(svgNS, 'path');
    arrowPath.setAttribute('d', 'M0,0 L0,10 L10,5 z');
    arrowPath.setAttribute('fill', 'var(--border)');
    marker.appendChild(arrowPath);
    defs.appendChild(marker);
    svg.appendChild(defs);

    // Layout: horizontal layers left → right
    const layerOrder = ['businesses', 'workspaces', 'projects', 'agents', 'workflows', 'executions'];
    const sideNodes = ['integrations', 'connections', 'approvals', 'audits'];
    const layerX = { businesses: 60, workspaces: 240, projects: 420, agents: 600, workflows: 780, executions: 960 };
    const sideX = 1020;

    // Draw links (back to front so they sit behind nodes)
    const drawLink = (x1, y1, x2, y2) => {
      const link = document.createElementNS(svgNS, 'path');
      const midX = (x1 + x2) / 2;
      link.setAttribute('d', `M${x1},${y1} C${midX},${y1} ${midX},${y2} ${x2},${y2}`);
      link.setAttribute('class', 'link');
      svg.appendChild(link);
    };

    // Business → Workspace → Project → Agent → Workflow → Execution
    for (let i = 0; i < layerOrder.length - 1; i++) {
      const from = layerOrder[i];
      const to = layerOrder[i + 1];
      const c1 = counts[from] || 0;
      const c2 = counts[to] || 0;
      if (c1 === 0 && c2 === 0) continue;
      const y1 = 260 - (c1 > 0 ? 0 : 0);
      const y2 = 260 - (c2 > 0 ? 0 : 0);
      drawLink(layerX[from] + 70, y1, layerX[to], y2);
    }

    // Side nodes: integrations, connections, approvals, audits
    const sideY = [130, 260, 390, 500];
    sideNodes.forEach((key, i) => {
      if (counts[key] === 0) return;
      drawLink(layerX['executions'], 260, sideX, sideY[i]);
    });

    // Draw nodes
    const drawNode = (key, x, y, count, route) => {
      const group = document.createElementNS(svgNS, 'g');
      group.setAttribute('class', `node ${INFRA_LAYERS.find((l) => l.key === key)?.nodeClass || ''}`);
      group.setAttribute('transform', `translate(${x},${y})`);
      group.setAttribute('role', 'button');
      group.setAttribute('tabindex', '0');
      group.setAttribute('aria-label', `${INFRA_LAYERS.find((l) => l.key === key)?.label || key}: ${count}`);
      if (route) {
        group.onclick = () => showRoute(route);
        group.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') showRoute(route); };
      }

      const width = 90, height = 44, rx = 10;
      const rect = document.createElementNS(svgNS, 'rect');
      rect.setAttribute('width', width);
      rect.setAttribute('height', height);
      rect.setAttribute('rx', rx);
      rect.setAttribute('ry', rx);
      rect.setAttribute('class', INFRA_LAYERS.find((l) => l.key === key)?.nodeClass || '');
      group.appendChild(rect);

      const label = document.createElementNS(svgNS, 'text');
      label.setAttribute('x', width / 2);
      label.setAttribute('y', 16);
      label.setAttribute('text-anchor', 'middle');
      label.setAttribute('class', 'node-label');
      label.textContent = INFRA_LAYERS.find((l) => l.key === key)?.label || key;
      group.appendChild(label);

      const countText = document.createElementNS(svgNS, 'text');
      countText.setAttribute('x', width / 2);
      countText.setAttribute('y', 32);
      countText.setAttribute('text-anchor', 'middle');
      countText.setAttribute('class', 'node-count');
      countText.textContent = count;
      group.appendChild(countText);

      svg.appendChild(group);
    };

    // Main layer nodes
    layerOrder.forEach((key) => {
      const count = counts[key] || 0;
      if (count === 0) return;
      drawNode(key, layerX[key], 220, count, INFRA_ROUTE_MAP[key]);
    });

    // Side nodes
    sideNodes.forEach((key, i) => {
      const count = counts[key] || 0;
      if (count === 0) return;
      drawNode(key, sideX, sideY[i], count, INFRA_ROUTE_MAP[key]);
    });

    canvas.appendChild(svg);

    // Legend
    if (legend) {
      const legendItems = INFRA_LAYERS.filter((l) => (counts[l.key] || 0) > 0).map((layer) => {
        const c = counts[layer.key];
        return `<span class="legend-item"><span class="legend-dot" style="background:var(--border);border:2px solid currentColor;"></span>${layer.label}: <strong>${c}</strong></span>`;
      }).join('');
      legend.innerHTML = legendItems;
    }

    if (hint) {
      hint.textContent = `Nodes show live counts from /api/v1. Click a node to open that section. Arrows show resource flow from business → workspace → project → agent → workflow → execution.`;
    }
  }

  /* ---------- Business switcher ---------- */

  function toggleBizMenu(event) {
    if (event) event.stopPropagation();
    const menu = document.getElementById('biz-menu');
    if (menu) menu.hidden = !menu.hidden;
  }

  function selectBiz(bizId, el) {
    document.getElementById('active-biz-text').textContent = el.textContent;
    document.getElementById('biz-menu').hidden = true;
    showToast(`Switched to ${el.textContent}.`, 'success');
  }

  function filterBiz(agentId) {
    const btns = document.querySelectorAll('.press[aria-pressed]');
    btns.forEach((b) => b.setAttribute('aria-pressed', 'false'));
    if (event && event.target) event.target.setAttribute('aria-pressed', 'true');
    showToast(`Filtered to ${agentId}.`, 'info');
  }

  document.addEventListener('click', (event) => {
    const menu = document.getElementById('biz-menu');
    const switcher = document.querySelector('.business-switcher');
    if (menu && switcher && !switcher.contains(event.target)) {
      menu.hidden = true;
    }
  });

  window.addEventListener('hashchange', () => showRoute(window.location.hash.slice(1)));

  // Initialize
  configureSettings();
  refreshAll();
  showRoute(window.location.hash.slice(1) || 'overview');
  configureRefreshTimer();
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

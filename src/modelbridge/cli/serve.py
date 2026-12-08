"""Server lifecycle commands (serve, dashboard, kill)."""

from __future__ import annotations

import contextlib
import os
import signal
import time
from pathlib import Path
from typing import Any

import typer

from modelbridge.cli.shared import (
    API_DEFAULT_HOST,
    API_DEFAULT_PORT,
    DASHBOARD_HOST,
    DASHBOARD_PORT,
    _cleanup_stale_pid_file,
    _fail,
    _install_signal_handlers,
    _is_modelbridge_process,
    _is_stale_pid_file,
    _process_alive,
    _read_pid_file,
    _remove_pid_file_if_owned,
    _reset_shutdown_event,
    _run_until_stopped,
    _signal_by_name,
    _stop_handlers,
    _write_pid_file,
    app,
    console,
)
from modelbridge.security.tls import MTLSConfig


@app.command()
def dashboard(
    host: str = typer.Option(
        DASHBOARD_HOST,
        "--host",
        envvar="MODELBRIDGE_DASHBOARD_HOST",
        help="Loopback bind address only; remote dashboard access is disabled.",
    ),
    port: int = typer.Option(
        DASHBOARD_PORT,
        "--port",
        envvar="MODELBRIDGE_DASHBOARD_PORT",
        min=0,
        max=65535,
        help="Dashboard port (0 chooses an ephemeral port).",
    ),
    api_port: int = typer.Option(
        API_DEFAULT_PORT,
        "--api-port",
        envvar="MODELBRIDGE_API_PORT",
        min=0,
        max=65535,
        help="Local API port the dashboard proxies to.",
    ),
) -> None:
    """Serve only the local dashboard on top of an already-running API."""
    from modelbridge.cli import LocalDashboard

    dashboard = LocalDashboard(host=host, port=port)
    try:
        dashboard.start()
    except (OSError, ValueError) as exc:
        _fail(f"cannot start the dashboard: {exc}")
    _write_pid_file()
    _stop_handlers.clear()
    _reset_shutdown_event()
    _install_signal_handlers()
    _stop_handlers.append(dashboard.stop)
    console.print(f"Dashboard: http://{host}:{dashboard.port} (api on {host}:{api_port})")
    _run_until_stopped("Dashboard")
    _remove_pid_file_if_owned()
    dashboard.stop()


@app.command()
def serve(
    host: str = typer.Option(
        API_DEFAULT_HOST,
        "--host",
        envvar="MODELBRIDGE_HOST",
        help="Bind address. Loopback unless --allow-remote is set.",
    ),
    port: int = typer.Option(
        API_DEFAULT_PORT,
        "--port",
        envvar="MODELBRIDGE_PORT",
        min=0,
        max=65535,
        help="Local API port (0 chooses an ephemeral port).",
    ),
    dashboard_port: int = typer.Option(
        DASHBOARD_PORT,
        "--dashboard-port",
        envvar="MODELBRIDGE_DASHBOARD_PORT",
        min=0,
        max=65535,
        help="Dashboard port (0 chooses an ephemeral port).",
    ),
    no_dashboard: bool = typer.Option(
        False,
        "--no-dashboard",
        help="Serve only the local API.",
    ),
    allow_remote: bool = typer.Option(
        False,
        "--allow-remote",
        envvar="MODELBRIDGE_ALLOW_REMOTE",
        help=(
            "Allow a non-loopback API bind. Remote API access requires "
            "MODELBRIDGE_API_TOKEN or --api-token; the dashboard remains loopback-only."
        ),
    ),
    api_token: str | None = typer.Option(
        None,
        "--api-token",
        envvar="MODELBRIDGE_API_TOKEN",
        help="Bearer token required for non-loopback API access.",
    ),
    production_mode: bool = typer.Option(
        True,
        "--production-mode/--no-production-mode",
        envvar="MODELBRIDGE_PRODUCTION_MODE",
        help="Production mode (default): requires OS-native credential vault. Use --no-production-mode for local dev.",
    ),
    allow_insecure_fallback: bool = typer.Option(
        False,
        "--allow-insecure-fallback",
        help="Allow in-memory credential fallback (development only; implies --no-production-mode).",
    ),
    audit_retention_days: int = typer.Option(
        90,
        "--audit-retention-days",
        envvar="MODELBRIDGE_AUDIT_RETENTION_DAYS",
        min=1,
        max=3650,
        help="Audit log retention period in days (default: 90).",
    ),
    # Token rotation settings (Week 2: #2)
    token_rotation_interval_seconds: int = typer.Option(
        86400,
        "--token-rotation-interval",
        envvar="MODELBRIDGE_TOKEN_ROTATION_INTERVAL",
        min=3600,
        max=2592000,
        help="Token rotation interval in seconds (default: 86400 = 24h).",
    ),
    token_grace_period_seconds: int = typer.Option(
        3600,
        "--token-grace-period",
        envvar="MODELBRIDGE_TOKEN_GRACE_PERIOD",
        min=60,
        max=86400,
        help="Grace period for rotated tokens in seconds (default: 3600 = 1h).",
    ),
    # Request signing settings (Week 2: #4)
    require_request_signing: bool = typer.Option(
        False,
        "--require-request-signing/--no-request-signing",
        envvar="MODELBRIDGE_REQUIRE_REQUEST_SIGNING",
        help="Require HMAC request signing for remote API access (default: disabled).",
    ),
    signing_secret: str | None = typer.Option(
        None,
        "--signing-secret",
        envvar="MODELBRIDGE_SIGNING_SECRET",
        help="Secret key for HMAC request signing (default: uses current token).",
    ),
    # mTLS settings (Week 3: #3)
    mtls: bool = typer.Option(
        False,
        "--mtls/--no-mtls",
        envvar="MODELBRIDGE_MTLS",
        help="Enable mutual TLS authentication (default: disabled).",
    ),
    mtls_require_client_cert: bool = typer.Option(
        True,
        "--mtls-require-client-cert/--mtls-no-require-client-cert",
        envvar="MODELBRIDGE_MTLS_REQUIRE_CLIENT_CERT",
        help="Require client certificate for mTLS (default: required).",
    ),
    mtls_auto_generate: bool = typer.Option(
        True,
        "--mtls-auto-generate/--mtls-no-auto-generate",
        envvar="MODELBRIDGE_MTLS_AUTO_GENERATE",
        help="Automatically generate CA and server certificates (default: enabled).",
    ),
    mtls_cert_store: Path | None = typer.Option(  # noqa: B008
        None,
        "--mtls-cert-store",
        envvar="MODELBRIDGE_MTLS_CERT_STORE",
        help="Directory to store TLS certificates (default: ~/.modelbridge/tls).",
    ),
    mtls_ca_cert: Path | None = typer.Option(  # noqa: B008
        None,
        "--mtls-ca-cert",
        envvar="MODELBRIDGE_MTLS_CA_CERT",
        help="Path to CA certificate for mTLS (required if not auto-generating).",
    ),
    mtls_server_cert: Path | None = typer.Option(  # noqa: B008
        None,
        "--mtls-server-cert",
        envvar="MODELBRIDGE_MTLS_SERVER_CERT",
        help="Path to server certificate for mTLS (required if not auto-generating).",
    ),
    mtls_server_key: Path | None = typer.Option(  # noqa: B008
        None,
        "--mtls-server-key",
        envvar="MODELBRIDGE_MTLS_SERVER_KEY",
        help="Path to server private key for mTLS (required if not auto-generating).",
    ),
    # TOTP 2FA settings
    totp: bool = typer.Option(
        False,
        "--totp/--no-totp",
        envvar="MODELBRIDGE_TOTP",
        help="Enable TOTP 2FA for remote API access (default: disabled).",
    ),
    totp_secret: list[str] = typer.Option(  # noqa: B008
        [],
        "--totp-secret",
        envvar="MODELBRIDGE_TOTP_SECRET",
        help="TOTP secret (base32) for a principal. Format: 'principal_id=base32_secret'. Can be specified multiple times.",
    ),
) -> None:
    """Serve the local API (and dashboard) until interrupted."""
    from modelbridge.cli import LocalAPIServer, LocalDashboard

    # Build mTLS configuration
    mtls_config = MTLSConfig(
        enabled=mtls,
        require_client_cert=mtls_require_client_cert,
        ca_cert_path=mtls_ca_cert,
        server_cert_path=mtls_server_cert,
        server_key_path=mtls_server_key,
        cert_store_path=mtls_cert_store,
        auto_generate=mtls_auto_generate,
        host=host,
    )

    # Parse TOTP secrets: list of 'principal_id=base32_secret'
    totp_secrets: dict[str, str] = {}
    for entry in totp_secret:
        if "=" not in entry:
            _fail(
                f"invalid --totp-secret format: {entry!r} (expected 'principal_id=base32_secret')"
            )
        principal_id, secret = entry.split("=", 1)
        if not principal_id or not secret:
            _fail(f"invalid --totp-secret: empty principal_id or secret in {entry!r}")
        totp_secrets[principal_id] = secret

    api_kwargs: dict[str, Any] = {
        "host": host,
        "port": port,
        "allow_remote": allow_remote,
        "production_mode": production_mode and not allow_insecure_fallback,
        "audit_retention_days": audit_retention_days,
        "token_rotation_interval_seconds": token_rotation_interval_seconds,
        "token_grace_period_seconds": token_grace_period_seconds,
        "require_request_signing": require_request_signing,
        "signing_secret": signing_secret,
        "mtls_config": mtls_config,
        "totp_enabled": totp,
        "totp_secrets": totp_secrets,
    }
    if api_token is not None:
        api_kwargs["auth_token"] = api_token

    # Detect an existing valid ModelBridge instance; refuse to start a duplicate.
    if _is_stale_pid_file():
        _cleanup_stale_pid_file()
    pid = _read_pid_file()
    if pid is not None and _process_alive(pid) and _is_modelbridge_process(pid):
        _fail(
            f"a ModelBridge instance is already running (PID {pid}); refusing to start a duplicate"
        )

    api = LocalAPIServer(**api_kwargs)
    dashboard: LocalDashboard | None = None
    api_started = False
    try:
        try:
            api.start()
            api_started = True
            if not no_dashboard:
                dashboard = LocalDashboard(
                    host=DASHBOARD_HOST,
                    port=dashboard_port,
                    api_server=api,
                )
                dashboard.start()
        except (OSError, ValueError) as exc:
            _fail(f"cannot start the local server: {exc}")

        _stop_handlers.clear()
        _reset_shutdown_event()
        _write_pid_file()
        _install_signal_handlers()
        if dashboard is not None:
            _stop_handlers.append(dashboard.stop)
        if api_started:
            _stop_handlers.append(api.stop)
        console.print(f"API: http://{host}:{api.port}  (Ctrl+C to stop)")
        if dashboard is not None:
            console.print(f"Dashboard: http://{DASHBOARD_HOST}:{dashboard.port}")
        _run_until_stopped("Server")
        _remove_pid_file_if_owned()
    finally:
        if dashboard is not None:
            dashboard.stop()
        if api_started:
            api.stop()


@app.command()
def kill(
    force: bool = typer.Option(
        False,
        "--force",
        "-F",
        help="Terminate immediately (SIGKILL) instead of a graceful halt.",
    ),
    signal_name: str = typer.Option(
        "TERM",
        "--signal",
        "-s",
        help="Signal to send to the running server (TERM, INT). Default TERM.",
    ),
) -> None:
    """Halt a running modelbridge serve/dashboard instance via its PID file."""
    from modelbridge.config.paths import resolve_paths

    pid_file = resolve_paths().pid_path
    if not pid_file.exists():
        _fail("no running modelbridge server found (no PID file)")
    try:
        pid = int(pid_file.read_text(encoding="utf-8").strip())
    except (ValueError, OSError) as exc:
        _fail(f"cannot read server PID file: {exc}")

    # Verify the process is actually a ModelBridge instance before acting.
    # A PID file alone does not prove a process is ModelBridge.
    if not _is_modelbridge_process(pid):
        if _process_alive(pid):
            _fail(
                f"PID {pid} is running but is not a ModelBridge process; "
                "refusing to signal an unrelated process"
            )
        _fail(f"no ModelBridge process with PID {pid}; PID file may be stale")

    try:
        sig_num = getattr(signal, "SIGKILL", None) if force else None
        if sig_num is None:
            sig_num = _signal_by_name(signal_name)
    except ValueError as exc:
        _fail(str(exc))

    sig_name = next(
        (
            name
            for name in ("SIGTERM", "SIGINT", "SIGKILL", "SIGHUP")
            if hasattr(signal, name) and getattr(signal, name) == sig_num
        ),
        str(sig_num),
    )

    try:
        os.kill(pid, sig_num)
    except ProcessLookupError:
        with contextlib.suppress(OSError):
            pid_file.unlink(missing_ok=True)
        _fail(f"no process with PID {pid} is running")
    except PermissionError as exc:
        _fail(f"cannot signal PID {pid}: {exc}")
    except OSError as exc:
        _fail(f"cannot halt PID {pid}: {exc}")

    # Wait for the process to go down, then reap any orphaned PID file.
    # Only remove it once the process is confirmed dead so a graceful
    # shutdown still in progress isn't orphaned.
    # On Windows, graceful shutdown via SIGINT can take several seconds,
    # so we wait up to ~30 seconds before giving up on PID file cleanup.
    for _ in range(300):  # up to ~30 seconds
        if not _process_alive(pid):
            break
        time.sleep(0.1)
    if not _process_alive(pid):
        with contextlib.suppress(OSError):
            pid_file.unlink(missing_ok=True)
        console.print(f"Halted PID {pid} ({sig_name}).")
    else:
        console.print(f"Sent {sig_name} to PID {pid}; it may still be shutting down.")

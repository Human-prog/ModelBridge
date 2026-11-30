"""Server lifecycle commands (serve, dashboard, kill)."""

from __future__ import annotations

import contextlib
import os
import signal
import time
from typing import Any

import typer

from modelbridge.cli.shared import (
    API_DEFAULT_HOST,
    API_DEFAULT_PORT,
    DASHBOARD_HOST,
    DASHBOARD_PORT,
    _fail,
    _install_signal_handlers,
    _process_alive,
    _remove_pid_file,
    _reset_shutdown_event,
    _run_until_stopped,
    _signal_by_name,
    _stop_handlers,
    _write_pid_file,
    app,
    console,
)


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
    _remove_pid_file()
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
) -> None:
    """Serve the local API (and dashboard) until interrupted."""
    from modelbridge.cli import LocalAPIServer, LocalDashboard

    api_kwargs: dict[str, Any] = {
        "host": host,
        "port": port,
        "allow_remote": allow_remote,
    }
    if api_token is not None:
        api_kwargs["auth_token"] = api_token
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
        _remove_pid_file()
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
    for _ in range(50):  # up to ~5 seconds
        if not _process_alive(pid):
            break
        time.sleep(0.1)
    if not _process_alive(pid):
        with contextlib.suppress(OSError):
            pid_file.unlink(missing_ok=True)
        console.print(f"Halted PID {pid} ({sig_name}).")
    else:
        console.print(f"Sent {sig_name} to PID {pid}; it may still be shutting down.")

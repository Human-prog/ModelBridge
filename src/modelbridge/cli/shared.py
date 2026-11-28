"""Shared constants and helpers for the CLI package (breaks circular imports)."""

from __future__ import annotations

import contextlib
import os
import signal
import threading
from collections.abc import Callable
from pathlib import Path
from typing import NoReturn, cast

import typer
from rich.console import Console

from modelbridge.api.server import DEFAULT_HOST as API_DEFAULT_HOST
from modelbridge.api.server import DEFAULT_PORT as API_DEFAULT_PORT
from modelbridge.config.paths import resolve_paths
from modelbridge.dashboard import DASHBOARD_HOST, DASHBOARD_PORT

app = typer.Typer(
    name="modelbridge",
    help=(
        "Local-first model provider connection and switching for AI development tools. "
        "Phase 3 adds saved connection profiles, audit-log history and recorded-backup "
        "restore on top of the Phase 2 audited configuration transactions."
        "Run 'modelbridge status' for the verified state of this build."
    ),
    no_args_is_help=False,
    add_completion=False,
    invoke_without_command=True,
)

__all__ = [
    "API_DEFAULT_HOST",
    "API_DEFAULT_PORT",
    "DASHBOARD_HOST",
    "DASHBOARD_PORT",
    "_fail",
    "_install_signal_handlers",
    "_process_alive",
    "_remove_pid_file",
    "_reset_shutdown_event",
    "_run_until_stopped",
    "_signal_by_name",
    "_stop_handlers",
    "_write_pid_file",
    "app",
    "console",
]

console = Console()


def _fail(message: str, *, code: int = 1) -> NoReturn:
    console.print(f"[red]Error:[/red] {message}")
    raise typer.Exit(code=code)


# Shared shutdown state for long-running subcommands (serve / dashboard).
# SIGINT / SIGTERM set this event; each subcommand registers its own stop
# callable so a single signal halts everything it started.
_shutdown_event: threading.Event = threading.Event()
_stop_handlers: list[Callable[[], None]] = []
_pid_path: Path | None = None


def _reset_shutdown_event() -> threading.Event:
    """Reset shared shutdown state for a newly started server process."""
    global _shutdown_event
    _shutdown_event = threading.Event()
    return _shutdown_event


def _write_pid_file() -> None:
    """Record this process's PID so another ``modelbridge`` can halt it."""
    global _pid_path
    _pid_path = resolve_paths().pid_path
    _pid_path.parent.mkdir(parents=True, exist_ok=True)
    _pid_path.write_text(str(os.getpid()), encoding="utf-8")


def _remove_pid_file() -> None:
    """Drop the PID file once this process has stopped serving."""
    global _pid_path
    if _pid_path is not None:
        with contextlib.suppress(OSError):
            _pid_path.unlink(missing_ok=True)
        _pid_path = None


def _install_signal_handlers() -> None:
    """Install SIGINT/SIGTERM handlers that trigger a graceful halt."""

    def _halt(_signum: int, _frame: object | None) -> None:
        _shutdown_event.set()
        for stop in list(_stop_handlers):
            with contextlib.suppress(Exception):
                stop()

    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(OSError, ValueError):
            signal.signal(sig, _halt)


def _run_until_stopped(label: str) -> None:
    """Block until a halt signal arrives, then report it content-free."""
    try:
        _shutdown_event.wait()
    except KeyboardInterrupt:  # pragma: no cover - handled by signal handler
        pass
    finally:
        console.print(f"\n[dim]{label} halted.[/dim]")


def _signal_by_name(name: str) -> int:
    """Convert a signal name (e.g. 'SIGTERM') to its signal number."""
    try:
        return cast(int, getattr(signal, name.upper()))
    except AttributeError as exc:
        raise ValueError(f"unknown signal {name!r}") from exc


def _process_alive(pid: int) -> bool:
    """Check if a process with the given PID is alive."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # Process exists but we can't signal it.
        return True
    except OSError:
        return False
    return True

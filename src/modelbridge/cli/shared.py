"""Shared constants and helpers for the CLI package (breaks circular imports)."""

from __future__ import annotations

import contextlib
import ctypes
import os
import signal
import sys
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
    "_cleanup_stale_pid_file",
    "_fail",
    "_install_signal_handlers",
    "_is_modelbridge_process",
    "_is_stale_pid_file",
    "_process_alive",
    "_read_pid_file",
    "_remove_pid_file",
    "_remove_pid_file_if_owned",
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
    """Convert a signal name (e.g. 'SIGTERM') to its signal number.

    On Windows, SIGTERM does not exist; TERM is mapped to SIGINT (Ctrl+C)
    which is the Windows equivalent for graceful termination.
    """
    try:
        return cast(int, getattr(signal, name.upper()))
    except AttributeError:
        if sys.platform == "win32" and name.upper() == "TERM":
            return cast(int, signal.SIGINT)
        raise ValueError(f"unknown signal {name!r}") from None


def _process_alive(pid: int) -> bool:
    """Check if a process with the given PID is alive.

    On Windows, os.kill(pid, 0) is unreliable for detecting processes
    that are mid-termination (it can report True after CTRL+C has been
    sent but before the process has fully exited). Use OpenProcess +
    GetExitCodeProcess instead, which correctly reports STILL_ACTIVE
    only while the process is actually running.
    """
    if sys.platform == "win32":
        kernel32 = ctypes.windll.kernel32
        PROCESS_QUERY_INFORMATION = 0x0400
        STILL_ACTIVE = 259
        h = kernel32.OpenProcess(PROCESS_QUERY_INFORMATION, False, pid)
        if h == 0:
            err = kernel32.GetLastError()
            # ERROR_INVALID_PARAMETER: PID does not exist at all
            if err == 87:
                return False
            # ERROR_ACCESS_DENIED: process exists but we can't open it
            if err == 5:
                return True
            return False
        try:
            exit_code = ctypes.c_ulong()
            if kernel32.GetExitCodeProcess(h, ctypes.byref(exit_code)) == 0:
                return True  # cannot query; assume alive
            return exit_code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(h)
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


def _is_modelbridge_process(pid: int) -> bool:
    """Return True if the process with the given PID is a ModelBridge instance.

    A PID file alone does not prove a process is ModelBridge; we verify by
    inspecting the process command line when psutil is available. Without
    psutil we cannot inspect the command line, so we err on the side of
    treating any live process as potentially ModelBridge to avoid starting a
    duplicate server on the same ports.
    """
    try:
        import psutil
    except ImportError:
        return _process_alive(pid)
    try:
        proc = psutil.Process(pid)
        cmdline = proc.cmdline()
        return any("modelbridge" in arg.lower() for arg in cmdline)
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return False


def _read_pid_file() -> int | None:
    """Read the PID from the pid file, returning None if missing or invalid."""
    try:
        pid_path = resolve_paths().pid_path
        if not pid_path.exists():
            return None
        content = pid_path.read_text(encoding="utf-8").strip()
        if not content:
            return None
        return int(content)
    except (ValueError, OSError):
        return None


def _is_stale_pid_file() -> bool:
    """Return True if the pid file exists but references a dead or non-ModelBridge process."""
    pid = _read_pid_file()
    if pid is None:
        return False
    if not _process_alive(pid):
        return True
    if not _is_modelbridge_process(pid):
        return True
    return False


def _cleanup_stale_pid_file() -> None:
    """Remove a stale pid file left by a crashed previous run."""
    try:
        pid_path = resolve_paths().pid_path
        if pid_path.exists():
            pid_path.unlink()
            console.print(f"[dim]Removed stale PID file: {pid_path}[/dim]")
    except OSError:
        pass


def _remove_pid_file_if_owned() -> None:
    """Remove the pid file only if the current process owns it.

    The PID file is removed only when the PID recorded in the file matches
    the current process's PID, ensuring we never delete a file written by a
    different (possibly unrelated) process.
    """
    try:
        pid_path = resolve_paths().pid_path
        if not pid_path.exists():
            return
        pid = _read_pid_file()
        if pid is not None and pid == os.getpid():
            pid_path.unlink()
            console.print(f"[dim]Removed PID file owned by this process: {pid_path}[/dim]")
    except OSError:
        pass

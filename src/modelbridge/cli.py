"""ModelBridge command-line interface.

Phase 3 surface:

* ``status`` - verified build state, paths, registered adapters;
* ``providers list`` / ``providers inspect ID`` - adapter card and live health;
* ``models list --provider ID`` - models exactly as the provider reports them;
* ``platforms list`` / ``platforms inspect ID`` - detection, capability card
  and configuration summary;
* ``compatibility check`` - full provider/model/platform assessment;
* ``profile create/list/show/remove/seed/active`` - the saved connection
  profiles and which one the current configuration matches;
* ``switch`` - the audited configuration transaction (preview, approval,
  backup, apply, validate, verify, rollback) with ``--dry-run``, addressed by
  ``--profile NAME`` or by ``--provider``/``--model``;
* ``history`` - recent operations from the redacted audit log;
* ``rollback`` - restore a recorded backup through the same transaction
  discipline (integrity check, safety backup, validation, audit).

Commands are never stubbed out to look complete; anything not implemented in
this build is absent from the command list (see ``docs/ROADMAP.md``).
"""

from __future__ import annotations

import contextlib
import os
import platform as platform_module
import signal
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import NoReturn

import typer
from pydantic import ValidationError
from rich.align import Align
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from modelbridge import __version__
from modelbridge.api.server import DEFAULT_HOST as API_DEFAULT_HOST
from modelbridge.api.server import DEFAULT_PORT as API_DEFAULT_PORT
from modelbridge.api.server import LocalAPIServer
from modelbridge.config.paths import resolve_paths
from modelbridge.contracts import (
    compatibility_v1,
    model_v1,
    operation_v1,
    platform_v1,
    profile_v1,
    provider_v1,
)
from modelbridge.contracts.compatibility_v1 import (
    CompatibilityAssessment,
    CompatibilityStatus,
)
from modelbridge.contracts.operation_v1 import (
    BackupReference,
    ConfigurationPlan,
    OperationOutcome,
    ValidationResult,
)
from modelbridge.contracts.platform_v1 import PlatformInspection
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.contracts.provider_v1 import (
    CapabilityState,
    EndpointConfig,
    HealthStatus,
    ModelCapabilities,
    ModelCapability,
)
from modelbridge.core.compatibility import evaluate_compatibility
from modelbridge.core.errors import (
    DuplicateProfileError,
    ModelBridgeError,
    ModelRegistryError,
    ProfileStoreError,
    UnknownAdapterError,
    UnknownModelError,
    UnknownProfileError,
)
from modelbridge.core.models import ModelRegistry
from modelbridge.core.profiles import ProfileStore
from modelbridge.core.registry import create_platform_registry, create_provider_registry
from modelbridge.core.transactions import (
    ConfigurationTransactionEngine,
    RestoreOutcome,
    RestorePreview,
    SwitchOutcome,
)
from modelbridge.dashboard import DASHBOARD_HOST, DASHBOARD_PORT, LocalDashboard
from modelbridge.logging.audit import AuditExtension
from modelbridge.logging.diagnostics import DiagnosticsExporter
from modelbridge.observability.debug_tracer import (
    DEBUG_ACTIONS,
    DEBUG_PIPELINE,
)
from modelbridge.platforms.base import PlatformAdapter
from modelbridge.providers.base import ProviderAdapter
from modelbridge.security.audit import AuditEvent, AuditLog
from modelbridge.security.redaction import redact_exception
from modelbridge.security.securecore import get_securecore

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

providers_app = typer.Typer(help="Inspect model provider adapters.", no_args_is_help=True)
platforms_app = typer.Typer(help="Inspect destination platform adapters.", no_args_is_help=True)
models_app = typer.Typer(help="Discover models offered by a provider.", no_args_is_help=True)
compatibility_app = typer.Typer(
    help="Evaluate provider/model/platform compatibility.", no_args_is_help=True
)
profile_app = typer.Typer(help="Save and inspect named connection profiles.", no_args_is_help=True)
app.add_typer(providers_app, name="providers")
app.add_typer(platforms_app, name="platforms")
app.add_typer(models_app, name="models")
app.add_typer(compatibility_app, name="compatibility")
app.add_typer(profile_app, name="profile")

console = Console()

# Shared shutdown state for long-running subcommands (serve / dashboard).
# SIGINT / SIGTERM set this event; each subcommand registers its own stop
# callable so a single signal halts everything it started.
_shutdown_event: threading.Event = threading.Event()
_stop_handlers: list[Callable[[], None]] = []
_pid_path: Path | None = None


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


_PROCEEDABLE_STATUSES = frozenset(
    {CompatibilityStatus.VERIFIED_COMPATIBLE, CompatibilityStatus.COMPATIBLE_WITH_LIMITATIONS}
)

_STATUS_COLORS: dict[CompatibilityStatus, str] = {
    CompatibilityStatus.VERIFIED_COMPATIBLE: "green",
    CompatibilityStatus.COMPATIBLE_WITH_LIMITATIONS: "yellow",
    CompatibilityStatus.UNSUPPORTED: "red",
    CompatibilityStatus.UNKNOWN_UNTESTED: "yellow",
    CompatibilityStatus.TEMPORARILY_UNAVAILABLE: "yellow",
    CompatibilityStatus.MISCONFIGURED: "red",
}

_OUTCOME_COLORS: dict[OperationOutcome, str] = {
    OperationOutcome.SUCCESS: "green",
    OperationOutcome.DRY_RUN: "cyan",
    OperationOutcome.FAILURE: "red",
    OperationOutcome.CANCELLED: "yellow",
    OperationOutcome.REFUSED: "yellow",
}

_HEALTH_COLORS: dict[HealthStatus, str] = {
    HealthStatus.REACHABLE: "green",
    HealthStatus.UNREACHABLE: "red",
    HealthStatus.TIMEOUT: "red",
    HealthStatus.AUTH_FAILED: "red",
    HealthStatus.MISCONFIGURED: "red",
    HealthStatus.UNKNOWN: "yellow",
}

_REQUIRE_OPTION = typer.Option(
    [],
    "--require",
    help="Require a model capability (repeatable): streaming, tool_calling, "
    "structured_output, vision.",
)
"""Module-level option singleton (ruff B008: no function calls in defaults)."""

_PROVIDER_OPTION = typer.Option(
    [],
    "--provider",
    help="Provider adapter id (repeatable). Defaults to every registered provider.",
)
"""Module-level option singleton for repeatable ``--provider`` selections."""


def _fail(message: str, *, code: int = 1) -> NoReturn:
    console.print(f"[red]Error:[/red] {message}")
    raise typer.Exit(code=code)


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"modelbridge {__version__}")
        raise typer.Exit()


def _diag_callback(value: bool) -> None:
    if value:
        _print_diagnostics()
        raise typer.Exit()


def _debug_callback(value: bool) -> None:
    if value:
        os.environ["MODELBRIDGE_DEBUG_ACTIONS"] = "1"
        os.environ["MODELBRIDGE_DEBUG_PIPELINE"] = "1"


@app.callback()
def root(
    ctx: typer.Context,
    version: bool = typer.Option(
        False,
        "--version",
        callback=_version_callback,
        is_eager=True,
        help="Show the version and exit.",
    ),
    debug: bool = typer.Option(
        False,
        "--debug",
        callback=_debug_callback,
        is_eager=True,
        help="Enable content-free debug tracing (MODELBRIDGE_DEBUG_ACTIONS=1 MODELBRIDGE_DEBUG_PIPELINE=1).",
    ),
    diag: bool = typer.Option(
        False,
        "--diag",
        callback=_diag_callback,
        is_eager=True,
        help="Print content-free diagnostics JSON and exit.",
    ),
) -> None:
    """ModelBridge: connect and switch models across supported development platforms."""
    if ctx.invoked_subcommand is None:
        _print_start_screen()
        raise typer.Exit(code=0)


def _print_start_screen() -> None:
    """Claude Code-style start screen shown when no command is given."""
    provider_registry = create_provider_registry()
    platform_registry = create_platform_registry()

    console.print()
    console.print(
        Panel(
            Align.center(
                Text.assemble(
                    ("ModelBridge ", "bold magenta"),
                    (f"v{__version__}", "bold cyan"),
                )
            ),
            subtitle=Text(
                "Local-first model provider connection and switching",
                style="dim",
                justify="center",
            ),
            border_style="magenta",
            padding=(1, 4),
        )
    )
    console.print()

    # status line
    console.print(
        f"[dim]Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro} "
        f"on {platform_module.system()}[/dim]  •  "
        f"[bold]{len(provider_registry)} provider(s)[/bold]  •  "
        f"[bold]{len(platform_registry)} platform(s)[/bold]"
    )
    console.print()

    # quick commands
    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_column("Command", style="bold cyan", no_wrap=True)
    table.add_column("What it does")
    for cmd, desc in [
        ("status", "Verified build state, paths, registered adapters"),
        ("providers list", "List model provider adapters and health"),
        ("platforms list", "List destination platform adapters"),
        ("models list --provider ID", "Discover models from a provider"),
        ("serve", "Start the local API + dashboard"),
        ("profile list", "Show saved connection profiles"),
        ("history", "Recent operations from the redacted audit log"),
    ]:
        table.add_row(cmd, desc)
    console.print(table)
    console.print()

    console.print(
        "[dim]Usage: modelbridge <command> [options]  "
        "Run 'modelbridge --help' for full help.[/dim]"
    )
    console.print()


@app.command()
def status() -> None:
    """Show version, contract schemas, application paths and registered adapters."""
    paths = resolve_paths()
    provider_registry = create_provider_registry()
    platform_registry = create_platform_registry()

    console.print(f"[bold]ModelBridge[/bold] {__version__}")
    console.print(
        f"Runtime: Python {sys.version_info.major}.{sys.version_info.minor}."
        f"{sys.version_info.micro} on {platform_module.system()} "
        f"({platform_module.release()})"
    )
    console.print(
        "Contract schemas: "
        f"provider={provider_v1.SCHEMA_VERSION} "
        f"platform={platform_v1.SCHEMA_VERSION} "
        f"profile={profile_v1.SCHEMA_VERSION} "
        f"model={model_v1.SCHEMA_VERSION} "
        f"operation={operation_v1.SCHEMA_VERSION} "
        f"compatibility={compatibility_v1.SCHEMA_VERSION}"
    )
    _print_path("Config directory", paths.config_dir)
    _print_path("Data directory", paths.data_dir)
    _print_path("Cache directory", paths.cache_dir)
    console.print(
        f"Adapters registered: {len(provider_registry)} provider(s) "
        f"({', '.join(provider_registry.keys()) or 'none'}), "
        f"{len(platform_registry)} platform(s) "
        f"({', '.join(platform_registry.keys()) or 'none'})"
    )
    console.print(
        "Capabilities: provider discovery and model listing (ollama, "
        "openai-compatible); platform detection, compatibility checks and "
        "configuration transactions with preview/backup/rollback/redacted audit "
        "(opencode, openclaw); saved connection profiles, audit-log history and "
        "recorded-backup restore (Phase 3); durable model discovery registry "
        "(Phase 4); loopback-first OpenAI-compatible endpoints with "
        "credential-required remote policy (Phase 5); OpenClaw switches through "
        "the documented 'openclaw config patch' validated write (Phase 6); "
        "local API and dashboard ('serve'); routing, permissions, persistence "
        "and workflow automation (Phases 9-20); optional AEGISFORGE-X "
        "profile encryption with the 'crypto' extra."
    )


@app.command()
def dashboard(
    host: str = typer.Option(
        DASHBOARD_HOST,
        "--host",
        envvar="MODELBRIDGE_DASHBOARD_HOST",
        help="Bind address. Loopback unless --allow-remote is set.",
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
    allow_remote: bool = typer.Option(
        False,
        "--allow-remote",
        envvar="MODELBRIDGE_ALLOW_REMOTE",
        help="Allow a non-loopback bind. The dashboard has no authentication.",
    ),
) -> None:
    """Serve only the local dashboard on top of an already-running API."""
    dashboard = LocalDashboard(host=host, port=port, allow_remote=allow_remote)
    try:
        dashboard.start()
    except (OSError, ValueError) as exc:
        _fail(f"cannot start the dashboard: {exc}")
    _write_pid_file()
    _stop_handlers.clear()
    global _shutdown_event
    _shutdown_event = threading.Event()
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
            "Allow a non-loopback bind. The API and dashboard have no "
            "authentication; expose them only behind a trusted boundary."
        ),
    ),
) -> None:
    """Serve the local API (and dashboard) until interrupted."""
    api = LocalAPIServer(host=host, port=port, allow_remote=allow_remote)
    dashboard: LocalDashboard | None = None
    api_started = False
    try:
        try:
            api.start()
            api_started = True
            if not no_dashboard:
                dashboard = LocalDashboard(
                    host=host,
                    port=dashboard_port,
                    api_server=api,
                    allow_remote=allow_remote,
                )
                dashboard.start()
        except (OSError, ValueError) as exc:
            _fail(f"cannot start the local server: {exc}")

        _stop_handlers.clear()
        global _shutdown_event
        _shutdown_event = threading.Event()
        _write_pid_file()
        _install_signal_handlers()
        if dashboard is not None:
            _stop_handlers.append(dashboard.stop)
        if api_started:
            _stop_handlers.append(api.stop)
        console.print(f"API: http://{host}:{api.port}  (Ctrl+C to stop)")
        if dashboard is not None:
            console.print(f"Dashboard: http://{host}:{dashboard.port}")
        _run_until_stopped("Server")
        _remove_pid_file()
    finally:
        if dashboard is not None:
            dashboard.stop()
        if api_started:
            api.stop()


def _process_alive(pid: int) -> bool:
    """Return True if a process with ``pid`` still exists.

    Cross-platform: on Windows a dead/invalid pid raises OSError instead of
    ProcessLookupError, so both are treated as gone.
    """
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, OSError):
        return False
    return True


def _signal_by_name(name: str) -> int:
    """Resolve a signal name to its number, case-insensitive."""
    target = "SIG" + name.upper()
    for attr in ("SIGTERM", "SIGINT", "SIGKILL", "SIGHUP"):
        if attr == target and hasattr(signal, attr):
            return getattr(signal, attr)
    raise ValueError(f"unsupported signal: {name!r}")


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
        (name for name in ("SIGTERM", "SIGINT", "SIGKILL", "SIGHUP")
         if hasattr(signal, name) and getattr(signal, name) == sig_num),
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


def _print_path(label: str, path: Path) -> None:
    suffix = "" if path.exists() else "  (not created yet)"
    console.print(f"{label}: {path}{suffix}")


def _endpoint_from_option(endpoint: str | None) -> EndpointConfig | None:
    if endpoint is None:
        return None
    try:
        return EndpointConfig(base_url=endpoint)
    except ValidationError as exc:
        _fail(f"invalid --endpoint value: {redact_exception(exc)}")


def _load_provider(provider_id: str, endpoint: EndpointConfig | None) -> ProviderAdapter:
    registry = create_provider_registry(endpoint_override=endpoint)
    try:
        return registry.get(provider_id)
    except UnknownAdapterError as exc:
        _fail(str(exc))


def _load_platform(platform_id: str) -> PlatformAdapter:
    registry = create_platform_registry()
    try:
        return registry.get(platform_id)
    except UnknownAdapterError as exc:
        _fail(str(exc))


def _profile_store() -> ProfileStore:
    return ProfileStore(resolve_paths().profiles_path)


def _render_profile_detail(profile: ConnectionProfile) -> None:
    table = Table("Field", "Value", show_header=False)
    table.add_row("Name", profile.name)
    table.add_row("Profile ID", profile.profile_id)
    table.add_row("Provider", profile.provider_id)
    table.add_row("Model", profile.model_id)
    table.add_row("Platform", profile.platform_id)
    table.add_row(
        "Endpoint", profile.endpoint.base_url if profile.endpoint else "(provider default)"
    )
    if profile.endpoint is not None:
        table.add_row("Endpoint timeout", f"{profile.endpoint.timeout_seconds:g} s")
        table.add_row("Endpoint TLS verification", "yes" if profile.endpoint.tls_verify else "no")
    table.add_row("Credential reference", profile.credential_ref or "(not set)")
    table.add_row(
        "Required capabilities",
        ", ".join(sorted(capability.value for capability in profile.required_capabilities))
        or "(none)",
    )
    table.add_row("Created", profile.created_at.astimezone().strftime("%Y-%m-%d %H:%M:%S"))
    table.add_row("Updated", profile.updated_at.astimezone().strftime("%Y-%m-%d %H:%M:%S"))
    console.print(table)


def _resolve_profile_endpoint(profile: ConnectionProfile) -> ConnectionProfile:
    """Fill in the provider's default endpoint when the profile has none.

    Raises:
        ModelBridgeError: when the provider adapter is unknown or cannot be
            asked (callers treat that profile as unmatchable).
    """
    if profile.endpoint is not None:
        return profile
    registry = create_provider_registry()
    provider_adapter = registry.get(profile.provider_id)
    return profile.model_copy(update={"endpoint": provider_adapter.discover().endpoint})


@profile_app.command("create")
def profile_create(
    name: str = typer.Argument(help="Unique profile name, for example 'local-coder'."),
    provider: str = typer.Option(
        ..., "--provider", help="Provider adapter id, for example 'ollama'."
    ),
    model: str = typer.Option(..., "--model", help="Model id exactly as the provider reports it."),
    platform: str = typer.Option("opencode", "--platform", help="Platform adapter id."),
    endpoint: str | None = typer.Option(
        None, "--endpoint", help="Non-secret base URL override for the provider."
    ),
    credential_ref: str | None = typer.Option(
        None,
        "--credential-ref",
        help="Opaque reference to a stored credential (never the secret value).",
    ),
    require: list[str] = _REQUIRE_OPTION,
    force: bool = typer.Option(
        False, "--force", help="Replace an existing profile with the same name."
    ),
) -> None:
    """Save a named connection profile bound to a provider model and platform.

    The provider is asked for the model so a typo fails now instead of at the
    next switch.  The profile stores no secret material, only a
    ``credential_ref`` placeholder when one is given.
    """
    endpoint_config = _endpoint_from_option(endpoint)
    provider_adapter = _load_provider(provider, endpoint_config)
    _load_platform(platform)
    try:
        descriptor = provider_adapter.discover()
        provider_adapter.describe_model(model)
    except UnknownModelError as exc:
        _fail(
            f"{exc}; run 'modelbridge models list --provider {provider}' to list available models"
        )
    except ModelBridgeError as exc:
        _fail(redact_exception(exc))
    try:
        profile = ConnectionProfile(
            name=name,
            provider_id=provider,
            model_id=model,
            platform_id=platform,
            endpoint=endpoint_config if endpoint_config is not None else descriptor.endpoint,
            credential_ref=credential_ref,
            required_capabilities=_parse_required_capabilities(require),
        )
    except ValidationError as exc:
        _fail(f"invalid profile: {redact_exception(exc)}")
    store = _profile_store()
    try:
        saved = store.add(profile, overwrite=force)
    except (DuplicateProfileError, ProfileStoreError) as exc:
        _fail(str(exc))
    console.print(f"Profile [bold]{saved.name}[/bold] saved to {store.path}")
    _render_profile_detail(saved)


@profile_app.command("list")
def profile_list() -> None:
    """List saved connection profiles."""
    store = _profile_store()
    try:
        profiles = store.load()
    except ProfileStoreError as exc:
        _fail(str(exc))
    if not profiles:
        console.print(
            "No profiles are saved. Create one with 'modelbridge profile create "
            "--provider ... --model ...', or seed one per installed model with "
            "'modelbridge profile seed --provider ollama'."
        )
        return
    table = Table("Name", "Provider", "Model", "Platform", "Endpoint")
    for profile in profiles:
        endpoint = profile.endpoint.base_url if profile.endpoint else "(provider default)"
        table.add_row(
            profile.name, profile.provider_id, profile.model_id, profile.platform_id, endpoint
        )
    console.print(table)
    console.print(f"{len(profiles)} profile(s) saved at {store.path}")


@profile_app.command("show")
def profile_show(
    name: str = typer.Argument(help="Saved profile name."),
) -> None:
    """Show one saved profile in full."""
    store = _profile_store()
    try:
        profile = store.get(name)
    except (UnknownProfileError, ProfileStoreError) as exc:
        _fail(str(exc))
    _render_profile_detail(profile)


@profile_app.command("remove")
def profile_remove(
    name: str = typer.Argument(help="Saved profile name."),
    yes: bool = typer.Option(False, "--yes", help="Remove without the interactive prompt."),
) -> None:
    """Remove a saved profile (the platform configuration is not touched)."""
    store = _profile_store()
    try:
        profile = store.get(name)
    except (UnknownProfileError, ProfileStoreError) as exc:
        _fail(str(exc))
    if not yes:
        if not sys.stdin.isatty():
            _fail(
                "removal requires confirmation, but this session is not interactive; "
                "re-run with --yes to remove the profile (nothing was changed)"
            )
        if not typer.confirm(f"Remove profile {profile.name!r}?", default=False):
            console.print("Cancelled; nothing was changed.")
            raise typer.Exit(code=1)
    try:
        store.remove(name)
    except (UnknownProfileError, ProfileStoreError) as exc:
        _fail(str(exc))
    console.print(f"Profile {name!r} removed. The platform configuration was not changed.")


@profile_app.command("seed")
def profile_seed(
    provider: str = typer.Option(
        ..., "--provider", help="Provider adapter id to seed profiles from."
    ),
    platform: str = typer.Option(
        "opencode", "--platform", help="Platform adapter id for the new profiles."
    ),
    yes: bool = typer.Option(
        False, "--yes", help="Create the profiles without the interactive prompt."
    ),
) -> None:
    """Create one profile per installed model of a provider (idempotent)."""
    provider_adapter = _load_provider(provider, None)
    _load_platform(platform)
    try:
        descriptor = provider_adapter.discover()
        models = provider_adapter.list_models()
    except ModelBridgeError as exc:
        _fail(redact_exception(exc))
    if not models:
        console.print(f"Provider {provider!r} reports no models; nothing to seed.")
        return
    store = _profile_store()
    try:
        existing = {profile.name for profile in store.load()}
    except ProfileStoreError as exc:
        _fail(str(exc))
    to_create: list[ConnectionProfile] = []
    skipped: list[str] = []
    for model in models:
        name = f"{provider}/{model.model_id}"
        if len(name) > 128:
            skipped.append(f"{name}: name longer than 128 characters")
            continue
        if name in existing:
            skipped.append(f"{name}: already saved")
            continue
        to_create.append(
            ConnectionProfile(
                name=name,
                provider_id=provider,
                model_id=model.model_id,
                platform_id=platform,
                endpoint=descriptor.endpoint,
            )
        )
    if not to_create:
        console.print(f"Nothing to do: {len(models)} model(s) reported, all already have profiles.")
        for item in skipped:
            console.print(f"  [dim]skipped {item}[/dim]")
        return
    console.print(f"{len(to_create)} profile(s) to create:")
    for profile in to_create:
        console.print(f"  - {profile.name}")
    for item in skipped:
        console.print(f"  [dim]skipped {item}[/dim]")
    if not yes:
        if not sys.stdin.isatty():
            _fail(
                "approval is required, but this session is not interactive; re-run "
                "with --yes to create the profiles (nothing was changed)"
            )
        if not typer.confirm(f"Create {len(to_create)} profile(s)?", default=False):
            console.print("Cancelled; nothing was changed.")
            raise typer.Exit(code=1)
    saved: list[ConnectionProfile] = []
    try:
        for profile in to_create:
            saved.append(store.add(profile))
    except (DuplicateProfileError, ProfileStoreError) as exc:
        _fail(f"{exc} (profiles saved before the failure remain; re-run 'profile seed')")
    console.print(f"{len(saved)} profile(s) saved to {store.path}.")


@profile_app.command("active")
def profile_active(
    platform: str = typer.Option("opencode", "--platform", help="Platform adapter id."),
) -> None:
    """Report which saved profile matches the platform's current configuration.

    A profile matches when the platform would change nothing to apply it.  A
    configuration edited outside ModelBridge (hand-edited, or selecting another
    model) matches no profile and is reported as such - it is never shown as
    active.
    """
    platform_adapter = _load_platform(platform)
    store = _profile_store()
    try:
        profiles = [profile for profile in store.load() if profile.platform_id == platform]
    except ProfileStoreError as exc:
        _fail(str(exc))
    if not profiles:
        console.print(f"No saved profiles target platform {platform!r}; nothing to compare.")
        raise typer.Exit(code=1)
    try:
        summary = platform_adapter.inspect_configuration()
    except ModelBridgeError as exc:
        _fail(redact_exception(exc))
    matches: list[ConnectionProfile] = []
    problems: list[str] = []
    for profile in profiles:
        try:
            filled = _resolve_profile_endpoint(profile)
            plan = platform_adapter.plan_configuration(filled)
            validation = platform_adapter.validate_configuration(plan, filled)
        except ModelBridgeError as exc:
            problems.append(f"{profile.name}: {redact_exception(exc)}")
            continue
        if validation.ok and not plan.modifies_files:
            matches.append(profile)
    if len(matches) == 1:
        active = matches[0]
        console.print(
            f"[green]Active profile:[/green] [bold]{active.name}[/bold] "
            f"({active.provider_id}/{active.model_id} -> {active.platform_id})"
        )
        return
    if len(matches) > 1:
        names = ", ".join(profile.name for profile in matches)
        console.print(
            "[yellow]Ambiguous:[/yellow] several saved profiles match the current "
            f"configuration: {names}"
        )
        console.print("Remove or edit the duplicates so exactly one profile matches.")
        raise typer.Exit(code=1)
    console.print("[yellow]No saved profile matches the current configuration.[/yellow]")
    if summary is not None and summary.active_model_ref:
        console.print(f"The configuration currently selects: {summary.active_model_ref}")
    else:
        console.print("The platform did not report a current selection.")
    console.print(
        "The configuration may have been changed outside ModelBridge, or it selects "
        "a model that has no saved profile (run 'modelbridge profile list')."
    )
    for problem in problems:
        console.print(f"  [dim]- {problem}[/dim]")
    raise typer.Exit(code=1)


@providers_app.command("list")
def providers_list() -> None:
    """List registered provider adapters."""
    registry = create_provider_registry()
    if len(registry) == 0:
        console.print("No provider adapters are registered in this build.")
        return
    table = Table("ID", "Name", "Type", "Base URL")
    for adapter in registry:
        descriptor = adapter.discover()
        table.add_row(
            adapter.provider_id,
            adapter.display_name,
            adapter.provider_type.value,
            descriptor.endpoint.base_url,
        )
    console.print(table)


@providers_app.command("inspect")
def providers_inspect(
    provider_id: str = typer.Argument(help="Provider adapter id, for example 'ollama'."),
) -> None:
    """Show a provider's descriptor and run a live health check."""
    adapter = _load_provider(provider_id, None)
    try:
        descriptor = adapter.discover()
        health = adapter.health_check()
    except ModelBridgeError as exc:
        _fail(redact_exception(exc))
    table = Table("Field", "Value", show_header=False)
    table.add_row("ID", descriptor.provider_id)
    table.add_row("Name", descriptor.display_name)
    table.add_row("Type", descriptor.provider_type.value)
    table.add_row("Base URL", descriptor.endpoint.base_url)
    table.add_row("Timeout", f"{descriptor.endpoint.timeout_seconds:g} s")
    table.add_row("TLS verification", "yes" if descriptor.endpoint.tls_verify else "no")
    table.add_row("Credentials", "required" if descriptor.credential_required else "not required")
    table.add_row("Limitations", "; ".join(descriptor.limitations) or "(none)")
    console.print(table)
    color = _HEALTH_COLORS.get(health.status, "yellow")
    latency = f" ({health.latency_ms:.1f} ms)" if health.latency_ms is not None else ""
    console.print(f"Health: [{color}]{health.status.value}[/{color}]{latency}")
    if health.message:
        console.print(f"  {health.message}")


@models_app.command("list")
def models_list(
    provider: str = typer.Option(..., "--provider", help="Provider adapter id."),
    endpoint: str | None = typer.Option(
        None, "--endpoint", help="Non-secret base URL override for the provider."
    ),
    details: bool = typer.Option(False, "--details", help="Include extra metadata columns."),
) -> None:
    """List installed/available models exactly as the provider reports them."""
    adapter = _load_provider(provider, _endpoint_from_option(endpoint))
    try:
        models = adapter.list_models()
    except ModelBridgeError as exc:
        _fail(redact_exception(exc))
    if not models:
        console.print(f"[yellow]Provider {provider!r} reports no models.[/yellow]")
        return
    columns = ["Model ID", "Size", "Parameters", "Quantisation", "Tools", "Vision"]
    if details:
        columns.extend(["Family", "Context"])
    table = Table(*columns)
    for model in models:
        row = [
            model.model_id,
            _human_size(model.size_bytes),
            model.attributes.get("parameter_size", "-"),
            model.attributes.get("quantization_level", "-"),
            _capability_cell(model.capabilities, ModelCapability.TOOL_CALLING),
            _capability_cell(model.capabilities, ModelCapability.VISION),
        ]
        if details:
            row.extend(
                [
                    model.attributes.get("family", "-"),
                    model.attributes.get("context_length", "-"),
                ]
            )
        table.add_row(*row)
    console.print(table)
    console.print(f"{len(models)} model(s) reported by {provider!r}.")


@models_app.command("refresh")
def models_refresh(
    provider: list[str] = _PROVIDER_OPTION,
    endpoint: str | None = typer.Option(
        None, "--endpoint", help="Non-secret base URL override (requires exactly one --provider)."
    ),
) -> None:
    """Discover models from providers and merge them into the local registry."""
    paths = resolve_paths()
    endpoint_config = _endpoint_from_option(endpoint)
    if endpoint_config is not None and len(provider) != 1:
        _fail("--endpoint requires exactly one --provider (it overrides that provider's endpoint)")
    provider_registry = create_provider_registry(endpoint_override=endpoint_config)
    try:
        adapters: list[ProviderAdapter] = (
            [provider_registry.get(item) for item in provider]
            if provider
            else list(provider_registry)
        )
    except UnknownAdapterError as exc:
        _fail(str(exc))
    if not adapters:
        _fail("no provider adapters are registered in this build")
    store = ModelRegistry(paths.models_path)
    try:
        report = store.refresh(adapters)
    except ModelRegistryError as exc:
        _fail(redact_exception(exc))
    for result in report.results:
        if result.ok:
            console.print(
                f"{result.provider_id}: {len(result.added)} added, "
                f"{len(result.updated)} updated, {result.unchanged} unchanged, "
                f"{len(result.marked_stale)} marked stale"
            )
        else:
            console.print(f"[yellow]{result.provider_id}[/yellow]: refresh failed - {result.error}")
            console.print(
                "  recorded models were marked stale (kept, nothing deleted)"
                if result.marked_stale
                else "  no recorded models needed changing"
            )
    try:
        total = len(store.load())
    except ModelRegistryError as exc:
        _fail(redact_exception(exc))
    refreshed_at = report.refreshed_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    console.print(f"Registry: {total} model(s) at {store.path} (refreshed {refreshed_at})")
    if report.results and len(report.failed) == len(report.results):
        _fail("every provider failed to refresh; no live facts were recorded")


@models_app.command("stored")
def models_stored() -> None:
    """List the models recorded in the local discovery registry."""
    paths = resolve_paths()
    store = ModelRegistry(paths.models_path)
    try:
        records = store.load()
    except ModelRegistryError as exc:
        _fail(redact_exception(exc))
    if not records:
        console.print(
            "The model registry is empty. Run 'modelbridge models refresh' to discover models."
        )
        return
    table = Table(
        "Provider", "Model ID", "Size", "Parameters", "Tools", "Vision", "Last seen", "Status"
    )
    for record in records:
        status = "[yellow]stale[/yellow]" if record.stale else "[green]confirmed[/green]"
        table.add_row(
            record.provider_id,
            record.model_id,
            _human_size(record.size_bytes),
            record.attributes.get("parameter_size", "-"),
            _capability_cell(record.capabilities, ModelCapability.TOOL_CALLING),
            _capability_cell(record.capabilities, ModelCapability.VISION),
            record.last_seen_at.astimezone().strftime("%Y-%m-%d %H:%M"),
            status,
        )
    console.print(table)
    stale_count = sum(1 for record in records if record.stale)
    suffix = f", {stale_count} stale" if stale_count else ""
    console.print(f"{len(records)} recorded model(s){suffix}; registry: {store.path}")


@models_app.command("show")
def models_show(
    model_id: str = typer.Argument(
        ..., help="Model identifier exactly as the provider reports it."
    ),
    provider: str = typer.Option(..., "--provider", help="Provider adapter id."),
) -> None:
    """Show everything recorded about one discovered model."""
    paths = resolve_paths()
    store = ModelRegistry(paths.models_path)
    try:
        record = store.find(provider, model_id)
    except UnknownModelError:
        _fail(
            f"provider {provider!r} model {model_id!r} is not in the registry; run "
            "'modelbridge models refresh' to discover models, or 'modelbridge models "
            "stored' to list what is recorded"
        )
    except ModelRegistryError as exc:
        _fail(redact_exception(exc))
    detail = Table("Field", "Value", show_header=False)
    detail.add_row("Provider", record.provider_id)
    detail.add_row("Model ID", record.model_id)
    detail.add_row("Display name", record.display_name or "-")
    detail.add_row("Size", _human_size(record.size_bytes))
    detail.add_row("Digest", record.digest or "-")
    modified = (
        record.modified_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")
        if record.modified_at is not None
        else "-"
    )
    detail.add_row("Modified at", modified)
    detail.add_row("Source", record.source)
    detail.add_row("First seen", record.first_seen_at.astimezone().strftime("%Y-%m-%d %H:%M:%S"))
    detail.add_row("Last seen", record.last_seen_at.astimezone().strftime("%Y-%m-%d %H:%M:%S"))
    detail.add_row("Fingerprint", record.fingerprint)
    if record.stale:
        detail.add_row("Status", "[yellow]stale[/yellow]")
        detail.add_row("Stale reason", record.stale_reason or "-")
    else:
        detail.add_row("Status", "[green]confirmed by the latest refresh[/green]")
    console.print(detail)
    capabilities = Table("Capability", "State")
    state_colors = {"supported": "green", "unsupported": "red", "unknown": "yellow"}
    for capability in ModelCapability:
        state = record.capabilities.state_of(capability)
        color = state_colors[state.value]
        capabilities.add_row(capability.value, f"[{color}]{state.value}[/{color}]")
    console.print(capabilities)
    if record.attributes:
        attributes = Table("Attribute", "Value")
        for key in sorted(record.attributes):
            attributes.add_row(key, record.attributes[key])
        console.print(attributes)


@platforms_app.command("list")
def platforms_list() -> None:
    """List registered destination platform adapters."""
    registry = create_platform_registry()
    if len(registry) == 0:
        console.print("No platform adapters are registered in this build.")
        return
    table = Table("ID", "Name")
    for adapter in registry:
        table.add_row(adapter.platform_id, adapter.display_name)
    console.print(table)


@platforms_app.command("inspect")
def platforms_inspect(
    platform_id: str = typer.Argument("opencode", help="Platform adapter id."),
) -> None:
    """Show detection, the capability card and the configuration summary."""
    adapter = _load_platform(platform_id)
    try:
        inspection = PlatformInspection(
            detection=adapter.detect(),
            descriptor=adapter.describe(),
            configuration=adapter.inspect_configuration(),
        )
    except ModelBridgeError as exc:
        _fail(redact_exception(exc))
    detection = inspection.detection
    detection_color = "green" if detection.status.value == "detected" else "yellow"
    console.print(
        f"Detection: [{detection_color}]{detection.status.value}[/{detection_color}]"
        + (f"  (version {detection.version})" if detection.version else "")
    )
    for note in detection.notes:
        console.print(f"  [dim]- {note}[/dim]")
    descriptor = inspection.descriptor
    if descriptor is not None:
        table = Table("Field", "Value", show_header=False)
        table.add_row("ID", descriptor.platform_id)
        table.add_row("Name", descriptor.display_name)
        table.add_row("Configuration mechanism", descriptor.config_mechanism.value)
        table.add_row(
            "Accepted provider types",
            ", ".join(sorted(item.value for item in descriptor.accepted_provider_types))
            or "(none)",
        )
        table.add_row(
            "Required model capabilities",
            ", ".join(sorted(item.value for item in descriptor.required_model_capabilities))
            or "(none)",
        )
        features = ", ".join(
            f"{feature.value}={state.value}"
            for feature, state in sorted(
                descriptor.features.items(), key=lambda pair: pair[0].value
            )
        )
        table.add_row("Features", features or "(none)")
        table.add_row("Limitations", "; ".join(descriptor.limitations) or "(none)")
        console.print(table)
    summary = inspection.configuration
    if summary is not None:
        table = Table("Field", "Value", show_header=False)
        table.add_row("Mechanism", summary.mechanism.value)
        table.add_row("Primary path", summary.primary_path or "(none)")
        table.add_row("Exists", "yes" if summary.exists else "no")
        table.add_row("Readable", "yes" if summary.readable else "no")
        table.add_row("Writable", "yes" if summary.writable else "no")
        table.add_row(
            "Last modified",
            summary.last_modified.isoformat() if summary.last_modified else "(unknown)",
        )
        console.print(table)
        for note in summary.notes:
            console.print(f"  [dim]- {note}[/dim]")


@compatibility_app.command("check")
def compatibility_check(
    provider: str = typer.Option(..., "--provider", help="Provider adapter id."),
    model: str = typer.Option(..., "--model", help="Model id exactly as the provider reports it."),
    platform: str = typer.Option("opencode", "--platform", help="Platform adapter id."),
    endpoint: str | None = typer.Option(
        None, "--endpoint", help="Non-secret base URL override for the provider."
    ),
    require: list[str] = _REQUIRE_OPTION,
) -> None:
    """Assess whether a provider/model/platform combination can be connected."""
    endpoint_config = _endpoint_from_option(endpoint)
    provider_adapter = _load_provider(provider, endpoint_config)
    platform_adapter = _load_platform(platform)
    required_capabilities = _parse_required_capabilities(require)
    try:
        descriptor = provider_adapter.discover()
        health = provider_adapter.health_check()
        model_descriptor = provider_adapter.describe_model(model)
        platform_descriptor = platform_adapter.describe()
    except UnknownModelError as exc:
        _fail(str(exc))
    except ModelBridgeError as exc:
        _fail(redact_exception(exc))
    profile = ConnectionProfile(
        name=f"{provider}/{model} -> {platform}",
        provider_id=provider,
        model_id=model,
        platform_id=platform,
        endpoint=descriptor.endpoint,
        required_capabilities=required_capabilities,
    )
    assessment = evaluate_compatibility(
        provider=descriptor,
        model=model_descriptor,
        platform=platform_descriptor,
        profile=profile,
        health=health,
    )
    _render_assessment(assessment)
    if assessment.status not in _PROCEEDABLE_STATUSES:
        raise typer.Exit(code=1)


@app.command()
def switch(
    profile: str | None = typer.Option(
        None, "--profile", help="Name of a saved connection profile to switch to."
    ),
    provider: str | None = typer.Option(
        None, "--provider", help="Provider adapter id, for example 'ollama'."
    ),
    model: str | None = typer.Option(
        None,
        "--model",
        help="Model id exactly as the provider reports it, for example 'qwen2.5-coder:7b'.",
    ),
    platform: str = typer.Option(
        "opencode", "--platform", help="Platform adapter id (only with --provider/--model)."
    ),
    endpoint: str | None = typer.Option(
        None, "--endpoint", help="Non-secret base URL override (only with --provider/--model)."
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Preview and validate everything, then stop without writing."
    ),
    approve_all: bool = typer.Option(
        False, "--yes", help="Approve the change without the interactive prompt (for scripts)."
    ),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Print full diagnostics."),
) -> None:
    """Connect a saved profile or a provider model to a platform through an audited transaction.

    Address the target either with ``--profile NAME`` or with
    ``--provider``/``--model``.  Steps: detect, inspect, health/compatibility
    check, plan, validate, preview, approve, backup, apply, validate, verify.
    Any failure after a write rolls back to the backup; every outcome is
    recorded in the redacted audit log.
    """
    if profile is not None:
        if provider is not None or model is not None:
            _fail("use either --profile or --provider/--model, not both")
        if endpoint is not None:
            _fail(
                "--endpoint applies to ad-hoc switches; saved profiles carry their own "
                "endpoint (edit the profile with 'modelbridge profile create --force')"
            )
        store = _profile_store()
        try:
            connection_profile = store.get(profile)
        except (UnknownProfileError, ProfileStoreError) as exc:
            _fail(str(exc))
        provider_adapter = _load_provider(
            connection_profile.provider_id, connection_profile.endpoint
        )
        platform_adapter = _load_platform(connection_profile.platform_id)
        try:
            descriptor = provider_adapter.discover()
        except ModelBridgeError as exc:
            _fail(redact_exception(exc))
        if connection_profile.endpoint is None:
            connection_profile = connection_profile.model_copy(
                update={"endpoint": descriptor.endpoint}
            )
    else:
        if provider is None or model is None:
            _fail("provide --profile NAME, or both --provider and --model")
        endpoint_config = _endpoint_from_option(endpoint)
        provider_adapter = _load_provider(provider, endpoint_config)
        platform_adapter = _load_platform(platform)
        try:
            descriptor = provider_adapter.discover()
        except ModelBridgeError as exc:
            _fail(redact_exception(exc))
        connection_profile = ConnectionProfile(
            name=f"{provider}/{model} -> {platform}",
            provider_id=provider,
            model_id=model,
            platform_id=platform,
            endpoint=descriptor.endpoint,
        )
    paths = resolve_paths()
    engine = ConfigurationTransactionEngine(paths=paths, audit=AuditLog(paths.audit_log_path))
    preview_shown = False

    def approve(
        plan: ConfigurationPlan,
        validation: ValidationResult,
        assessment: CompatibilityAssessment,
    ) -> bool:
        nonlocal preview_shown
        preview_shown = True
        _render_plan_preview(plan, validation, assessment)
        if approve_all:
            console.print("Approval: granted via --yes")
            return True
        if not sys.stdin.isatty():
            console.print(
                "[yellow]Approval is required, but this session is not interactive. "
                "Re-run with --yes to approve non-interactively; nothing was changed.[/yellow]"
            )
            return False
        return typer.confirm("Apply this configuration change?", default=False)

    outcome = engine.switch(
        provider=provider_adapter,
        platform=platform_adapter,
        profile=connection_profile,
        approve=approve,
        dry_run=dry_run,
    )
    _render_switch_outcome(outcome, verbose=verbose, plan_already_shown=preview_shown)
    if outcome.result.outcome not in (OperationOutcome.SUCCESS, OperationOutcome.DRY_RUN):
        raise typer.Exit(code=1)


def _parse_required_capabilities(items: list[str]) -> frozenset[ModelCapability]:
    parsed: list[ModelCapability] = []
    for item in items:
        try:
            parsed.append(ModelCapability(item))
        except ValueError:
            known = ", ".join(capability.value for capability in ModelCapability)
            _fail(f"unknown capability {item!r}; known capabilities: {known}")
    return frozenset(parsed)


def _render_plan_preview(
    plan: ConfigurationPlan,
    validation: ValidationResult | None,
    assessment: CompatibilityAssessment | None,
) -> None:
    console.rule("Planned change")
    console.print(
        f"Platform: {plan.platform_id}   Provider: {plan.provider_id}   Model: {plan.model_id}"
    )
    if plan.affected_paths:
        console.print(f"Affected paths: {', '.join(plan.affected_paths)}")
    if plan.preview_lines:
        for line in plan.preview_lines:
            console.print(f"  - {line}")
    else:
        console.print("  (no file changes planned)")
    for note in plan.notes:
        console.print(f"  [dim]note: {note}[/dim]")
    if plan.is_destructive:
        console.print("[red]This plan is marked destructive.[/red]")
    if validation is not None and validation.warnings:
        for warning in validation.warnings:
            console.print(f"  [yellow]warning: {warning}[/yellow]")
    if assessment is not None:
        color = _STATUS_COLORS.get(assessment.status, "yellow")
        console.print(f"Compatibility: [{color}]{assessment.status.value}[/{color}]")


def _render_switch_outcome(
    outcome: SwitchOutcome, *, verbose: bool, plan_already_shown: bool
) -> None:
    result = outcome.result
    console.rule("Result")
    color = _OUTCOME_COLORS.get(result.outcome, "yellow")
    console.print(
        f"[{color}]{result.outcome.value.upper()}[/{color}] (phase reached: "
        f"{result.phase_reached.value})"
    )
    console.print(result.message)
    if outcome.plan is not None and not plan_already_shown:
        _render_plan_preview(outcome.plan, outcome.pre_validation, outcome.assessment)
    if outcome.assessment is not None and outcome.plan is None:
        color = _STATUS_COLORS.get(outcome.assessment.status, "yellow")
        console.print(f"Compatibility: [{color}]{outcome.assessment.status.value}[/{color}]")
    if outcome.verification is not None:
        state = "verified" if outcome.verification.verified else "failed"
        console.print(
            f"Verification: [bold]{state}[/bold] at depth {outcome.verification.depth.value}"
        )
        for check in outcome.verification.checks:
            mark = "[green]pass[/green]" if check.passed else "[red]fail[/red]"
            console.print(f"  {mark} {check.name}: {check.detail}")
    for backup in outcome.backups:
        console.print(f"Backup: {backup.backup_path}")
        console.print(f"  SHA-256: {backup.sha256}")
    if result.diagnostics and (verbose or result.outcome is not OperationOutcome.SUCCESS):
        console.print("Diagnostics:")
        for item in result.diagnostics:
            console.print(f"  [dim]- {item}[/dim]")
    if result.user_action_required:
        console.print("[red]User action required:[/red] read the message and diagnostics above.")


def _render_assessment(assessment: CompatibilityAssessment) -> None:
    color = _STATUS_COLORS.get(assessment.status, "yellow")
    console.print(
        f"Compatibility: [{color}]{assessment.status.value}[/{color}]  "
        f"(provider={assessment.provider_id}, model={assessment.model_id}, "
        f"platform={assessment.platform_id})"
    )
    if assessment.findings:
        table = Table("Code", "Effect", "Message")
        for finding in assessment.findings:
            effect_color = _STATUS_COLORS.get(finding.effect, "yellow")
            table.add_row(
                finding.code,
                f"[{effect_color}]{finding.effect.value}[/{effect_color}]",
                finding.message,
            )
        console.print(table)
    for limitation in assessment.limitations:
        console.print(f"  [dim]limitation: {limitation}[/dim]")


@app.command()
def history(
    limit: int = typer.Option(
        20, "--limit", min=1, max=1000, help="Show at most this many recent operations."
    ),
    verbose: bool = typer.Option(
        False, "--verbose", "-v", help="Also print the recorded diagnostics."
    ),
) -> None:
    """Show recent operations recorded in the redacted audit log."""
    paths = resolve_paths()
    audit = AuditLog(paths.audit_log_path)
    try:
        events, problems = audit.read_events()
    except OSError as exc:
        _fail(f"the audit log could not be read: {redact_exception(exc)}")
    if not events:
        suffix = f" ({len(problems)} unreadable record(s))" if problems else ""
        console.print(f"No operations are recorded yet in {audit.path}.{suffix}")
        return
    names: dict[str, str] = {}
    store = _profile_store()
    try:
        names = {profile.profile_id: profile.name for profile in store.load()}
    except ProfileStoreError as exc:
        console.print(
            f"[yellow]Note: profiles could not be read ({exc}); profile names are omitted.[/yellow]"
        )
    recent = list(reversed(events[-limit:]))
    table = Table("Time", "Operation", "Target", "Platform", "Outcome", "Depth", "Profile")
    for event in recent:
        color = _OUTCOME_COLORS.get(event.outcome, "yellow")
        table.add_row(
            event.timestamp.astimezone().strftime("%Y-%m-%d %H:%M:%S"),
            event.operation_type.value,
            f"{event.provider_id or '-'}/{event.model_id or '-'}",
            event.platform_id or "-",
            f"[{color}]{event.outcome.value}[/{color}]",
            event.verification_depth.value if event.verification_depth is not None else "-",
            _profile_cell(event, names),
        )
    console.print(table)
    console.print(f"{len(recent)} of {len(events)} record(s) shown; audit log: {audit.path}")
    if problems:
        console.print(
            f"[yellow]{len(problems)} record(s) could not be read:[/yellow] "
            + "; ".join(problems[:5])
        )
    if verbose:
        for event in recent:
            if not event.diagnostics:
                continue
            stamp = event.timestamp.astimezone().strftime("%Y-%m-%d %H:%M:%S")
            console.print(f"[dim]{stamp} {event.operation_id[:8]} ({event.message})[/dim]")
            for item in event.diagnostics:
                console.print(f"  [dim]- {item}[/dim]")


def _profile_cell(event: AuditEvent, names: dict[str, str]) -> str:
    if event.profile_id is None:
        return "-"
    # An id that is not in the store was either an ad-hoc switch or a profile
    # that has since been removed; both are reported without guessing which.
    return names.get(event.profile_id, "(not saved)")


@dataclass(frozen=True, slots=True)
class _RecordedBackup:
    """A backup reconstructed from one audit record."""

    reference: BackupReference
    platform_id: str
    provider_id: str | None
    model_id: str | None
    recorded_at: datetime


def _recorded_backups(events: list[AuditEvent]) -> tuple[list[_RecordedBackup], int]:
    """Backups recorded in the audit log, newest first; plus unusable count.

    Only records that carry the full integrity metadata (backup id, path,
    SHA-256, size and the affected source path) can be restorable; older
    records are counted as unusable rather than guessed at.
    """
    records: dict[tuple[str, str], _RecordedBackup] = {}
    unusable = 0
    for event in events:
        if event.backup_id is None or event.backup_path is None:
            continue
        if (
            event.backup_sha256 is None
            or event.backup_size_bytes is None
            or not event.affected_paths
            or event.platform_id is None
        ):
            unusable += 1
            continue
        reference = BackupReference(
            backup_id=event.backup_id,
            source_path=event.affected_paths[0],
            backup_path=event.backup_path,
            sha256=event.backup_sha256,
            size_bytes=event.backup_size_bytes,
            # The audit timestamp is the operation's finish time: the closest
            # recorded moment to the backup creation (which is not itself
            # stored).
            created_at=event.timestamp,
        )
        records[(reference.backup_id, reference.backup_path)] = _RecordedBackup(
            reference=reference,
            platform_id=event.platform_id,
            provider_id=event.provider_id,
            model_id=event.model_id,
            recorded_at=event.timestamp,
        )
    ordered = sorted(records.values(), key=lambda record: record.recorded_at, reverse=True)
    return ordered, unusable


def _select_recorded_backups(records: list[_RecordedBackup], value: str) -> list[_RecordedBackup]:
    """Resolve a ``--backup`` value: a backup id (all its files) or one path."""
    by_id = [record for record in records if record.reference.backup_id == value]
    if by_id:
        return by_id
    try:
        wanted = Path(value)
    except ValueError:
        return []
    return [record for record in records if Path(record.reference.backup_path) == wanted][:1]


def _render_restore_preview(preview: RestorePreview) -> None:
    backup = preview.backup
    console.rule("Restore preview")
    console.print(f"Source file: {preview.source_path}")
    console.print(
        f"Backup: {backup.backup_id} (recorded {backup.created_at.astimezone():%Y-%m-%d %H:%M:%S})"
    )
    console.print(f"  backup path: {backup.backup_path}")
    console.print(f"  backup SHA-256: {backup.sha256} ({backup.size_bytes} bytes)")
    if preview.current_exists:
        console.print(f"  current SHA-256: {preview.current_sha256}")
    else:
        console.print("  current file: does not exist (the backup will recreate it)")
    console.print("A safety backup of the current state is created before the restore.")


def _render_restore_outcome(outcome: RestoreOutcome, *, verbose: bool) -> None:
    result = outcome.result
    console.rule("Restore result")
    color = _OUTCOME_COLORS.get(result.outcome, "yellow")
    console.print(
        f"[{color}]{result.outcome.value.upper()}[/{color}] "
        f"(phase reached: {result.phase_reached.value})"
    )
    console.print(result.message)
    for backup in outcome.pre_restore_backups:
        console.print(f"Safety backup of the previous state: {backup.backup_path}")
    if result.diagnostics and (verbose or result.outcome is not OperationOutcome.SUCCESS):
        console.print("Diagnostics:")
        for item in result.diagnostics:
            console.print(f"  [dim]- {item}[/dim]")
    if result.user_action_required:
        console.print("[red]User action required:[/red] read the message and diagnostics above.")


@app.command()
def rollback(
    backup: str | None = typer.Option(
        None, "--backup", help="Recorded backup id or backup file path to restore."
    ),
    list_recorded: bool = typer.Option(False, "--list", help="List recorded backups and exit."),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Check the backup and preview, then stop without writing."
    ),
    approve_all: bool = typer.Option(
        False, "--yes", help="Approve the restore without the interactive prompt."
    ),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Print full diagnostics."),
) -> None:
    """Restore a recorded backup through the audited transaction path.

    Only backups ModelBridge recorded in the audit log (with integrity
    metadata) can be restored; a corrupted or missing backup fails safely with
    no writes.  The restore verifies the backup SHA-256 first, backs up the
    current state, restores, and re-verifies the result - a failure rolls the
    current state back.  Run with --list to choose a backup.
    """
    paths = resolve_paths()
    audit = AuditLog(paths.audit_log_path)
    try:
        events, problems = audit.read_events()
    except OSError as exc:
        _fail(f"the audit log could not be read: {redact_exception(exc)}")
    records, unusable = _recorded_backups(events)
    if list_recorded:
        if records:
            # One block per backup so every path stays whole and copyable.
            console.print(f"Recorded backups (newest first) in {audit.path}:")
            for record in records:
                target = f"{record.provider_id or '?'}/{record.model_id or '?'}"
                console.print(f"  {record.reference.backup_id}")
                console.print(f"    recorded: {record.recorded_at.astimezone():%Y-%m-%d %H:%M:%S}")
                console.print(f"    target:   {target} (platform {record.platform_id})")
                console.print(f"    source:   {record.reference.source_path}")
                console.print(f"    backup:   {record.reference.backup_path}")
        else:
            console.print(f"No recorded backups exist in {audit.path}.")
        if unusable:
            console.print(
                f"[yellow]{unusable} older record(s) have no integrity metadata and "
                "cannot be restored by this command.[/yellow]"
            )
        return
    if backup is None:
        _fail(
            "provide --backup <id or path>, or run 'modelbridge rollback --list' to "
            "see recorded backups"
        )
    selected = _select_recorded_backups(records, backup)
    if not selected:
        _fail(
            f"no recorded backup matches {backup!r}; run 'modelbridge rollback --list' "
            "to see what can be restored"
        )
    if problems:
        console.print(
            f"[yellow]{len(problems)} audit record(s) could not be read:[/yellow] "
            + "; ".join(problems[:5])
        )
    for record in selected:
        platform_adapter = _load_platform(record.platform_id)
        engine = ConfigurationTransactionEngine(paths=paths, audit=audit)

        def approve(preview: RestorePreview) -> bool:
            _render_restore_preview(preview)
            if approve_all:
                console.print("Approval: granted via --yes")
                return True
            if not sys.stdin.isatty():
                console.print(
                    "[yellow]Approval is required, but this session is not interactive. "
                    "Re-run with --yes to approve non-interactively; nothing was "
                    "changed.[/yellow]"
                )
                return False
            return typer.confirm("Restore this backup?", default=False)

        outcome = engine.restore(
            platform=platform_adapter,
            backup=record.reference,
            approve=approve,
            dry_run=dry_run,
            provider_id=record.provider_id,
            model_id=record.model_id,
        )
        _render_restore_outcome(outcome, verbose=verbose)
        if outcome.result.outcome not in (OperationOutcome.SUCCESS, OperationOutcome.DRY_RUN):
            raise typer.Exit(code=1)


credential_app = typer.Typer(
    help="Manage OS-native credential references (Phase 8).", no_args_is_help=True
)
app.add_typer(credential_app, name="credential")


@credential_app.command("store")
def credential_store(
    secret: str = typer.Argument(help="The secret value to store in the OS vault."),
) -> None:
    """Store a secret in the OS-native credential vault.

    The secret is never written to profiles, backups, audit records, or logs.
    Only an opaque reference ID is returned and can be used in profile
    ``--credential-ref``.  The clear-text secret is discarded immediately
    after storage.

    Raises:
        ``VaultUnavailableError``: when no OS-native vault is available.
        ``SecureCoreError``: when the secret looks like a raw value that
            should not be stored directly.
    """
    from modelbridge.security.securecore import VaultUnavailableError, get_securecore

    vault = get_securecore()
    if not vault.vault_available:
        _fail(
            "no OS-native credential vault available; "
            "cannot store secret.  This environment lacks DPAPI (Windows) "
            "or a keyring (macOS/Linux)."
        )
    try:
        reference = vault.store_credential(secret)
    except VaultUnavailableError as exc:
        _fail(str(exc))
    except Exception as exc:  # broad; store_credential validates internally
        _fail(f"failed to store credential: {redact_exception(exc)}")
    console.print(
        f"Credential stored.  Reference: [bold]{reference}[/bold] "
        f"(store this reference in profiles via --credential-ref; never the secret)"
    )


@credential_app.command("retrieve")
def credential_retrieve(
    reference: str = typer.Argument(help="The opaque reference ID returned by 'store'."),
) -> None:
    """Retrieve a secret from the OS-native credential vault.

    The secret is returned in clear text for immediate use only; it must
    not be stored, logged, or passed to commands where it could persist.

    Raises:
        ``CredentialNotFoundError``: when the reference is unknown.
        ``VaultUnavailableError``: when no OS-native vault is available.
    """
    from modelbridge.security.securecore import (
        CredentialNotFoundError,
        VaultUnavailableError,
    )

    vault = get_securecore()
    if not vault.vault_available:
        _fail(
            "no OS-native credential vault available; "
            "cannot retrieve secret.  This environment lacks DPAPI (Windows) "
            "or a keyring (macOS/Linux)."
        )
    try:
        secret = vault.get_credential(reference)
    except CredentialNotFoundError as exc:
        _fail(f"credential reference {reference!r} not found: {exc}")
    except VaultUnavailableError as exc:
        _fail(str(exc))
    except Exception as exc:  # broad; get_credential validates internally
        _fail(f"failed to retrieve credential: {redact_exception(exc)}")
    # Secret is returned; caller must handle it carefully and not persist it.
    console.print("[bold green]Secret retrieved successfully.[/bold green]")
    console.print(
        "[dim]Secret is available via the returned reference. "
        "Do not store, log, or persist this value. It is provided only for the current operation.[/dim]"
    )
    # Return the secret via a secure mechanism - print only to stdout for piping
    import sys

    sys.stdout.write(secret + "\n")


@credential_app.command("delete")
def credential_delete(
    reference: str = typer.Argument(help="The credential reference to delete."),
) -> None:
    """Delete a credential from the OS-native vault.

    After deletion, the reference must raise ``CredentialNotFoundError``.
    This operation is audited without exposing the deleted secret value.

    Raises:
        ``VaultUnavailableError``: when no OS-native vault is available.
    """
    from modelbridge.security.securecore import VaultUnavailableError

    vault = get_securecore()
    if not vault.vault_available:
        _fail(
            "no OS-native credential vault available; "
            "cannot delete credential.  This environment lacks DPAPI (Windows) "
            "or a keyring (macOS/Linux)."
        )
    try:
        vault.delete_credential(reference)
    except VaultUnavailableError as exc:
        _fail(str(exc))
    except Exception as exc:  # broad; delete_credential validates internally
        _fail(f"failed to delete credential: {redact_exception(exc)}")
    console.print(f"Credential reference {reference!r} deleted from the vault.")


def _capability_cell(capabilities: ModelCapabilities, capability: ModelCapability) -> str:
    state = capabilities.state_of(capability)
    if state is CapabilityState.SUPPORTED:
        return "[green]yes[/green]"
    if state is CapabilityState.UNSUPPORTED:
        return "[red]no[/red]"
    return "[yellow]?[/yellow]"


def _human_size(size_bytes: int | None) -> str:
    if size_bytes is None:
        return "-"
    value = float(size_bytes)
    unit = "B"
    for next_unit in ("KiB", "MiB", "GiB", "TiB"):
        if value < 1024:
            break
        value /= 1024
        unit = next_unit
    if unit == "B":
        return f"{int(value)} B"
    return f"{value:.1f} {unit}"


def main() -> None:
    """Console-script entry point (``modelbridge`` and ``python -m modelbridge``)."""
    app()


def _print_diagnostics() -> None:
    """Print content-free diagnostics JSON and exit (--diag flag)."""
    paths = resolve_paths()
    audit_extension = AuditExtension(log_path=str(paths.audit_log_path))
    exporter = DiagnosticsExporter(
        audit_extension,
        log_dir=paths.audit_log_path.parent,
    )
    document = exporter.export().to_dict()
    document["adapter_info"] = {
        "providers": len(create_provider_registry()),
        "platforms": len(create_platform_registry()),
    }
    document["debug_actions"] = bool(DEBUG_ACTIONS)
    document["debug_pipeline"] = bool(DEBUG_PIPELINE)


if __name__ == "__main__":
    main()

"""ModelBridge command-line interface (package)."""

from __future__ import annotations

import os
import platform as platform_module
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import NoReturn

import typer
from pydantic import ValidationError
from rich.align import Align
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from modelbridge import __version__
from modelbridge.api.server import LocalAPIServer

# Import shared CLI constants and helpers
from modelbridge.cli.shared import (
    app,
    console,
)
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
from modelbridge.dashboard import LocalDashboard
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

__all__ = [
    "_HEALTH_COLORS",
    "_PROCEEDABLE_STATUSES",
    "_PROVIDER_OPTION",
    "_REQUIRE_OPTION",
    "ConfigurationTransactionEngine",
    "DuplicateProfileError",
    "LocalAPIServer",
    "LocalDashboard",
    "ModelBridgeError",
    "ModelRegistry",
    "ModelRegistryError",
    "PlatformInspection",
    "ProfileStoreError",
    "UnknownAdapterError",
    "UnknownModelError",
    "UnknownProfileError",
    "_audit_log",
    "_capability_cell",
    "_endpoint_from_option",
    "_fail",
    "_human_size",
    "_load_platform",
    "_load_provider",
    "_parse_required_capabilities",
    "_profile_store",
    "_recorded_backups",
    "_render_assessment",
    "_render_plan_preview",
    "_render_profile_detail",
    "_render_restore_outcome",
    "_render_restore_preview",
    "_render_switch_outcome",
    "_resolve_profile_endpoint",
    "_select_recorded_backups",
    "app",
    "compatibility",
    "compatibility_app",
    "console",
    "create_platform_registry",
    "create_provider_registry",
    "credential_app",
    "credentials",
    "evaluate_compatibility",
    "get_securecore",
    "history",
    "models",
    "models_app",
    "platforms",
    "platforms_app",
    "profile",
    "profile_app",
    "providers",
    "providers_app",
    "redact_exception",
    "resolve_paths",
    "serve",
    "switch",
]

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
        "[dim]Usage: modelbridge <command> [options]  Run 'modelbridge --help' for full help.[/dim]"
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


def _audit_log() -> AuditLog:
    return AuditLog(resolve_paths().audit_log_path)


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


# Import submodules (must come after app, console, and helpers are defined so
# their `from modelbridge.cli import ...` statements resolve).
import modelbridge.cli.compatibility as compatibility  # noqa: E402
import modelbridge.cli.credentials as credentials  # noqa: E402
import modelbridge.cli.history as history  # noqa: E402
import modelbridge.cli.models as models  # noqa: E402
import modelbridge.cli.platforms as platforms  # noqa: E402
import modelbridge.cli.profile as profile  # noqa: E402
import modelbridge.cli.providers as providers  # noqa: E402
import modelbridge.cli.serve as serve  # noqa: E402
import modelbridge.cli.switch as switch  # noqa: E402
import modelbridge.cli.totp as totp  # noqa: E402
from modelbridge.plugins.marketplace.cli import marketplace_app  # noqa: E402

providers_app: typer.Typer = providers.providers_app  # type: ignore[has-type]
platforms_app: typer.Typer = platforms.platforms_app  # type: ignore[has-type]
models_app: typer.Typer = models.models_app  # type: ignore[has-type]
compatibility_app: typer.Typer = compatibility.compatibility_app  # type: ignore[has-type]
profile_app: typer.Typer = profile.profile_app  # type: ignore[has-type]
credential_app: typer.Typer = credentials.credential_app  # type: ignore[has-type]
totp_app: typer.Typer = totp.totp_app  # type: ignore[has-type]

# Register sub-apps on the main typer app.
app.add_typer(providers_app, name="providers")
app.add_typer(platforms_app, name="platforms")
app.add_typer(models_app, name="models")
app.add_typer(compatibility_app, name="compatibility")
app.add_typer(profile_app, name="profile")
app.add_typer(credential_app, name="credentials")
app.add_typer(totp_app, name="totp")
app.add_typer(marketplace_app, name="marketplace")

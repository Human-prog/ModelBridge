"""ModelBridge command-line interface.

Phase 2 surface:

* ``status`` - verified build state, paths, registered adapters;
* ``providers list`` / ``providers inspect ID`` - adapter card and live health;
* ``models list --provider ID`` - models exactly as the provider reports them;
* ``platforms list`` / ``platforms inspect ID`` - detection, capability card
  and configuration summary;
* ``compatibility check`` - full provider/model/platform assessment;
* ``switch`` - the audited configuration transaction (preview, approval,
  backup, apply, validate, verify, rollback) with ``--dry-run``.

Commands are never stubbed out to look complete; anything not implemented in
this build is absent from the command list (see ``docs/ROADMAP.md``).  Named
connection profiles arrive with Phase 3.
"""

from __future__ import annotations

import platform as platform_module
import sys
from pathlib import Path
from typing import NoReturn

import typer
from pydantic import ValidationError
from rich.console import Console
from rich.table import Table

from modelbridge import __version__
from modelbridge.config.paths import resolve_paths
from modelbridge.contracts import (
    compatibility_v1,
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
    ModelCapability,
    ModelDescriptor,
)
from modelbridge.core.compatibility import evaluate_compatibility
from modelbridge.core.errors import (
    ModelBridgeError,
    UnknownAdapterError,
    UnknownModelError,
)
from modelbridge.core.registry import create_platform_registry, create_provider_registry
from modelbridge.core.transactions import ConfigurationTransactionEngine, SwitchOutcome
from modelbridge.platforms.base import PlatformAdapter
from modelbridge.providers.base import ProviderAdapter
from modelbridge.security.audit import AuditLog
from modelbridge.security.redaction import redact_exception

app = typer.Typer(
    name="modelbridge",
    help=(
        "Local-first model provider connection and switching for AI development tools. "
        "Phase 2 connects local Ollama models to OpenCode through audited configuration "
        "transactions (preview, backup, apply, verify, rollback). "
        "Run 'modelbridge status' for the verified state of this build."
    ),
    no_args_is_help=True,
    add_completion=False,
)

providers_app = typer.Typer(help="Inspect model provider adapters.", no_args_is_help=True)
platforms_app = typer.Typer(help="Inspect destination platform adapters.", no_args_is_help=True)
models_app = typer.Typer(help="Discover models offered by a provider.", no_args_is_help=True)
compatibility_app = typer.Typer(
    help="Evaluate provider/model/platform compatibility.", no_args_is_help=True
)
app.add_typer(providers_app, name="providers")
app.add_typer(platforms_app, name="platforms")
app.add_typer(models_app, name="models")
app.add_typer(compatibility_app, name="compatibility")

console = Console()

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


def _fail(message: str, *, code: int = 1) -> NoReturn:
    console.print(f"[red]Error:[/red] {message}")
    raise typer.Exit(code=code)


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"modelbridge {__version__}")
        raise typer.Exit()


@app.callback()
def root(
    version: bool = typer.Option(
        False,
        "--version",
        callback=_version_callback,
        is_eager=True,
        help="Show the version and exit.",
    ),
) -> None:
    """ModelBridge: connect and switch models across supported development platforms."""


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
        "Capabilities: provider discovery and model listing (ollama); platform "
        "detection, compatibility checks and configuration transactions with "
        "preview/backup/rollback/redacted audit (opencode). Connection profiles, "
        "operation history and manual restore arrive with Phase 3."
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
    details: bool = typer.Option(False, "--details", help="Include extra metadata columns."),
) -> None:
    """List installed/available models exactly as the provider reports them."""
    adapter = _load_provider(provider, None)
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
            _capability_cell(model, ModelCapability.TOOL_CALLING),
            _capability_cell(model, ModelCapability.VISION),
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
    provider: str = typer.Option(
        ..., "--provider", help="Provider adapter id, for example 'ollama'."
    ),
    model: str = typer.Option(
        ...,
        "--model",
        help="Model id exactly as the provider reports it, for example 'qwen2.5-coder:7b'.",
    ),
    platform: str = typer.Option("opencode", "--platform", help="Platform adapter id."),
    endpoint: str | None = typer.Option(
        None, "--endpoint", help="Non-secret base URL override for the provider."
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Preview and validate everything, then stop without writing."
    ),
    approve_all: bool = typer.Option(
        False, "--yes", help="Approve the change without the interactive prompt (for scripts)."
    ),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Print full diagnostics."),
) -> None:
    """Connect MODEL from PROVIDER to PLATFORM through an audited transaction.

    Steps: detect, inspect, health/compatibility check, plan, validate, preview,
    approve, backup, apply, validate, verify.  Any failure after a write rolls
    back to the backup; every outcome is recorded in the redacted audit log.
    """
    endpoint_config = _endpoint_from_option(endpoint)
    provider_adapter = _load_provider(provider, endpoint_config)
    platform_adapter = _load_platform(platform)
    try:
        descriptor = provider_adapter.discover()
    except ModelBridgeError as exc:
        _fail(redact_exception(exc))
    profile = ConnectionProfile(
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
        profile=profile,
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


def _capability_cell(model: ModelDescriptor, capability: ModelCapability) -> str:
    state = model.capabilities.state_of(capability)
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


if __name__ == "__main__":
    main()

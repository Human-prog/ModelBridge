"""Provider adapter commands."""

from __future__ import annotations

import typer
from rich.table import Table

import modelbridge.cli as cli
from modelbridge.cli import (
    _HEALTH_COLORS,
    _fail,
    _load_provider,
)
from modelbridge.core.errors import ModelBridgeError
from modelbridge.security.redaction import redact_exception

providers_app = typer.Typer(help="Inspect model provider adapters.", no_args_is_help=True)


@providers_app.command("list")
def providers_list() -> None:
    """List registered provider adapters."""
    registry = cli.create_provider_registry()
    if len(registry) == 0:
        cli.console.print("No provider adapters are registered in this build.")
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
    cli.console.print(table)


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
    cli.console.print(table)
    color = _HEALTH_COLORS.get(health.status, "yellow")
    latency = f" ({health.latency_ms:.1f} ms)" if health.latency_ms is not None else ""
    cli.console.print(f"Health: [{color}]{health.status.value}[/{color}]{latency}")
    if health.message:
        cli.console.print(f"  {health.message}")

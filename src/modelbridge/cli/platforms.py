"""Platform adapter commands."""

from __future__ import annotations

import typer
from rich.table import Table

import modelbridge.cli as cli
from modelbridge.cli import _fail, _load_platform
from modelbridge.contracts.platform_v1 import PlatformInspection
from modelbridge.core.errors import ModelBridgeError
from modelbridge.security.redaction import redact_exception

platforms_app = typer.Typer(help="Inspect destination platform adapters.", no_args_is_help=True)


@platforms_app.command("list")
def platforms_list() -> None:
    """List registered destination platform adapters."""
    registry = cli.create_platform_registry()
    if len(registry) == 0:
        cli.console.print("No platform adapters are registered in this build.")
        return
    table = Table("ID", "Name")
    for adapter in registry:
        table.add_row(adapter.platform_id, adapter.display_name)
    cli.console.print(table)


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
    cli.console.print(
        f"Detection: [{detection_color}]{detection.status.value}[/{detection_color}]"
        + (f"  (version {detection.version})" if detection.version else "")
    )
    for note in detection.notes:
        cli.console.print(f"  [dim]- {note}[/dim]")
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
        cli.console.print(table)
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
        cli.console.print(table)
        for note in summary.notes:
            cli.console.print(f"  [dim]- {note}[/dim]")

"""Model discovery commands."""

from __future__ import annotations

import typer
from rich.table import Table

import modelbridge.cli as cli
from modelbridge.cli import (
    _PROVIDER_OPTION,
    _capability_cell,
    _endpoint_from_option,
    _fail,
    _human_size,
    _load_provider,
)
from modelbridge.contracts.provider_v1 import ModelCapability
from modelbridge.core.errors import (
    ModelBridgeError,
    ModelRegistryError,
    UnknownAdapterError,
    UnknownModelError,
)
from modelbridge.core.models import ModelRegistry
from modelbridge.providers.base import ProviderAdapter
from modelbridge.security.redaction import redact_exception

models_app = typer.Typer(help="Discover models offered by a provider.", no_args_is_help=True)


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
        cli.console.print(f"[yellow]Provider {provider!r} reports no models.[/yellow]")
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
    cli.console.print(table)
    cli.console.print(f"{len(models)} model(s) reported by {provider!r}.")


@models_app.command("refresh")
def models_refresh(
    provider: list[str] = _PROVIDER_OPTION,
    endpoint: str | None = typer.Option(
        None, "--endpoint", help="Non-secret base URL override (requires exactly one --provider)."
    ),
) -> None:
    """Discover models from providers and merge them into the local registry."""
    paths = cli.resolve_paths()
    endpoint_config = _endpoint_from_option(endpoint)
    if endpoint_config is not None and len(provider) != 1:
        _fail("--endpoint requires exactly one --provider (it overrides that provider's endpoint)")
    provider_registry = cli.create_provider_registry(endpoint_override=endpoint_config)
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
            cli.console.print(
                f"{result.provider_id}: {len(result.added)} added, "
                f"{len(result.updated)} updated, {result.unchanged} unchanged, "
                f"{len(result.marked_stale)} marked stale"
            )
        else:
            cli.console.print(
                f"[yellow]{result.provider_id}[/yellow]: refresh failed - {result.error}"
            )
            cli.console.print(
                "  recorded models were marked stale (kept, nothing deleted)"
                if result.marked_stale
                else "  no recorded models needed changing"
            )
    try:
        total = len(store.load())
    except ModelRegistryError as exc:
        _fail(redact_exception(exc))
    refreshed_at = report.refreshed_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    cli.console.print(f"Registry: {total} model(s) at {store.path} (refreshed {refreshed_at})")
    if report.results and len(report.failed) == len(report.results):
        _fail("every provider failed to refresh; no live facts were recorded")


@models_app.command("stored")
def models_stored() -> None:
    """List the models recorded in the local discovery registry."""
    paths = cli.resolve_paths()
    store = ModelRegistry(paths.models_path)
    try:
        records = store.load()
    except ModelRegistryError as exc:
        _fail(redact_exception(exc))
    if not records:
        cli.console.print(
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
    cli.console.print(table)
    stale_count = sum(1 for record in records if record.stale)
    suffix = f", {stale_count} stale" if stale_count else ""
    cli.console.print(f"{len(records)} recorded model(s){suffix}; registry: {store.path}")


@models_app.command("show")
def models_show(
    model_id: str = typer.Argument(
        ..., help="Model identifier exactly as the provider reports it."
    ),
    provider: str = typer.Option(..., "--provider", help="Provider adapter id."),
) -> None:
    """Show everything recorded about one discovered model."""
    paths = cli.resolve_paths()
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
    cli.console.print(detail)
    capabilities = Table("Capability", "State")
    state_colors = {"supported": "green", "unsupported": "red", "unknown": "yellow"}
    for capability in ModelCapability:
        state = record.capabilities.state_of(capability)
        color = state_colors[state.value]
        capabilities.add_row(capability.value, f"[{color}]{state.value}[/{color}]")
    cli.console.print(capabilities)
    if record.attributes:
        attributes = Table("Attribute", "Value")
        for key in sorted(record.attributes):
            attributes.add_row(key, record.attributes[key])
        cli.console.print(attributes)

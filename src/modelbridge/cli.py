"""ModelBridge command-line interface.

The CLI is the only user-facing surface in Phase 0.  It exposes what is
actually implemented and nothing more: ``status`` reports the verified state of
this build, and the ``providers``/``platforms`` list commands read the adapter
registries.  Discovery, compatibility checking and switching commands are added
in the phases that implement them (see ``docs/PHASES.md``); commands are never
stubbed out to look complete.
"""

from __future__ import annotations

import platform as platform_module
import sys
from pathlib import Path

import typer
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
from modelbridge.core.registry import create_platform_registry, create_provider_registry

app = typer.Typer(
    name="modelbridge",
    help=(
        "Local-first model provider connection and switching for AI development tools. "
        "Phase 0 exposes the foundation: contracts, adapter registries and status. "
        "Run 'modelbridge status' for the verified state of this build."
    ),
    no_args_is_help=True,
    add_completion=False,
)

providers_app = typer.Typer(help="Inspect model provider adapters.", no_args_is_help=True)
platforms_app = typer.Typer(help="Inspect destination platform adapters.", no_args_is_help=True)
app.add_typer(providers_app, name="providers")
app.add_typer(platforms_app, name="platforms")

console = Console()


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
        f"Adapters registered: {len(provider_registry)} provider(s), "
        f"{len(platform_registry)} platform(s)"
    )
    console.print(
        "Capabilities: discovery, compatibility checks and switching are not "
        "implemented yet (Phase 1+). No configuration is modified by this build."
    )


def _print_path(label: str, path: Path) -> None:
    suffix = "" if path.exists() else "  (not created yet)"
    console.print(f"{label}: {path}{suffix}")


@providers_app.command("list")
def providers_list() -> None:
    """List registered provider adapters."""
    registry = create_provider_registry()
    if len(registry) == 0:
        console.print(
            "No provider adapters are registered in this build. "
            "The Ollama adapter arrives with Phase 1."
        )
        return
    table = Table("ID", "Name", "Type")
    for adapter in registry:
        table.add_row(adapter.provider_id, adapter.display_name, adapter.provider_type.value)
    console.print(table)


@platforms_app.command("list")
def platforms_list() -> None:
    """List registered destination platform adapters."""
    registry = create_platform_registry()
    if len(registry) == 0:
        console.print(
            "No platform adapters are registered in this build. "
            "The OpenCode adapter arrives with Phase 1."
        )
        return
    table = Table("ID", "Name")
    for adapter in registry:
        table.add_row(adapter.platform_id, adapter.display_name)
    console.print(table)


def main() -> None:
    """Console-script entry point (``modelbridge`` and ``python -m modelbridge``)."""
    app()


if __name__ == "__main__":
    main()

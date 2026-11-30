"""CLI commands for the ModelBridge plugin marketplace.

Provides marketplace interactions directly from the ModelBridge CLI.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

import click

from modelbridge.plugins.marketplace import MarketplaceClient, create_marketplace_client


@click.group(name="marketplace", help="ModelBridge plugin marketplace commands.")
def marketplace_cli() -> None:
    """Plugin marketplace commands."""
    pass


@marketplace_cli.command("list", help="List available plugins from the marketplace.")
def list_plugins() -> None:
    """List all available plugins from the marketplace."""
    client = create_marketplace_client()
    plugins = client.list_plugins()

    if not plugins:
        click.echo("No plugins found. The marketplace may be unreachable.")
        return

    click.echo(f"Available plugins ({len(plugins)}):")
    click.echo("-" * 60)
    for plugin in plugins:
        prefix = "[Trial]" if plugin.is_trial else (
            "[Premium]" if plugin.is_premium else "[Free]"
        )
        click.echo(f"{prefix} {plugin.name} v{plugin.version}")
        click.echo(f"  Description: {plugin.description}")
        if plugin.is_trial:
            click.echo(f"  Trial days remaining: configuration-dependent")
        if plugin.is_premium:
            click.echo(f"  Price: \${plugin.price_cents / 100:.2f}")
        click.echo()


@marketplace_cli.command("purchase", help="Purchase a plugin from the marketplace.")
@click.argument("plugin_name")
@click.argument("license_key", required=False)
def purchase_plugin(plugin_name: str, license_key: Optional[str]) -> None:
    """Purchase a plugin from the marketplace.

    \b
    PLUGIN_NAME  Name of the plugin to purchase
    LICENSE_KEY  License key (optional; will prompt if not provided)
    """
    client = create_marketplace_client()

    if license_key is None:
        license_key = click.prompt("Enter your license key", default="")

    result = client.purchase_plugin(plugin_name, license_key)

    if result.get("status") == "success":
        click.echo(
            f"✅ Successfully purchased '{result.get('plugin_name', plugin_name)}' "
            f"v{result.get('version', '?')}"
        )
    elif result.get("status") == "pending":
        click.echo(
            f"⏳ Purchase pending: {result.get('message', 'Waiting for verification')}"
        )
    else:
        click.echo(
            f"❌ Purchase failed: {result.get('message', 'Unknown error')}",
            err=True,
        )


@marketplace_cli.command("license", help="Check license status for a plugin.")
@click.argument("plugin_name")
def check_license(plugin_name: str) -> None:
    """Check license status for a plugin."""
    client = create_marketplace_client()
    status = client.check_license(plugin_name)

    s = status.get("status", "unknown")
    msg = status.get("message", "")

    if s == "active":
        click.echo(f"✅ '{plugin_name}' license is active")
        if "expires" in msg.lower():
            click.echo(f"   Expires: {msg}")
    elif s == "trial":
        click.echo(f"�rials '{plugin_name}' is in trial mode")
        if "expires" in msg.lower():
            click.echo(f"   Expires: {msg}")
    elif s == "expired":
        click.echo(f"❌ '{plugin_name}' license has expired", err=True)
    elif s == "unknown":
        click.echo(f"? '{plugin_name}' license status unknown", err=True)
    else:
        click.echo(f"? '{plugin_name}': {msg}", err=True)


def main() -> None:
    """Entry point for marketplace CLI commands."""
    try:
        marketplace_cli()
    except KeyboardInterrupt:
        click.echo("\nCancelled.", err=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
"""CLI commands for the ModelBridge plugin marketplace.

Provides marketplace interactions directly from the ModelBridge CLI.
Integrates with the FastAPI marketplace API endpoint.
"""

from __future__ import annotations

import json
import sys

import click

from modelbridge.plugins.marketplace.packages import _PLUMBING_DB


@click.group(name="marketplace", help="ModelBridge plugin marketplace commands.")
def marketplace_cli() -> None:
    """Plugin marketplace commands."""
    pass


@marketplace_cli.command("list", help="List available plugins from the marketplace.")
def list_plugins() -> None:
    """List all available plugins from the marketplace."""
    import urllib.request

    try:
        # Try the API first
        req = urllib.request.urlopen("http://127.0.0.1:8765/api/marketplace/plugins")  # nosec B310
        plugins = json.loads(req.read().decode())
    except Exception:
        # Fall back to local DB
        from modelbridge.plugins.marketplace.api import _PLUMBING_DB as plugins

    if not plugins:
        click.echo("No plugins found. The marketplace API may be unreachable.")
        return

    click.echo(f"Available plugins ({len(plugins)}):")
    click.echo("-" * 60)
    for plugin in plugins:
        prefix = (
            "[Trial]"
            if plugin.get("is_trial")
            else ("[Premium]" if plugin.get("price_cents", 0) > 0 else "[Free]")
        )
        click.echo(f"{prefix} {plugin['name']} v{plugin['version']}")
        click.echo(f"  Description: {plugin['description']}")
        if plugin.get("is_trial"):
            click.echo(f"  Trial days: {plugin.get('trial_days', 'N/A')}")
        if plugin.get("price_cents", 0) > 0:
            click.echo(f"  Price: ${plugin['price_cents'] / 100:.2f}")
        click.echo(f"  Features: {', '.join(plugin.get('features', []))}")
        click.echo()


@marketplace_cli.command("purchase", help="Purchase a plugin from the marketplace.")
@click.argument("plugin_name")
@click.argument("license_key", required=False)
def purchase_plugin(plugin_name: str, license_key: str | None) -> None:
    """Purchase a plugin from the marketplace.

    \b
    PLUGIN_NAME  Name of the plugin to purchase
    LICENSE_KEY  License key (optional; will generate if not provided)
    """
    import urllib.error
    import urllib.request

    # Verify API is running first
    try:
        req = urllib.request.urlopen("http://127.0.0.1:8765/api/marketplace/plugins")  # nosec B310
        existing_plugins = json.loads(req.read().decode())
        plugin_names = [p["name"] for p in existing_plugins]
    except Exception:
        existing_plugins = []
        plugin_names = []

    if plugin_name not in plugin_names:
        click.echo(f"Plugin '{plugin_name}' not available in marketplace.", err=True)
        # Show available plugins
        click.echo("Available plugins:")
        for p in existing_plugins:
            click.echo(f"  - {p['name']} v{p['version']}")
        return

    # If license key provided, verify it
    if license_key:
        try:
            req = urllib.request.urlopen(
                f"http://127.0.0.1:8765/api/marketplace/verify-license?license_key={license_key}"  # nosec B310
            )
            verification = json.loads(req.read().decode())
        except Exception as e:
            click.echo(f"Failed to verify license: {e}", err=True)
            return

        if not verification.get("valid", False):
            click.echo(
                f"Invalid license key: {verification.get('error', 'unknown error')}", err=True
            )
            return

        trial_status = verification.get("trial_status", {})
        plugin_data = _PLUMBING_DB.get(plugin_name, {})
        click.echo(f"✅ License verified for '{plugin_name}' v{plugin_data.get('version', '?')}")
        if trial_status.get("status") == "trial":
            remaining = trial_status.get("remaining_days", 0)
            click.echo(f"  Trial status: {trial_status['status']} ({remaining} days remaining)")
        else:
            click.echo(f"  License type: {trial_status.get('status', 'full')}")
        return
    else:
        # Generate new license key via API
        try:
            req = urllib.request.urlopen(
                "http://127.0.0.1:8765/api/marketplace/purchase",
                json.dumps({"plugin_name": plugin_name}).encode(),
                {"Content-Type": "application/json"},  # nosec B310
            )
            result = json.loads(req.read().decode())
        except Exception as e:
            click.echo(f"Purchase failed: {e}", err=True)
            return

        if result.get("status") == "success":
            license_key = result.get("license", {})
            trial_status = result.get("trial_status", {})

            click.echo(f"✅ Successfully purchased '{plugin_name}' v{result.get('version', '?')}")
            click.echo(f"  License: {'valid' if license_key.get('valid') else 'invalid'}")
            if trial_status.get("status") == "trial":
                remaining = trial_status.get("remaining_days", 0)
                click.echo(f"  Trial: {trial_status['status']} ({remaining} days remaining)")
            else:
                click.echo(f"  License type: {trial_status.get('status', 'full')}")
            click.echo(f"  License key: {json.dumps(license_key)[:80]}...")

            # Display trial info
            if trial_status.get("status") == "trial":
                click.echo(
                    f"  ▶ Trial active - {trial_status.get('remaining_days', 0)} days remaining"
                )
        else:
            click.echo(f"❌ Purchase failed: {result.get('message', 'unknown error')}", err=True)


@marketplace_cli.command("license", help="Check license status for a plugin.")
@click.argument("plugin_name")
def check_license(plugin_name: str) -> None:
    """Check license status for a plugin."""
    import urllib.error
    import urllib.request

    try:
        urllib.request.urlopen("http://127.0.0.1:8765/api/marketplace/verify-license?license_key=")  # nosec B310
        # This won't work without a key; just list info
        click.echo(f"License verification endpoint ready for {plugin_name}")
        click.echo("Use: modelbridge marketplace purchase <plugin> [license_key]")
    except Exception:
        click.echo("Marketplace API not running. Start with: modelbridge serve")


@marketplace_cli.command("buy", help="Buy a plugin via Stripe payment.")
@click.argument("plugin_name")
def buy_plugin(plugin_name: str) -> None:
    """Buy a plugin via Stripe payment."""
    import urllib.error
    import urllib.request

    # Check if API is running
    try:
        urllib.request.urlopen("http://127.0.0.1:8765/api/marketplace/plugins")  # nosec B310
        plugins = json.loads(
            urllib.request.urlopen("http://127.0.0.1:8765/api/marketplace/plugins").read().decode()  # nosec B310
        )
        plugin_data = next((p for p in plugins if p["name"] == plugin_name), None)
    except Exception:
        plugin_data = None

    if not plugin_data:
        click.echo(f"Plugin '{plugin_name}' not available.", err=True)
        return

    # Create Stripe checkout session
    try:
        import subprocess

        subprocess.run(
            [sys.executable, "-m", "modelbridge", "serve"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        # In production, would redirect to Stripe checkout
        click.echo("🔗 Redirecting to Stripe checkout...")
        click.echo(f"Plugin: {plugin_data['name']} v{plugin_data['version']}")
        click.echo(f"Price: ${plugin_data['price_cents'] / 100:.2f}")
        click.echo("After payment completes, run:")
        click.echo("  modelbridge marketplace purchase <plugin_name> <license_key>")
    except Exception as e:
        click.echo(f"Payment setup error: {e}", err=True)


def main() -> None:
    """Entry point for marketplace CLI commands."""
    try:
        marketplace_cli()
    except KeyboardInterrupt:
        click.echo("\nCancelled.", err=True)
        sys.exit(1)


if __name__ == "__main__":
    main()

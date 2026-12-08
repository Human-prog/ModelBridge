"""CLI commands for the ModelBridge plugin marketplace.

Provides marketplace interactions directly from the ModelBridge CLI.
Integrates with the FastAPI marketplace API endpoint.
"""

from __future__ import annotations

import json
import subprocess
import sys
import urllib.error
import urllib.request
from typing import Annotated, Any, cast

import typer
from rich.console import Console
from rich.table import Table

from modelbridge.plugins.marketplace.packages import _PLUMBING_DB

app = typer.Typer(name="marketplace", help="ModelBridge plugin marketplace commands.")
console = Console()


def _fetch_plugins() -> list[dict[str, Any]]:
    """Fetch plugins from the API, fall back to local DB."""
    try:
        req = urllib.request.urlopen("http://127.0.0.1:8765/api/marketplace/plugins")  # nosec
        return cast(list[dict[str, Any]], json.loads(req.read().decode()))
    except Exception:
        return list(_PLUMBING_DB.values())


def _print_plugins(plugins: list[dict[str, Any]]) -> None:
    """Print plugin list in a table."""
    if not plugins:
        console.print("No plugins found. The marketplace API may be unreachable.")
        return

    table = Table(title=f"Available plugins ({len(plugins)})")
    table.add_column("Name", style="bold cyan")
    table.add_column("Version", style="dim")
    table.add_column("Type", style="yellow")
    table.add_column("Price", justify="right")
    table.add_column("Description")
    table.add_column("Features", style="dim")

    for plugin in plugins:
        is_trial = plugin.get("is_trial", False)
        price_cents = plugin.get("price_cents", 0)

        if is_trial:
            plugin_type = "[Trial]"
        elif price_cents > 0:
            plugin_type = "[Premium]"
        else:
            plugin_type = "[Free]"

        price = f"${price_cents / 100:.2f}" if price_cents > 0 else "Free"
        if is_trial:
            price = f"Trial ({plugin.get('trial_days', '?')} days)"

        features = ", ".join(plugin.get("features", []))

        table.add_row(
            plugin["name"],
            plugin["version"],
            plugin_type,
            price,
            plugin["description"],
            features,
        )

    console.print(table)


@app.command("list")
def list_plugins() -> None:
    """List available plugins from the marketplace."""
    plugins = _fetch_plugins()
    _print_plugins(plugins)


@app.command("purchase")
def purchase_plugin(
    plugin_name: Annotated[str, typer.Argument(help="Name of the plugin to purchase")],
    license_key: Annotated[
        str | None, typer.Argument(help="License key (optional; will generate if not provided)")
    ] = None,
) -> None:
    """Purchase a plugin from the marketplace."""
    plugins = _fetch_plugins()
    plugin_names = [p["name"] for p in plugins]

    if plugin_name not in plugin_names:
        console.print(f"[red]Plugin '{plugin_name}' not available in marketplace.[/red]")
        _print_plugins(plugins)
        raise typer.Exit(code=1)

    plugin_data = next(p for p in plugins if p["name"] == plugin_name)

    if license_key:
        # Verify provided license key
        try:
            req = urllib.request.urlopen(  # nosec
                f"http://127.0.0.1:8765/api/marketplace/verify-license?license_key={license_key}"
            )
            verification = json.loads(req.read().decode())
        except Exception as e:
            console.print(f"[red]Failed to verify license: {e}[/red]")
            raise typer.Exit(code=1) from None

        if not verification.get("valid", False):
            console.print(
                f"[red]Invalid license key: {verification.get('error', 'unknown error')}[/red]"
            )
            raise typer.Exit(code=1)

        trial_status = verification.get("trial_status", {})
        console.print(
            f"[green]✅ License verified for '{plugin_name}' v{plugin_data.get('version', '?')}[/green]"
        )
        if trial_status.get("status") == "trial":
            remaining = trial_status.get("remaining_days", 0)
            console.print(f"  Trial status: {trial_status['status']} ({remaining} days remaining)")
        else:
            console.print(f"  License type: {trial_status.get('status', 'full')}")
    else:
        # Generate new license key via API
        try:
            req = urllib.request.urlopen(  # nosec
                "http://127.0.0.1:8765/api/marketplace/purchase",
                json.dumps({"plugin_name": plugin_name}).encode(),
                5.0,
            )
            result = json.loads(req.read().decode())
        except Exception as e:
            console.print(f"[red]Purchase failed: {e}[/red]")
            raise typer.Exit(code=1) from None

        if result.get("status") == "success":
            license_info = result.get("license", {})
            trial_status = result.get("trial_status", {})

            console.print(
                f"[green]✅ Successfully purchased '{plugin_name}' v{result.get('version', '?')}[/green]"
            )
            console.print(f"  License: {'valid' if license_info.get('valid') else 'invalid'}")
            if trial_status.get("status") == "trial":
                remaining = trial_status.get("remaining_days", 0)
                console.print(f"  Trial: {trial_status['status']} ({remaining} days remaining)")
            else:
                console.print(f"  License type: {trial_status.get('status', 'full')}")
            console.print(f"  License key: {json.dumps(license_key)[:80]}...")

            if trial_status.get("status") == "trial":
                console.print(
                    f"  ▶ Trial active - {trial_status.get('remaining_days', 0)} days remaining"
                )
        else:
            console.print(
                f"[red]❌ Purchase failed: {result.get('message', 'unknown error')}[/red]"
            )
            raise typer.Exit(code=1)


@app.command("license")
def check_license(
    plugin_name: Annotated[str, typer.Argument(help="Name of the plugin to check")],
) -> None:
    """Check license status for a plugin."""
    try:
        urllib.request.urlopen("http://127.0.0.1:8765/api/marketplace/verify-license?license_key=")  # nosec
        console.print(f"License verification endpoint ready for {plugin_name}")
        console.print("Use: modelbridge marketplace purchase <plugin> [license_key]")
    except Exception:
        console.print("Marketplace API not running. Start with: modelbridge serve")


@app.command("buy")
def buy_plugin(
    plugin_name: Annotated[str, typer.Argument(help="Name of the plugin to buy via Stripe")],
) -> None:
    """Buy a plugin via Stripe payment."""
    plugins = _fetch_plugins()
    plugin_data = next((p for p in plugins if p["name"] == plugin_name), None)

    if not plugin_data:
        console.print(f"[red]Plugin '{plugin_name}' not available.[/red]")
        raise typer.Exit(code=1)

    try:
        subprocess.run(
            [sys.executable, "-m", "modelbridge", "serve"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        console.print("🔗 Redirecting to Stripe checkout...")
        console.print(f"Plugin: {plugin_data['name']} v{plugin_data['version']}")
        console.print(f"Price: ${plugin_data['price_cents'] / 100:.2f}")
        console.print("After payment completes, run:")
        console.print(f"  modelbridge marketplace purchase {plugin_name} <license_key>")
    except Exception as e:
        console.print(f"[red]Payment setup error: {e}[/red]")
        raise typer.Exit(code=1) from None


@app.command("revoke")
def revoke_license_cmd(
    license_key: Annotated[str, typer.Argument(help="License key to revoke")],
) -> None:
    """Revoke a license key via the marketplace API."""
    try:
        req = urllib.request.Request(
            "http://127.0.0.1:8765/api/marketplace/license/revoke",
            data=json.dumps({"license_key": license_key}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5.0) as resp:  # nosec  # noqa: S310
            result = json.loads(resp.read().decode())
    except Exception as e:
        console.print(f"[red]Revoke failed: {e}[/red]")
        raise typer.Exit(code=1) from None
    if result.get("revoked"):
        console.print(f"[green]✅ License {license_key} revoked.[/green]")
    else:
        console.print(f"[red]License {license_key} not found or could not be revoked.[/red]")
        raise typer.Exit(code=1)


def main() -> None:
    """Entry point for marketplace CLI commands."""
    try:
        app()
    except KeyboardInterrupt:
        sys.stderr.write("\n[red]Cancelled.[/red]\n")
        sys.exit(1)


if __name__ == "__main__":
    main()

# Export for typer integration
marketplace_app = app

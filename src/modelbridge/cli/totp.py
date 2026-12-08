"""TOTP (2FA) CLI commands for ModelBridge."""

from __future__ import annotations

from pathlib import Path

import qrcode
import typer
from rich.panel import Panel
from rich.table import Table

from modelbridge.auth.totp import (
    TOTPConfig,
    build_provisioning_uri,
    generate_secret,
    secret_to_base32,
)
from modelbridge.cli.shared import app, console

totp_app = typer.Typer(name="totp", help="TOTP 2FA management commands.")
app.add_typer(totp_app, name="totp")


@totp_app.command("generate")
def totp_generate(
    account: str = typer.Argument(..., help="Account name/identifier (e.g., email or username)."),
    issuer: str = typer.Option("ModelBridge", "--issuer", help="Issuer name for the TOTP entry."),
    digits: int = typer.Option(6, "--digits", help="Number of digits in TOTP code."),
    period: int = typer.Option(30, "--period", help="Time period in seconds."),
    algorithm: str = typer.Option(
        "SHA1", "--algorithm", help="Hash algorithm (SHA1, SHA256, SHA512)."
    ),
    output_qr: Path | None = typer.Option(None, "--qr", help="Output QR code as PNG file."),  # noqa: B008
    output_uri: bool = typer.Option(False, "--uri", help="Print otpauth:// URI to stdout."),
    output_secret: bool = typer.Option(False, "--secret", help="Print Base32 secret to stdout."),
) -> None:
    """Generate a new TOTP secret and provisioning QR code.

    This command generates a cryptographically secure TOTP secret and outputs
    the information needed to configure an authenticator app (Google Authenticator,
    Authy, 1Password, Microsoft Authenticator, etc.).

    Examples:
        modelbridge totp generate "user@example.com"
        modelbridge totp generate "user@example.com" --qr qr.png --secret
    """
    config = TOTPConfig(
        issuer=issuer,
        digits=digits,
        period=period,
        algorithm=algorithm,
    )

    secret = generate_secret()
    secret_b32 = secret_to_base32(secret)
    uri = build_provisioning_uri(secret, account, config=config)

    # Output secret
    if output_secret:
        console.print(secret_b32)
    else:
        console.print(f"[bold]Secret (Base32):[/bold] {secret_b32}")

    # Output URI
    if output_uri:
        console.print(f"[bold]Provisioning URI:[/bold] {uri}")
    else:
        console.print(f"[bold]Provisioning URI:[/bold] {uri}")

    # Generate QR code
    if output_qr:
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_L,
            box_size=10,
            border=4,
        )
        qr.add_data(uri)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        with output_qr.open("wb") as f:
            img.save(f)
        console.print(f"[green]QR code saved to:[/green] {output_qr}")

    # Print summary table
    table = Table(title="TOTP Configuration")
    table.add_column("Parameter", style="cyan")
    table.add_column("Value", style="green")
    table.add_row("Account", account)
    table.add_row("Issuer", issuer)
    table.add_row("Algorithm", algorithm)
    table.add_row("Digits", str(digits))
    table.add_row("Period", f"{period}s")
    table.add_row("Secret (Base32)", secret_b32)
    console.print(table)

    # Print principal_id format for --totp-secret
    console.print(
        Panel(
            f"To enable TOTP for this token, use:\n"
            f"[cyan]--totp-secret token:<hash>={secret_b32}[/cyan]\n\n"
            f"Where [bold]token:<hash>[/bold] is the principal ID shown in API responses.",
            title="Next Steps",
            border_style="yellow",
        )
    )


@totp_app.command("verify")
def totp_verify(
    secret_b32: str = typer.Argument(..., help="Base32-encoded TOTP secret."),
    code: str = typer.Argument(..., help="TOTP code to verify (6 digits)."),
    digits: int = typer.Option(6, "--digits", help="Number of digits in TOTP code."),
    period: int = typer.Option(30, "--period", help="Time period in seconds."),
    algorithm: str = typer.Option("SHA1", "--algorithm", help="Hash algorithm."),
    window: int = typer.Option(1, "--window", help="Clock skew window (periods before/after)."),
) -> None:
    """Verify a TOTP code against a secret.

    Returns exit code 0 if valid, 1 if invalid.
    """
    from modelbridge.auth.totp import base32_to_secret, verify_totp

    try:
        secret = base32_to_secret(secret_b32)
    except Exception as e:
        console.print(f"[red]Invalid Base32 secret: {e}[/red]")
        raise typer.Exit(1) from e

    config = TOTPConfig(digits=digits, period=period, algorithm=algorithm)
    valid = verify_totp(secret, code, config=config, window=window)

    if valid:
        console.print("[green]✓ Valid TOTP code[/green]")
        raise typer.Exit(0)
    else:
        console.print("[red]✗ Invalid TOTP code[/red]")
        raise typer.Exit(1)


@totp_app.command("current")
def totp_current(
    secret_b32: str = typer.Argument(..., help="Base32-encoded TOTP secret."),
    digits: int = typer.Option(6, "--digits", help="Number of digits in TOTP code."),
    period: int = typer.Option(30, "--period", help="Time period in seconds."),
    algorithm: str = typer.Option("SHA1", "--algorithm", help="Hash algorithm."),
) -> None:
    """Show the current TOTP code for a secret.

    Useful for testing or manual verification.
    """
    from modelbridge.auth.totp import base32_to_secret, compute_totp

    try:
        secret = base32_to_secret(secret_b32)
    except Exception as e:
        console.print(f"[red]Invalid Base32 secret: {e}[/red]")
        raise typer.Exit(1) from e

    config = TOTPConfig(digits=digits, period=period, algorithm=algorithm)
    code = compute_totp(secret, config=config)

    console.print(f"Current TOTP code: [bold green]{code}[/bold green]")
    console.print("[dim]Code changes every 30 seconds[/dim]")

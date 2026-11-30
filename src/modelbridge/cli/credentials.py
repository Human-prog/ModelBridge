"""Credential store/retrieve/delete commands."""

from __future__ import annotations

import typer

from modelbridge.cli import _fail, console
from modelbridge.security import get_securecore
from modelbridge.security.redaction import redact_exception
from modelbridge.security.securecore import CredentialNotFoundError, VaultUnavailableError

credential_app = typer.Typer(
    help="Manage credentials stored in the OS-native vault.", no_args_is_help=True
)


@credential_app.command("store")
def credential_store(
    reference: str = typer.Argument(..., help="Credential reference id used by provider adapters."),
    value: str = typer.Argument(..., help="The credential value (never echoed)."),
) -> None:
    """Store a credential reference in the OS-native vault."""
    vault = get_securecore()
    if not vault.vault_available:
        _fail("no OS-native vault is available on this machine")
    try:
        vault.store_credential(value, reference)
    except VaultUnavailableError as exc:
        _fail(str(exc))
    except Exception as exc:  # broad; store failure must not leak the value
        _fail(f"credential store failed: {redact_exception(exc)}")
    console.print(f"Credential {reference!r} stored.")


@credential_app.command("retrieve")
def credential_retrieve(
    reference: str = typer.Argument(..., help="Credential reference id to look up in the vault."),
) -> None:
    """Retrieve a stored credential value from the OS-native vault."""
    vault = get_securecore()
    if not vault.vault_available:
        _fail("no OS-native vault is available on this machine")
    try:
        value = vault.get_credential(reference)
    except CredentialNotFoundError as exc:
        _fail(f"credential reference {reference!r} not found: {exc}")
    except VaultUnavailableError as exc:
        _fail(str(exc))
    except Exception as exc:  # broad; get failure must not leak the value
        _fail(f"credential retrieve failed: {redact_exception(exc)}")
    console.print(value)


@credential_app.command("delete")
def credential_delete(
    reference: str = typer.Argument(..., help="Credential reference id to delete."),
    yes: bool = typer.Option(False, "--yes", help="Skip confirmation prompt."),
) -> None:
    """Delete a credential from the OS-native vault (audited without exposing the value)."""
    if not yes:
        confirmed = typer.confirm(f"Delete credential {reference!r}?")
        if not confirmed:
            console.print("Cancelled.")
            return
    vault = get_securecore()
    if not vault.vault_available:
        _fail("no OS-native vault is available on this machine")
    try:
        vault.delete_credential(reference)
    except CredentialNotFoundError as exc:
        _fail(f"credential reference {reference!r} not found: {exc}")
    except VaultUnavailableError as exc:
        _fail(str(exc))
    except Exception as exc:  # broad; delete, VaultUnavailableError
        _fail(f"credential delete failed: {redact_exception(exc)}")
    console.print(f"Credential {reference!r} deleted.")

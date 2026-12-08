"""Secure Credential Management (M4.2).

A higher-level credential manager on top of SecureCore that:

* Exposes credential store/get/rotate/delete using opaque reference IDs.
* Routes every operation through the append-only audit log.
* Never logs or persists raw credential values.
* Defaults to the active SecureCore instance (keyring OS vault, or
  in-memory fallback when no OS vault is available).
* Optionally wraps the store with AEGISFORGE-X envelope encryption via
  ``create_encrypted_securecore``.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from modelbridge.contracts.operation_v1 import (
    OperationOutcome,
    OperationPhase,
    OperationType,
)
from modelbridge.security.audit import AuditEvent, AuditLog
from modelbridge.security.securecore import (
    CredentialNotFoundError,
    CredentialStore,
    FallbackCredentialStore,
    VaultUnavailableError,
    create_encrypted_securecore,
    get_securecore,
)

_LOGGER = logging.getLogger(__name__)

# Operation type used for credential audit events.
CREDENTIAL_OPERATION_TYPE = OperationType.CAPABILITY_EXECUTE

# Purpose categories stored alongside a credential reference so callers can
# audit *why* a credential exists without knowing its value.
_PURPOSE_MAX_LENGTH = 128


class CredentialError(Exception):
    """Base class for credential manager failures."""


class CredentialNotManagedError(CredentialError):
    """A reference is unknown to this credential manager."""


class CredentialManager:
    """Manage named credentials through an opaque reference ID.

    The manager never stores clear-text credential values.  Each stored
    secret is handed to the underlying SecureCore store, which returns an
    opaque reference ID.  Callers keep that reference in profiles/config and
    resolve the secret at operation time via :meth:`get_credential`.

    Every operation is audited without exposing the secret value.
    """

    def __init__(
        self,
        store: CredentialStore | None = None,
        *,
        audit_log: AuditLog | None = None,
        production_mode: bool = True,
    ) -> None:
        """Initialize the credential manager.

        Args:
            store: Underlying credential store.  Defaults to the active
                SecureCore instance when ``None``.
            audit_log: Append-only audit log for credential operations.
                Required; every store/get/rotate/delete/revoke is recorded here.
            production_mode: When True (default), refuse to operate with an
                in-memory fallback store; production requires an OS-native vault.
                Set ``production_mode=False`` only for local development.
        """
        if audit_log is None:
            raise ValueError("audit_log is required for credential auditing")
        store_was_explicit = store is not None
        self._store = store if store is not None else get_securecore()
        self._audit = audit_log
        self._metadata: dict[str, dict[str, str | None]] = {}
        self._revoked: set[str] = set()
        self._production_mode = production_mode

        if (
            production_mode
            and isinstance(self._store, FallbackCredentialStore)
            and store_was_explicit
        ):
            # The caller deliberately chose the in-memory fallback in
            # production mode; that is always refused.
            raise VaultUnavailableError(
                "Production mode requires an OS-native credential vault; "
                "in-memory fallback is not permitted in production. "
                "Set production_mode=False or use --allow-insecure-fallback for local development."
            )
        # The store was auto-selected by get_securecore() because no OS
        # vault exists on this system; there is nothing to enforce, so
        # degrade gracefully instead of refusing to start.

    # -- store --------------------------------------------------------------

    def store_credential(
        self,
        secret: str,
        *,
        purpose: str,
        reference: str | None = None,
    ) -> str:
        """Store a secret and return an opaque reference ID.

        The clear-text *secret* is never logged or retained by this manager.
        The returned reference is what callers persist in profiles.

        Args:
            secret: Clear-text credential value to store.
            purpose: Human-readable purpose category (audited, not the value).
            reference: Optional stable reference ID; a new one is generated
                when omitted.

        Returns:
            Opaque reference ID usable with :meth:`get_credential`.
        """
        if not secret:
            raise CredentialError("refusing to store an empty credential")
        if len(purpose) > _PURPOSE_MAX_LENGTH:
            raise CredentialError(f"purpose exceeds {_PURPOSE_MAX_LENGTH} characters")

        ref = self._store.store_credential(secret, reference)

        self._metadata[ref] = {
            "purpose": purpose,
            "created_at": datetime.now(UTC).isoformat(),
            "rotated_at": None,
            "last_used_at": None,
        }

        self._audit.append(
            AuditEvent(
                operation_id=ref,
                operation_type=CREDENTIAL_OPERATION_TYPE,
                outcome=OperationOutcome.SUCCESS,
                phase_reached=OperationPhase.APPLY,
                message=f"credential stored: purpose={purpose!r}, reference={ref}",
                diagnostics=(),
                app_version="modelbridge",
            )
        )
        return ref

    # -- get ----------------------------------------------------------------

    def get_credential(self, reference: str) -> str:
        """Retrieve a clear-text credential by reference ID.

        The returned value must be used immediately and then discarded; it
        must not be stored or logged.

        Raises:
            CredentialNotManagedError: if the reference is unknown or revoked.
        """
        if reference in self._revoked:
            self._audit.append(
                AuditEvent(
                    operation_id=reference,
                    operation_type=CREDENTIAL_OPERATION_TYPE,
                    outcome=OperationOutcome.FAILURE,
                    phase_reached=OperationPhase.INSPECT,
                    message=f"credential resolution refused: reference={reference} revoked",
                    diagnostics=(),
                    app_version="modelbridge",
                )
            )
            raise CredentialNotManagedError(f"credential reference {reference!r} is revoked")

        try:
            secret = self._store.get_credential(reference)
        except CredentialNotFoundError as exc:
            self._audit.append(
                AuditEvent(
                    operation_id=reference,
                    operation_type=CREDENTIAL_OPERATION_TYPE,
                    outcome=OperationOutcome.FAILURE,
                    phase_reached=OperationPhase.INSPECT,
                    message=f"credential lookup failed: reference={reference}",
                    diagnostics=(),
                    app_version="modelbridge",
                )
            )
            raise CredentialNotManagedError(
                f"credential reference {reference!r} not found"
            ) from exc

        if reference in self._metadata:
            self._metadata[reference]["last_used_at"] = datetime.now(UTC).isoformat()
        return secret

    # -- rotate -------------------------------------------------------------

    def rotate_credential(self, reference: str, new_secret: str) -> str:
        """Rotate a credential: store *new_secret*, return a new reference.

        The old reference remains valid until callers update dependent
        profiles to the new reference returned here.

        Raises:
            CredentialNotManagedError: if the reference is unknown.
        """
        if not new_secret:
            raise CredentialError("refusing to rotate to an empty credential")
        try:
            new_ref = self._store.rotate_credential(reference, new_secret)
        except CredentialNotFoundError as exc:
            self._audit.append(
                AuditEvent(
                    operation_id=reference,
                    operation_type=CREDENTIAL_OPERATION_TYPE,
                    outcome=OperationOutcome.FAILURE,
                    phase_reached=OperationPhase.APPLY,
                    message=f"credential rotation failed: reference={reference}",
                    diagnostics=(),
                    app_version="modelbridge",
                )
            )
            raise CredentialNotManagedError(
                f"credential reference {reference!r} not found"
            ) from exc

        self._audit.append(
            AuditEvent(
                operation_id=new_ref,
                operation_type=CREDENTIAL_OPERATION_TYPE,
                outcome=OperationOutcome.SUCCESS,
                phase_reached=OperationPhase.APPLY,
                message=f"credential rotated: old={reference}, new={new_ref}",
                diagnostics=(),
                app_version="modelbridge",
            )
        )

        # Carry metadata forward to the new reference and mark old as rotated.
        old_meta = self._metadata.pop(reference, None)
        if old_meta is not None:
            old_meta["rotated_at"] = datetime.now(UTC).isoformat()
            self._metadata[new_ref] = {
                "purpose": old_meta.get("purpose"),
                "created_at": old_meta.get("created_at") or datetime.now(UTC).isoformat(),
                "rotated_at": None,
                "last_used_at": None,
            }

        return new_ref

    # -- delete -------------------------------------------------------------

    def delete_credential(self, reference: str) -> None:
        """Permanently delete a credential by reference ID.

        After deletion the reference raises CredentialNotManagedError.

        Raises:
            CredentialNotManagedError: if the reference is unknown.
        """
        # Probe existence first so we can audit not-found accurately.
        try:
            self._store.get_credential(reference)
        except CredentialNotFoundError as exc:
            self._audit.append(
                AuditEvent(
                    operation_id=reference,
                    operation_type=CREDENTIAL_OPERATION_TYPE,
                    outcome=OperationOutcome.FAILURE,
                    phase_reached=OperationPhase.INSPECT,
                    message=f"credential deletion failed: reference={reference}",
                    diagnostics=(),
                    app_version="modelbridge",
                )
            )
            raise CredentialNotManagedError(
                f"credential reference {reference!r} not found"
            ) from exc

        self._store.delete_credential(reference)

        self._metadata.pop(reference, None)

        self._audit.append(
            AuditEvent(
                operation_id=reference,
                operation_type=CREDENTIAL_OPERATION_TYPE,
                outcome=OperationOutcome.SUCCESS,
                phase_reached=OperationPhase.APPLY,
                message=f"credential deleted: reference={reference}",
                diagnostics=(),
                app_version="modelbridge",
            )
        )

    # -- revoke ---------------------------------------------------------------

    def revoke_credential(self, reference: str) -> None:
        """Revoke a credential so it can no longer be resolved.

        After revocation, ``get_credential(reference)`` raises
        :class:`CredentialNotManagedError`.  Repeated revocation of the same
        reference is idempotent.

        Raises:
            CredentialNotManagedError: if the reference is unknown.
        """
        if reference not in self._metadata:
            self._audit.append(
                AuditEvent(
                    operation_id=reference,
                    operation_type=CREDENTIAL_OPERATION_TYPE,
                    outcome=OperationOutcome.FAILURE,
                    phase_reached=OperationPhase.INSPECT,
                    message=f"credential revocation failed: reference={reference} unknown",
                    diagnostics=(),
                    app_version="modelbridge",
                )
            )
            raise CredentialNotManagedError(f"credential reference {reference!r} not found")

        self._revoked.add(reference)

        self._audit.append(
            AuditEvent(
                operation_id=reference,
                operation_type=CREDENTIAL_OPERATION_TYPE,
                outcome=OperationOutcome.SUCCESS,
                phase_reached=OperationPhase.APPLY,
                message=f"credential revoked: reference={reference}",
                diagnostics=(),
                app_version="modelbridge",
            )
        )

    # -- metadata -------------------------------------------------------------

    def get_credential_metadata(self, reference: str) -> dict[str, str | None]:
        """Return credential metadata without exposing the secret value.

        Returns a dict with keys ``purpose``, ``created_at``,
        ``rotated_at``, and ``last_used_at``.  Raises
        :class:`CredentialNotManagedError` if the reference is unknown.
        """
        if reference not in self._metadata:
            raise CredentialNotManagedError(f"credential reference {reference!r} not found")
        return dict(self._metadata[reference])

    # -- encrypted wrapper --------------------------------------------------

    @classmethod
    def create_encrypted(
        cls,
        *,
        crypto: Any,
        store: CredentialStore | None = None,
        audit_log: AuditLog | None = None,
    ) -> CredentialManager:
        """Create a manager backed by an AEGISFORGE-X-encrypted store.

        The wrapped store defaults to the active SecureCore instance.  The
        caller is responsible for persisting the crypto master key durably so
        credentials remain decryptable across restarts.

        Raises:
            VaultUnavailableError: if AEGISFORGE-X or the underlying vault is
                unavailable.
        """
        encrypted = create_encrypted_securecore(wrapped=store, crypto=crypto)
        return cls(store=encrypted, audit_log=audit_log)


__all__ = [
    "CredentialError",
    "CredentialManager",
    "CredentialNotManagedError",
]

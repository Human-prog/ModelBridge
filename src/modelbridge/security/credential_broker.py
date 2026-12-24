"""Credential broker for secure vault access from sandboxed processes."""

from __future__ import annotations

import contextlib
import json
import logging
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol, cast

logger = logging.getLogger(__name__)


class CredentialError(Exception):
    """Base exception for credential broker errors."""

    pass


class CredentialNotFoundError(CredentialError):
    """Requested credential not found."""

    pass


class CredentialAccessDeniedError(CredentialError):
    """Access to credential denied by policy."""

    pass


class CredentialBrokerError(CredentialError):
    """Internal broker error."""

    pass


class CredentialType(Enum):
    """Types of credentials the broker can manage."""

    API_KEY = "api_key"
    OAUTH_TOKEN = "oauth_token"  # noqa: S105  # nosec: B105
    DATABASE_PASSWORD = "database_password"  # noqa: S105  # nosec: B105
    CERTIFICATE = "certificate"
    PRIVATE_KEY = "private_key"
    SSH_KEY = "ssh_key"
    GENERIC_SECRET = "generic_secret"  # noqa: S105  # nosec: B105


@dataclass
class CredentialRequest:
    """Request for a credential from the broker."""

    credential_id: str
    credential_type: CredentialType
    requester_id: str  # Sandbox/component ID
    purpose: str
    ttl_seconds: int = 300  # Time-to-live for returned credential
    scopes: list[str] = field(default_factory=list)


@dataclass
class CredentialResponse:
    """Response containing a credential."""

    credential_id: str
    credential_type: CredentialType
    value: str  # The actual credential value
    expires_at: float  # Unix timestamp
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class CredentialPolicy:
    """Policy controlling access to a credential."""

    credential_id: str
    allowed_requesters: frozenset[str] = frozenset(["*"])  # Component IDs or "*"
    allowed_scopes: frozenset[str] = frozenset()
    max_ttl_seconds: int = 3600
    require_approval: bool = False
    one_time_use: bool = False
    audit_all_access: bool = True


class VaultBackend(Protocol):
    """Abstract backend for credential storage."""

    def get_credential(self, credential_id: str) -> str | None:
        """Retrieve a credential by ID. Returns None if not found."""
        ...

    def store_credential(self, credential_id: str, value: str, metadata: dict[str, Any]) -> bool:
        """Store a credential. Returns True on success."""
        ...

    def delete_credential(self, credential_id: str) -> bool:
        """Delete a credential. Returns True on success."""
        ...

    def list_credentials(self, prefix: str = "") -> list[str]:
        """List credential IDs matching prefix."""
        ...


class InMemoryVaultBackend:
    """In-memory vault backend for testing."""

    def __init__(self) -> None:
        self._credentials: dict[str, tuple[str, dict[str, Any]]] = {}
        self._lock = threading.RLock()

    def get_credential(self, credential_id: str) -> str | None:
        with self._lock:
            entry = self._credentials.get(credential_id)
            return entry[0] if entry else None

    def store_credential(self, credential_id: str, value: str, metadata: dict[str, Any]) -> bool:
        with self._lock:
            self._credentials[credential_id] = (value, metadata)
            return True

    def delete_credential(self, credential_id: str) -> bool:
        with self._lock:
            if credential_id in self._credentials:
                del self._credentials[credential_id]
                return True
            return False

    def list_credentials(self, prefix: str = "") -> list[str]:
        with self._lock:
            return [cid for cid in self._credentials if cid.startswith(prefix)]


class WindowsCredentialManagerBackend:
    """Windows Credential Manager backend for production."""

    def __init__(self, target_prefix: str = "ModelBridge/") -> None:
        self._target_prefix = target_prefix

    def _get_target_name(self, credential_id: str) -> str:
        return f"{self._target_prefix}{credential_id}"

    def get_credential(self, credential_id: str) -> str | None:
        try:
            import win32cred

            target = self._get_target_name(credential_id)
            cred = win32cred.CredRead(target, win32cred.CRED_TYPE_GENERIC)
            if cred and cred.get("CredentialBlob"):
                return cast(bytes, cred["CredentialBlob"]).decode("utf-8")
        except Exception as e:
            logger.warning("Failed to read credential %s: %s", credential_id, e)
        return None

    def store_credential(self, credential_id: str, value: str, metadata: dict[str, Any]) -> bool:
        try:
            import win32cred

            target = self._get_target_name(credential_id)
            cred = {
                "Type": win32cred.CRED_TYPE_GENERIC,
                "TargetName": target,
                "CredentialBlob": value.encode("utf-8"),
                "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
                "UserName": "ModelBridge",
                "Comment": json.dumps(metadata),
            }
            win32cred.CredWrite(cred, 0)
            return True
        except Exception as e:
            logger.error("Failed to store credential %s: %s", credential_id, e)
        return False

    def delete_credential(self, credential_id: str) -> bool:
        try:
            import win32cred

            target = self._get_target_name(credential_id)
            win32cred.CredDelete(target, win32cred.CRED_TYPE_GENERIC)
            return True
        except Exception as e:
            logger.error("Failed to delete credential %s: %s", credential_id, e)
        return False

    def list_credentials(self, prefix: str = "") -> list[str]:
        try:
            import win32cred

            all_creds = win32cred.CredEnumerate()
            prefix_full = self._target_prefix + prefix
            return [
                c["TargetName"][len(self._target_prefix) :]
                for c in all_creds
                if c["TargetName"].startswith(prefix_full)
            ]
        except Exception:
            return []


class LinuxKeyringBackend:
    """Linux keyring/backend for production (stub)."""

    def get_credential(self, credential_id: str) -> str | None:
        raise NotImplementedError("Linux keyring backend not yet implemented")

    def store_credential(self, credential_id: str, value: str, metadata: dict[str, Any]) -> bool:
        raise NotImplementedError("Linux keyring backend not yet implemented")

    def delete_credential(self, credential_id: str) -> bool:
        raise NotImplementedError("Linux keyring backend not yet implemented")

    def list_credentials(self, prefix: str = "") -> list[str]:
        raise NotImplementedError("Linux keyring backend not yet implemented")


@dataclass
class AuditEntry:
    """Audit log entry for credential access."""

    timestamp: float
    action: str  # "request", "grant", "deny", "revoke", "store", "delete"
    credential_id: str
    requester_id: str
    success: bool
    reason: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class CredentialBroker:
    """
    Secure credential broker for sandboxed processes.

    Runs as a separate process with privileged vault access.
    Sandboxed components request credentials via IPC with capability checks.
    """

    def __init__(
        self,
        vault: VaultBackend,
        policies: dict[str, CredentialPolicy] | None = None,
        audit_sink: Any | None = None,
    ) -> None:
        self._vault = vault
        self._policies = policies or {}
        self._audit_sink = audit_sink
        self._lock = threading.RLock()
        self._active_credentials: dict[
            str, tuple[str, float]
        ] = {}  # credential_id -> (requester_id, expires_at)
        self._one_time_used: set[str] = set()
        self._audit_log: list[AuditEntry] = []

    def request_credential(self, request: CredentialRequest) -> CredentialResponse:
        """Request a credential. Enforces policy and returns time-limited credential."""
        with self._lock:
            # Check if credential exists
            value = self._vault.get_credential(request.credential_id)
            if value is None:
                self._audit(
                    "request",
                    request.credential_id,
                    request.requester_id,
                    False,
                    "Credential not found",
                )
                raise CredentialNotFoundError(f"Credential not found: {request.credential_id}")

            # Check policy
            policy = self._policies.get(request.credential_id)
            if policy:
                # Check requester allowed
                if (
                    "*" not in policy.allowed_requesters
                    and request.requester_id not in policy.allowed_requesters
                ):
                    self._audit(
                        "request",
                        request.credential_id,
                        request.requester_id,
                        False,
                        "Requester not allowed by policy",
                    )
                    raise CredentialAccessDeniedError(
                        f"Requester {request.requester_id} not allowed"
                    )

                # Check scopes
                if policy.allowed_scopes and not any(
                    s in policy.allowed_scopes for s in request.scopes
                ):
                    self._audit(
                        "request",
                        request.credential_id,
                        request.requester_id,
                        False,
                        "Scope not allowed by policy",
                    )
                    raise CredentialAccessDeniedError("Requested scopes not allowed")

                # Check TTL
                if request.ttl_seconds > policy.max_ttl_seconds:
                    request.ttl_seconds = policy.max_ttl_seconds

                # Check one-time use
                if policy.one_time_use and request.credential_id in self._one_time_used:
                    self._audit(
                        "request",
                        request.credential_id,
                        request.requester_id,
                        False,
                        "One-time credential already used",
                    )
                    raise CredentialAccessDeniedError("Credential already used (one-time)")

            # Check if already active for this requester
            if request.credential_id in self._active_credentials:
                active_requester, expires_at = self._active_credentials[request.credential_id]
                if active_requester == request.requester_id and expires_at > time.time():
                    # Return existing active credential
                    self._audit(
                        "request",
                        request.credential_id,
                        request.requester_id,
                        True,
                        "Returned existing active credential",
                    )
                    return CredentialResponse(
                        credential_id=request.credential_id,
                        credential_type=request.credential_type,
                        value=value,
                        expires_at=expires_at,
                        metadata={"reused": True},
                    )

            # Grant new credential
            expires_at = time.time() + request.ttl_seconds
            self._active_credentials[request.credential_id] = (request.requester_id, expires_at)

            if policy and policy.one_time_use:
                self._one_time_used.add(request.credential_id)

            self._audit(
                "grant",
                request.credential_id,
                request.requester_id,
                True,
                f"Granted for {request.ttl_seconds}s",
            )

            return CredentialResponse(
                credential_id=request.credential_id,
                credential_type=request.credential_type,
                value=value,
                expires_at=expires_at,
                metadata={"purpose": request.purpose, "scopes": request.scopes},
            )

    def revoke_credential(self, credential_id: str, requester_id: str) -> bool:
        """Revoke an active credential."""
        with self._lock:
            if credential_id in self._active_credentials:
                active_requester, _ = self._active_credentials[credential_id]
                if active_requester == requester_id or requester_id == "admin":
                    del self._active_credentials[credential_id]
                    self._audit("revoke", credential_id, requester_id, True, "Revoked by requester")
                    return True
                self._audit("revoke", credential_id, requester_id, False, "Not owner")
            return False

    def store_credential(
        self,
        credential_id: str,
        value: str,
        credential_type: CredentialType,
        metadata: dict[str, Any] | None = None,
        policy: CredentialPolicy | None = None,
    ) -> bool:
        """Store a new credential with optional policy."""
        with self._lock:
            meta = metadata or {}
            meta["type"] = credential_type.value
            meta["created_at"] = time.time()

            result = self._vault.store_credential(credential_id, value, meta)
            if result and policy:
                self._policies[credential_id] = policy

            self._audit(
                "store", credential_id, "admin", result, None if result else "Vault write failed"
            )
            return result

    def delete_credential(self, credential_id: str, requester_id: str = "admin") -> bool:
        """Delete a credential."""
        with self._lock:
            result = self._vault.delete_credential(credential_id)
            if result:
                self._policies.pop(credential_id, None)
                self._active_credentials.pop(credential_id, None)
                self._one_time_used.discard(credential_id)
            self._audit(
                "delete",
                credential_id,
                requester_id,
                result,
                None if result else "Vault delete failed",
            )
            return result

    def list_credentials(self, prefix: str = "") -> list[str]:
        """List available credentials."""
        return self._vault.list_credentials(prefix)

    def get_policy(self, credential_id: str) -> CredentialPolicy | None:
        """Get policy for a credential."""
        return self._policies.get(credential_id)

    def set_policy(self, credential_id: str, policy: CredentialPolicy) -> None:
        """Set/update policy for a credential."""
        with self._lock:
            self._policies[credential_id] = policy

    def cleanup_expired(self) -> int:
        """Remove expired active credentials. Returns count cleaned."""
        with self._lock:
            now = time.time()
            expired = [cid for cid, (_, exp) in self._active_credentials.items() if exp <= now]
            for cid in expired:
                del self._active_credentials[cid]
            return len(expired)

    def _audit(
        self, action: str, credential_id: str, requester_id: str, success: bool, reason: str | None
    ) -> None:
        entry = AuditEntry(
            timestamp=time.time(),
            action=action,
            credential_id=credential_id,
            requester_id=requester_id,
            success=success,
            reason=reason,
        )
        self._audit_log.append(entry)
        if self._audit_sink:
            with contextlib.suppress(Exception):
                self._audit_sink(entry)

    def get_audit_log(self) -> list[AuditEntry]:
        """Get audit log entries."""
        with self._lock:
            return list(self._audit_log)


class CredentialBrokerClient:
    """Client for communicating with credential broker via IPC."""

    def __init__(
        self,
        send_fn: Any,
        recv_fn: Any,
        requester_id: str,
        timeout: float = 10.0,
    ) -> None:
        self._send = send_fn
        self._recv = recv_fn
        self._requester_id = requester_id
        self._timeout = timeout
        self._lock = threading.Lock()
        self._pending: dict[str, threading.Event] = {}
        self._responses: dict[str, dict[str, Any]] = {}

    def request(
        self,
        credential_id: str,
        credential_type: CredentialType,
        purpose: str,
        ttl_seconds: int = 300,
        scopes: list[str] | None = None,
    ) -> CredentialResponse:
        """Request a credential from the broker."""
        request_id = str(uuid.uuid4())
        request = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": "request_credential",
            "params": {
                "credential_id": credential_id,
                "credential_type": credential_type.value,
                "requester_id": self._requester_id,
                "purpose": purpose,
                "ttl_seconds": ttl_seconds,
                "scopes": scopes or [],
            },
        }

        event = threading.Event()
        with self._lock:
            self._pending[request_id] = event

        try:
            self._send(request)
            event.wait(self._timeout)

            with self._lock:
                response = self._responses.pop(request_id, None)
                self._pending.pop(request_id, None)

            if response is None:
                raise CredentialBrokerError("Request timed out")

            if "error" in response:
                error = response["error"]
                raise CredentialAccessDeniedError(error.get("message", "Access denied"))

            result = response.get("result", {})
            return CredentialResponse(
                credential_id=result["credential_id"],
                credential_type=CredentialType(result["credential_type"]),
                value=result["value"],
                expires_at=result["expires_at"],
                metadata=result.get("metadata", {}),
            )
        except Exception:
            with self._lock:
                self._pending.pop(request_id, None)
                self._responses.pop(request_id, None)
            raise

    def handle_response(self, response: dict[str, Any]) -> None:
        """Handle incoming response (call from receiver loop)."""
        request_id = response.get("id")
        if request_id:
            with self._lock:
                self._responses[request_id] = response
                if request_id in self._pending:
                    self._pending[request_id].set()


def create_credential_broker(
    vault: VaultBackend | None = None,
    test_mode: bool = False,
) -> CredentialBroker:
    """Factory function to create a CredentialBroker."""
    if vault is None:
        if test_mode:
            vault = InMemoryVaultBackend()
        elif sys.platform == "win32":
            vault = WindowsCredentialManagerBackend()
        else:
            vault = LinuxKeyringBackend()
    return CredentialBroker(vault)

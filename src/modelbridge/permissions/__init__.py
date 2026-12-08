"""ModelBridge permissions and authorization enforcement.

Phase 15: backend-enforced authorization and honest security posture checks.

Deliverables:
  - permission model for CLI/API/dashboard actions (allow / ask / deny
    extended with scopes)
  - approval records
  - sensitive operations require authorization independent of the caller
  - read-only system posture diagnostics via supported OS interfaces
  - security test suite
  - updated threat model

Acceptance criteria:
  - Authorization is enforced in the backend; bypass attempts through the
    API or dashboard fail (tests)
  - Sensitive actions are audited together with their approvals
  - Posture checks are read-only, state exactly what they cannot see, and
    claim no malware guarantees; no kernel driver
  - docs/security/ trust boundaries are updated to match the implementation
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any


class Permission(Enum):
    """Permission decision for an action.

    ALLOW - the action is permitted without further approval
    ASK - the action requires explicit approval before execution
    DENY - the action is forbidden
    """

    ALLOW = "allow"
    ASK = "ask"
    DENY = "deny"


class Scope(Enum):
    """Authorization scopes for sensitive operations."""

    READ = "read"  # Read-only operations
    WRITE = "write"  # Write operations (config changes, profile switches)
    ADMIN = "admin"  # Administrative operations (rollback, migrations)
    CREDENTIAL = "credential"  # Credential/secret operations
    NETWORK = "network"  # Network operations (remote API calls)
    EXECUTE = "execute"  # Capability execution (running a registered handler)


@dataclass
class AuthorizationRequest:
    """A request for authorization to perform an action.

    Attributes:
        action: The action being requested (e.g., "profile.switch", "model.download")
        scopes: The authorization scopes required for this action
        caller: The entity requesting the action (CLI, API, dashboard)
        context: Additional context for the authorization decision
    """

    action: str
    scopes: set[Scope]
    caller: str
    context: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "scopes": [s.value for s in self.scopes],
            "caller": self.caller,
            "context": self.context,
        }


@dataclass
class ApprovalRecord:
    """An approval record for a sensitive operation.

    Attributes:
        request: The original authorization request
        decision: The authorization decision (ALLOW/ASK/DENY)
        approved_by: Who approved the action (user, system, policy)
        approved_at: Timestamp when the approval was granted
        expires_at: Optional timestamp when the approval expires
        revoked: Whether the approval has been revoked
    """

    request: AuthorizationRequest
    decision: Permission
    approved_by: str
    approved_at: str
    expires_at: str | None = None
    revoked: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "request": self.request.to_dict(),
            "decision": self.decision.value,
            "approved_by": self.approved_by,
            "approved_at": self.approved_at,
            "expires_at": self.expires_at,
            "revoked": self.revoked,
        }


class AuthorizationEngine:
    """Backend-enforced authorization engine.

    Enforces permission decisions for CLI/API/dashboard actions. Sensitive
    operations require authorization independent of the caller. All
    authorization decisions are audited together with their approvals.
    """

    def __init__(self, approvals_path: Path | None = None):
        self.approvals_path = approvals_path
        self._approvals: list[ApprovalRecord] = []
        self._policy: dict[str, tuple[Permission, set[Scope]]] = {}
        self._load_approvals()

    def _load_approvals(self) -> None:
        """Load existing approval records from disk."""
        if self.approvals_path is None or not self.approvals_path.exists():
            return
        try:
            with open(self.approvals_path, encoding="utf-8") as f:
                data = json.load(f)
            for item in data.get("approvals", []):
                request = AuthorizationRequest(
                    action=item["request"]["action"],
                    scopes={Scope(s) for s in item["request"]["scopes"]},
                    caller=item["request"]["caller"],
                    context=item["request"].get("context", {}),
                )
                self._approvals.append(
                    ApprovalRecord(
                        request=request,
                        decision=Permission(item["decision"]),
                        approved_by=item["approved_by"],
                        approved_at=item["approved_at"],
                        expires_at=item.get("expires_at"),
                        revoked=item.get("revoked", False),
                    )
                )
        except (json.JSONDecodeError, KeyError, TypeError):
            self._approvals = []

    def _save_approvals(self) -> None:
        """Save approval records to disk."""
        if self.approvals_path is None:
            return
        self.approvals_path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "approvals": [a.to_dict() for a in self._approvals],
        }
        with open(self.approvals_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    def register_policy(
        self,
        action: str,
        decision: Permission,
        scopes: set[Scope] | None = None,
    ) -> None:
        """Register an authorization policy for an action.

        Args:
            action: The action name (e.g., "profile.switch")
            decision: The default permission decision
            scopes: The required scopes for this action
        """
        self._policy[action] = (decision, scopes or set())

    def check_authorization(self, request: AuthorizationRequest) -> Permission:
        """Check if an action is authorized.

        Args:
            request: The authorization request to check.

        Returns:
            The permission decision (ALLOW/ASK/DENY).
        """
        # Check registered policy first
        if request.action in self._policy:
            decision, required_scopes = self._policy[request.action]
            # Check if the caller has the required scopes
            if required_scopes and not required_scopes.issubset(request.scopes):
                return Permission.DENY
            return decision

        # Default: ASK for sensitive actions, ALLOW for read-only
        if (
            Scope.CREDENTIAL in request.scopes
            or Scope.ADMIN in request.scopes
            or Scope.EXECUTE in request.scopes
        ):
            return Permission.ASK
        if Scope.WRITE in request.scopes:
            return Permission.ASK
        return Permission.ALLOW

    def authorize(self, request: AuthorizationRequest) -> ApprovalRecord:
        """Authorize an action and record the decision.

        Args:
            request: The authorization request.

        Returns:
            The approval record with the decision.

        Raises:
            PermissionError: If the action is denied.
        """
        decision = self.check_authorization(request)

        if decision == Permission.DENY:
            record = ApprovalRecord(
                request=request,
                decision=decision,
                approved_by="system",
                approved_at=datetime.now(UTC).isoformat(),
            )
            self._approvals.append(record)
            self._save_approvals()
            raise PermissionError(f"Action '{request.action}' is denied by authorization policy")

        if decision == Permission.ASK:
            # In a real system, this would prompt the user for approval.
            # For now, we record it as pending and require explicit approval.
            record = ApprovalRecord(
                request=request,
                decision=decision,
                approved_by="pending",
                approved_at=datetime.now(UTC).isoformat(),
            )
            self._approvals.append(record)
            self._save_approvals()
            raise PermissionError(f"Action '{request.action}' requires explicit approval")

        # ALLOW
        record = ApprovalRecord(
            request=request,
            decision=decision,
            approved_by="policy",
            approved_at=datetime.now(UTC).isoformat(),
        )
        self._approvals.append(record)
        self._save_approvals()
        return record

    def approve_request(
        self,
        action: str,
        approved_by: str = "user",
    ) -> ApprovalRecord | None:
        """Approve a pending ASK request.

        Args:
            action: The action name to approve.
            approved_by: Who is approving the action.

        Returns:
            The updated approval record, or None if no pending request found.
        """
        for record in self._approvals:
            if (
                record.request.action == action
                and record.decision == Permission.ASK
                and not record.revoked
            ):
                record.decision = Permission.ALLOW
                record.approved_by = approved_by
                record.approved_at = datetime.now(UTC).isoformat()
                self._save_approvals()
                return record
        return None

    def revoke_approval(self, action: str) -> bool:
        """Revoke an approval for an action.

        Args:
            action: The action name to revoke.

        Returns:
            True if an approval was revoked, False otherwise.
        """
        for record in self._approvals:
            if record.request.action == action and not record.revoked:
                record.revoked = True
                self._save_approvals()
                return True
        return False

    def get_approvals(self) -> list[ApprovalRecord]:
        """Get all approval records."""
        return list(self._approvals)


@dataclass
class PostureCheck:
    """A read-only system posture check result.

    Attributes:
        check_name: The name of the check.
        passed: Whether the check passed.
        details: Human-readable details about the check.
        cannot_see: What this check cannot see (honest limitation statement).
    """

    check_name: str
    passed: bool
    details: str
    cannot_see: str = ""


def check_filesystem_readonly(path: Path) -> PostureCheck:
    """Check if a path is readable without requiring write access.

    This is a read-only posture check - it never modifies the filesystem.

    Args:
        path: The path to check.

    Returns:
        A PostureCheck result.
    """
    path = Path(path)
    exists = path.exists()
    is_readable = os.access(path, os.R_OK) if exists else False
    is_writable = os.access(path, os.W_OK) if exists else False

    return PostureCheck(
        check_name="filesystem_readonly",
        passed=exists and is_readable,
        details=f"Path '{path}' exists: {exists}, readable: {is_readable}, writable: {is_writable}",
        cannot_see="Cannot determine if path is protected by ACLs beyond basic permission bits",
    )


def check_network_access(host: str, port: int, timeout: float = 2.0) -> PostureCheck:
    """Check network access to a host:port (read-only probe).

    This is a read-only posture check - it only probes connectivity,
    never sends data or modifies state.

    Args:
        host: The hostname to check.
        port: The port to check.
        timeout: Connection timeout in seconds.

    Returns:
        A PostureCheck result.
    """
    import socket

    try:
        with socket.create_connection((host, port), timeout=timeout):
            # Just check connectivity, don't send or receive data
            pass
        return PostureCheck(
            check_name="network_access",
            passed=True,
            details=f"Network access to {host}:{port} is available",
            cannot_see="Cannot determine application-level protocol or authentication requirements",
        )
    except (TimeoutError, OSError) as e:
        return PostureCheck(
            check_name="network_access",
            passed=False,
            details=f"Network access to {host}:{port} is not available: {e}",
            cannot_see="Cannot determine if the host is down or if a firewall is blocking access",
        )


def check_os_interface(interface_name: str) -> PostureCheck:
    """Check if an OS interface is available (read-only).

    This is a read-only posture check that uses supported OS interfaces
    without requiring kernel drivers or privileged access.

    Args:
        interface_name: The name of the OS interface to check.

    Returns:
        A PostureCheck result.
    """
    import platform

    system = platform.system()
    available = False
    details = ""

    if system == "Windows":
        # Check if we can access Windows API via ctypes
        try:
            import ctypes

            windll = getattr(ctypes, "windll", None)
            if windll is not None:
                windll.kernel32.GetVersion()
                available = True
                details = "Windows API (kernel32) is accessible"
            else:
                details = "Windows API (kernel32) is not available"
        except Exception as e:
            details = f"Windows API is not accessible: {e}"
    elif system in ("Linux", "Darwin"):
        # Check if we can read /proc or sysfs
        if system == "Linux":
            proc_path = Path("/proc/version")
            available = proc_path.exists()
            details = f"Linux /proc interface {'available' if available else 'not available'}"
        else:
            # macOS - check sysctl
            try:
                import subprocess

                result = subprocess.run(
                    ["/usr/sbin/sysctl", "kern.osrelease"],  # nosec - B607: sysctl is a standard macOS utility
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                )
                available = result.returncode == 0
                details = f"macOS sysctl interface {'available' if available else 'not available'}"
            except Exception as e:
                details = f"macOS sysctl interface is not accessible: {e}"
    else:
        details = f"Unsupported platform: {system}"

    return PostureCheck(
        check_name=f"os_interface:{interface_name}",
        passed=available,
        details=details,
        cannot_see="Cannot determine kernel state or require kernel driver access",
    )


def posture_diagnostics() -> dict[str, Any]:
    """Run all read-only posture diagnostics.

    Returns:
        A dict with posture check results. All checks are read-only and
        make no claims about malware guarantees.
    """
    import platform

    checks: list[PostureCheck] = []

    # Check state directory readability
    state_dir = Path.home() / ".modelbridge"
    checks.append(check_filesystem_readonly(state_dir))

    # Check network access to common endpoints
    checks.append(check_network_access("127.0.0.1", 11434, timeout=1.0))

    # Check OS interface availability
    checks.append(check_os_interface("kernel"))

    return {
        "platform": platform.system(),
        "python_version": platform.version(),
        "checks": [
            {
                "check_name": c.check_name,
                "passed": c.passed,
                "details": c.details,
                "cannot_see": c.cannot_see,
            }
            for c in checks
        ],
        "all_passed": all(c.passed for c in checks),
        "no_kernel_driver": True,
        "no_malware_guarantee": True,
        "read_only": True,
    }

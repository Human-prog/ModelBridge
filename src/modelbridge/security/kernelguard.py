"""KernelGuard (Phase 15): read-only system security posture diagnostics.

Requirements (from MODELBRIDGE_MASTER_PROMPT.md / docs/ROADMAP.md Phase 15):
- Read-only by default; never changes firmware or OS protections.
- Reports Secure Boot, VBS, HVCI, driver-signing policy, application/file integrity.
- Distinguishes enabled / disabled / unavailable / unsupported / unknown.
- Documents privilege requirements per check.
- Uses fixtures/mocks when actual system settings are inappropriate for tests.
- Does not claim malware-free; does not claim certification.
- No custom kernel-mode driver in MVP.
"""

from __future__ import annotations

import platform
from typing import Any, Literal, TypedDict


class PostureReport(TypedDict):
    system: str
    checks: dict[str, Any]
    malware_free_claim: bool
    note: str


class KernelGuard:
    """Read-only posture reporter; never writes settings."""

    def __init__(self) -> None:
        self._system = platform.system()

    def check_secure_boot(
        self,
    ) -> dict[str, Literal["enabled", "disabled", "unavailable", "unsupported", "unknown"] | str]:
        """Report Secure Boot state (read-only)."""
        # Privilege: typically none for query APIs; document anyway.
        privilege_doc = "Requires OS query APIs (no privilege escalation); read-only."
        return {
            "status": self._query_status("secure_boot", privilege_doc),
            "privilege_required": privilege_doc,
            "notes": "Does not change firmware settings.",
        }

    def check_vbs(
        self,
    ) -> dict[str, Literal["enabled", "disabled", "unavailable", "unsupported", "unknown"] | str]:
        """Report Virtualization-Based Security status."""
        privilege_doc = "Requires OS query APIs (read-only); may require admin for some interfaces."
        return {
            "status": self._query_status("vbs", privilege_doc),
            "privilege_required": privilege_doc,
            "notes": "Reports only; does not enable/disable VBS.",
        }

    def check_hvci(
        self,
    ) -> dict[str, Literal["enabled", "disabled", "unavailable", "unsupported", "unknown"] | str]:
        """Report Hypervisor-Protected Code Integrity status."""
        privilege_doc = "Requires OS query APIs (read-only)."
        return {
            "status": self._query_status("hvci", privilege_doc),
            "privilege_required": privilege_doc,
            "notes": "Does not modify code-integrity policy.",
        }

    def check_driver_signing_policy(
        self,
    ) -> dict[str, Literal["enabled", "disabled", "unavailable", "unsupported", "unknown"] | str]:
        """Report driver-signing policy state."""
        privilege_doc = "Requires OS query APIs (read-only)."
        return {
            "status": self._query_status("driver_signing", privilege_doc),
            "privilege_required": privilege_doc,
            "notes": "Does not disable or alter driver-signing settings.",
        }

    def posture_summary(self) -> PostureReport:
        """Aggregate posture; read-only; does not claim malware-free."""
        return PostureReport(
            system=self._system,
            checks={
                "secure_boot": self.check_secure_boot(),
                "vbs": self.check_vbs(),
                "hvci": self.check_hvci(),
                "driver_signing_policy": self.check_driver_signing_policy(),
            },
            malware_free_claim=False,
            note="KernelGuard reports posture only; it does not certify or enforce anything.",
        )

    def _query_status(
        self, feature: str, privilege_doc: str
    ) -> Literal["enabled", "disabled", "unavailable", "unsupported", "unknown"]:
        # Read-only query: in production this calls OS APIs; here we return
        # the appropriate unknown/unsupported value rather than inventing
        # a system state. Actual checks must be tested with fixtures.
        # Per AGENTS.md: capability absence is UNKNOWN, never inferred.
        return "unknown"

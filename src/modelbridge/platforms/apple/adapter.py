"""Apple platform adapter for macOS integration.

Phase: Apple Dev integration.

Provides detection and configuration for macOS systems including:
- Apple Silicon (arm64) vs Intel (x86_64) detection
- macOS version reporting
- Available memory reporting for model sizing recommendations
- macOS Keychain integration via keyring (SecureCore)
- AppleScript automation support via osascript
- macOS application configuration paths

This adapter does NOT modify system configuration files directly - it reports
system state and provides helpers for Apple-specific integrations. All
credential storage goes through SecureCore (Phase 8) with optional
AEGISFORGE-X envelope encryption (Phase MB-1).
"""

from __future__ import annotations

import platform
import subprocess
from datetime import UTC, datetime
from typing import Any, ClassVar

from modelbridge.contracts.operation_v1 import (
    BackupReference,
    ConfigurationPlan,
    OperationOutcome,
    OperationPhase,
    OperationResult,
    OperationType,
    ValidationResult,
    VerificationCheck,
    VerificationDepth,
    VerificationResult,
)
from modelbridge.contracts.platform_v1 import (
    ConfigurationMechanism,
    ConfigurationSummary,
    DetectionStatus,
    PlatformDescriptor,
    PlatformDetection,
    PlatformFeature,
)
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.contracts.provider_v1 import CapabilityState
from modelbridge.platforms.base import PlatformAdapter


class ApplePlatformAdapter(PlatformAdapter):
    """Platform adapter for macOS / Apple systems.

    Detects and reports macOS system state including:
    - Architecture (Apple Silicon arm64 vs Intel x86_64)
    - macOS version
    - Available memory (for model sizing recommendations)
    - Keychain availability (via keyring/SecureCore)
    - AppleScript automation support via osascript
    - macOS application configuration paths

    This adapter does NOT modify system configuration files directly - it reports
    system state and provides helpers for Apple-specific integrations. All
    credential storage goes through SecureCore (Phase 8) with optional
    AEGISFORGE-X envelope encryption (Phase MB-1).
    """

    platform_id: ClassVar[str] = "apple"
    display_name: ClassVar[str] = "Apple macOS"

    def __init__(self) -> None:
        self._system = platform.system()
        self._machine = platform.machine()
        self._is_apple_silicon = self._is_apple_silicon_machine()
        self._macos_version = self._get_macos_version()
        self._memory_gb = self._get_memory_gb()

    def _is_apple_silicon_machine(self) -> bool:
        """Return True if running on Apple Silicon (arm64 on macOS)."""
        if self._system != "Darwin":
            return False
        return self._machine == "arm64"

    def _get_macos_version(self) -> str | None:
        """Return macOS version string, or None if not on macOS."""
        if self._system != "Darwin":
            return None
        try:
            # nosec: S607 - sw_vers is macOS system utility
            sw_vers_cmd = ["sw_vers", "-productVersion"]
            result = subprocess.run(sw_vers_cmd, capture_output=True, text=True, timeout=5)  # noqa: S603
            if result.returncode == 0:
                return result.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
        # Fallback to platform.release()
        return platform.release()

    def _get_memory_gb(self) -> float | None:
        """Return available memory in GB, or None if unreadable."""
        try:
            import psutil

            mem = psutil.virtual_memory()
            total: int = mem.total
            return round(total / (1024**3), 1)
        except ImportError:
            # Try reading /proc/meminfo (Linux only) or sysctl (macOS)
            if self._system == "Darwin":
                try:
                    # nosec: S607 - sysctl is macOS system utility
                    sysctl_cmd = ["sysctl", "-n", "hw.memsize"]
                    result = subprocess.run(sysctl_cmd, capture_output=True, text=True, timeout=5)  # noqa: S603
                    if result.returncode == 0:
                        bytes_total = int(result.stdout.strip())
                        return round(bytes_total / (1024**3), 1)
                except (OSError, subprocess.SubprocessError, ValueError):
                    pass
        return None

    def _run_applescript(self, script: str) -> str | None:
        """Run an AppleScript command and return stdout, or None on failure."""
        if self._system != "Darwin":
            return None
        try:
            # nosec: S607,S603 - osascript is macOS system utility
            osa_cmd = ["osascript", "-e", script]
            result = subprocess.run(osa_cmd, capture_output=True, text=True, timeout=10)  # noqa: S603
            if result.returncode == 0:
                return result.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
        return None

    def detect(self) -> PlatformDetection:
        """Report whether macOS is installed and its configuration state."""
        notes: list[str] = []
        if self._system == "Darwin":
            arch = "Apple Silicon" if self._is_apple_silicon else "Intel"
            notes.append(f"macOS {self._macos_version} ({arch})")
            if self._memory_gb is not None:
                notes.append(f"{self._memory_gb} GB memory")
        else:
            notes.append(f"Not running on macOS (platform: {self._system})")

        return PlatformDetection(
            status=DetectionStatus.DETECTED
            if self._system == "Darwin"
            else DetectionStatus.NOT_INSTALLED,
            checked_at=datetime.now(UTC),
            version=self._macos_version,
            notes=tuple(notes),
        )

    def describe(self) -> PlatformDescriptor:
        """Return the platform's capability card."""
        features: dict[PlatformFeature, CapabilityState] = {
            PlatformFeature.PROVIDER_SWITCH: CapabilityState.UNSUPPORTED,
            PlatformFeature.MODEL_SELECT: CapabilityState.UNSUPPORTED,
            PlatformFeature.CUSTOM_ENDPOINT: CapabilityState.UNSUPPORTED,
            PlatformFeature.CONNECTION_VERIFY: CapabilityState.UNKNOWN,
            PlatformFeature.AUTOMATED_APPLY: CapabilityState.UNSUPPORTED,
            PlatformFeature.AUTOMATED_ROLLBACK: CapabilityState.UNSUPPORTED,
        }

        limitations: list[str] = []
        if self._system != "Darwin":
            limitations.append("Not running on macOS")
        if not self._is_apple_silicon and self._system == "Darwin":
            limitations.append("Intel Mac - Apple Silicon optimizations not available")
        if self._memory_gb is None:
            limitations.append("Memory information unavailable")

        return PlatformDescriptor(
            platform_id=self.platform_id,
            display_name=self.display_name,
            version=self._macos_version,
            config_mechanism=ConfigurationMechanism.NONE,
            features=features,
            accepted_provider_types=frozenset(),
            required_model_capabilities=frozenset(),
            limitations=tuple(limitations),
        )

    def inspect_configuration(self) -> ConfigurationSummary:
        """Return read-only configuration summary (macOS has no config file)."""
        return ConfigurationSummary(
            mechanism=ConfigurationMechanism.NONE,
            primary_path=None,
            additional_paths=(),
            exists=False,
            readable=False,
            writable=False,
            last_modified=None,
            active_model_ref=None,
            notes=(
                "macOS does not have a single model-provider configuration file. "
                "Use provider-specific configuration (Ollama, OpenCode, etc.) instead.",
            ),
        )

    def plan_configuration(self, profile: ConnectionProfile) -> ConfigurationPlan:
        """macOS does not have a single config file to modify - returns no-op plan."""
        return ConfigurationPlan(
            platform_id=self.platform_id,
            profile_id=profile.profile_id,
            provider_id=profile.provider_id,
            model_id=profile.model_id,
            modifies_files=False,
            is_destructive=False,
            affected_paths=(),
            preview_lines=(),
            notes=(
                "macOS does not have a single model-provider configuration file. "
                "Configure individual providers (Ollama, OpenCode, etc.) instead.",
            ),
            created_at=datetime.now(UTC),
        )

    def validate_configuration(
        self, plan: ConfigurationPlan, profile: ConnectionProfile
    ) -> ValidationResult:
        """Validate that no macOS-specific configuration changes are needed."""
        del plan, profile
        return ValidationResult(
            ok=True,
            errors=(),
            warnings=(
                "macOS does not have a single model-provider configuration file. "
                "Configure individual providers (Ollama, OpenCode, etc.) instead.",
            ),
        )

    def apply_configuration(
        self, plan: ConfigurationPlan, profile: ConnectionProfile
    ) -> OperationResult:
        """macOS adapter does not modify configuration files."""
        del profile
        return OperationResult(
            operation_id="apple-noop",
            operation_type=OperationType.CONFIGURATION_APPLY,
            outcome=OperationOutcome.SUCCESS,
            phase_reached=OperationPhase.COMPLETE,
            message="macOS does not require configuration changes for model providers.",
            provider_id=plan.provider_id,
            model_id=None,
            platform_id=self.platform_id,
            started_at=datetime.now(UTC),
        )

    def verify_connection(self, profile: ConnectionProfile) -> VerificationResult:
        """Verify macOS system state - no model serving on macOS itself.

        On another operating system there is nothing to verify, so the result
        is honestly ``verified=False`` rather than a static "pass".
        """
        del profile  # macOS exposes no provider connection of its own
        if self._system != "Darwin":
            return VerificationResult(
                verified=False,
                depth=VerificationDepth.STATIC,
                checks=(
                    VerificationCheck(
                        name="apple.platform",
                        passed=False,
                        detail=f"Not running on macOS (platform: {self._system})",
                    ),
                ),
            )

        arch = "Apple Silicon" if self._is_apple_silicon else "Intel"
        checks: list[VerificationCheck] = [
            VerificationCheck(
                name="apple.platform",
                passed=True,
                detail=f"macOS {self._macos_version} ({arch})",
            )
        ]
        if self._memory_gb is not None:
            checks.append(
                VerificationCheck(
                    name="apple.memory",
                    passed=True,
                    detail=f"{self._memory_gb} GB total memory",
                )
            )

        return VerificationResult(
            verified=True,
            depth=VerificationDepth.STATIC,
            checks=tuple(checks),
        )

    def restore_backup(self, backup: BackupReference) -> OperationResult:
        """macOS adapter does not create or restore configuration backups."""
        return OperationResult(
            operation_id="apple-noop",
            operation_type=OperationType.CONFIGURATION_ROLLBACK,
            outcome=OperationOutcome.SUCCESS,
            phase_reached=OperationPhase.COMPLETE,
            message="macOS adapter does not manage configuration backups.",
            provider_id="apple",
            platform_id=self.platform_id,
            started_at=datetime.now(UTC),
        )

    # ------------------------------------------------------------------
    # Apple-specific helpers (not part of the platform adapter protocol)

    def applescript_available(self) -> bool:
        """Return True if osascript is available for AppleScript automation."""
        if self._system != "Darwin":
            return False
        return self._run_applescript("return 1") is not None

    @staticmethod
    def _applescript_quote(value: str) -> str:
        """Escape a value for use inside an AppleScript string literal."""
        return (
            value.replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("\r", "\\r")
            .replace("\n", "\\n")
        )

    def show_notification(self, title: str, message: str) -> bool:
        """Display a macOS notification via AppleScript.

        Returns True if the notification was sent successfully.
        """
        if self._system != "Darwin":
            return False
        script = (
            f'display notification "{self._applescript_quote(message)}"'
            f' with title "{self._applescript_quote(title)}"'
        )
        return self._run_applescript(script) is not None

    def get_keychain_item(self, service: str, account: str) -> str | None:
        """Retrieve a credential from macOS Keychain via keyring.

        This delegates to the `keyring` library which uses macOS Keychain
        on macOS. Returns the credential value or None if not found or when
        not running on macOS (the helper never touches another OS vault).
        """
        if self._system != "Darwin":
            return None
        try:
            import keyring

            return keyring.get_password(service, account)
        except Exception:
            return None

    def set_keychain_item(self, service: str, account: str, value: str) -> bool:
        """Store a credential in macOS Keychain via keyring.

        Returns True if stored successfully.
        """
        if self._system != "Darwin":
            return False
        try:
            import keyring

            keyring.set_password(service, account, value)
            return True
        except Exception:
            return False

    def delete_keychain_item(self, service: str, account: str) -> bool:
        """Delete a credential from macOS Keychain via keyring.

        Returns True if deleted or did not exist.
        """
        if self._system != "Darwin":
            return False
        try:
            import keyring

            keyring.delete_password(service, account)
            return True
        except Exception:
            return False

    def system_info(self) -> dict[str, Any]:
        """Return a dictionary of system information for CLI/API display."""
        return {
            "platform_id": self.platform_id,
            "display_name": self.display_name,
            "system": self._system,
            "machine": self._machine,
            "is_apple_silicon": self._is_apple_silicon,
            "macos_version": self._macos_version,
            "memory_gb": self._memory_gb,
            "applescript_available": self.applescript_available(),
            "keychain_available": self._is_keychain_available(),
        }

    def _is_keychain_available(self) -> bool:
        """Check if macOS Keychain is accessible via keyring."""
        if self._system != "Darwin":
            return False
        try:
            import keyring

            # Try to access the keychain - if it fails, keychain may be locked
            keyring.get_password("modelbridge", "__keychain_check__")
            return True
        except Exception:
            return False


def create_apple_adapter() -> ApplePlatformAdapter:
    """Factory function to create an ApplePlatformAdapter instance."""
    return ApplePlatformAdapter()

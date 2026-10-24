"""Cursor platform adapter.

Phase 7: no verified Cursor installation available on this machine.
All capability claims are UNKNOWN.  This adapter follows the same structural
pattern as OpenCode (Phase 2) and OpenClaw (Phase 6) adapters, but returns
CapabilityState.UNKNOWN for every feature until Cursor's documented
configuration surface is verified against a real installation.

Do not reverse-engineer private endpoints, bypass access controls, or promise
arbitrary custom-provider support.  An honest unsupported result is preferable
to a fragile workaround.
"""

from __future__ import annotations

import os
import re
import shutil
from datetime import UTC
from datetime import datetime as dt_datetime
from pathlib import Path
from typing import ClassVar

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
from modelbridge.platforms.command import CommandResult  # TODO: verify import path
from modelbridge.platforms.command import (
    run_command as _default_command_runner,  # TODO: verify import path
)
from modelbridge.security.redaction import redact_text

_MAX_DETAIL = 2048


def _first_version_token(text: str) -> str | None:
    _VERSION_PATTERN = re.compile(r"\d+\.\d+\.\d+\S*")
    match = _VERSION_PATTERN.search(text)
    return match.group(0) if match else None


class CursorAdapter:
    """Platform adapter for Cursor's configuration.

    Phase 7: no verified Cursor installation available.
    All features are reported as UNKNOWN; no file modifications are attempted.
    """

    platform_id: ClassVar[str] = "cursor"
    display_name: ClassVar[str] = "Cursor"

    def __init__(
        self,
        *,
        config_dir: Path | None = None,
        binary: str | None = None,
        env: dict[str, str] | None = None,
    ) -> None:
        self._config_dir = config_dir
        self._binary_override = binary
        self._env = dict(os.environ if env is None else {**env, **os.environ})
        self._run_command = _default_command_runner

    @property
    def config_dir(self) -> Path:
        """Directory Cursor would use for its configuration."""
        if self._config_dir is not None:
            return Path(self._config_dir)
        return Path.cwd()

    @property
    def config_path(self) -> Path:
        """Cursor's configuration file path (guessed; not verified)."""
        return self.config_dir / "cursor_config.json"

    def _resolve_binary(self) -> str | None:
        """Return the Cursor binary path if found, otherwise None."""
        if self._binary_override is not None:
            return self._binary_override
        return shutil.which("cursor")

    def _run(self, argv: list[str]) -> CommandResult:
        """Run a command using the configured command runner."""
        child_env = {**self._env, "OPENCODE_CONFIG_DIR": str(self.config_dir)}
        return _default_command_runner(argv, child_env)

    def detect(self) -> PlatformDetection:
        notes: list[str] = []
        binary = self._resolve_binary()
        if binary is not None:
            try:
                result = self._run([binary, "--version"])
            except Exception as exc:  # broad; version command may not behave predictably
                notes.append(f"'cursor --version' could not be executed: {redact_text(str(exc))}")
            else:
                if result.error is not None:
                    notes.append(
                        f"'cursor --version' could not be executed: {redact_text(result.error)}"
                    )
                elif result.returncode != 0:
                    notes.append(f"'cursor --version' exited with code {result.returncode}")
                else:
                    version = _first_version_token(result.stdout or result.stderr)
                    if version is not None:
                        notes.append(f"Cursor {version} detected on PATH")
                    else:
                        notes.append("could not parse Cursor version from output")
        else:
            notes.append("Cursor CLI not found on PATH; detection is configuration-based")
        fallback_version: str | None = None
        if binary is not None:
            try:
                result = self._run([binary or "", "--version"])
                fallback_version = _first_version_token(result.stdout or result.stderr)
            except Exception:
                # Phase 7: gracefully handle version check failures
                fallback_version = None
        return PlatformDetection(
            status=DetectionStatus.CONFIG_MISSING,
            checked_at=dt_datetime.now(UTC),
            version=fallback_version,
            notes=tuple(notes),
        )

    def describe(self) -> PlatformDescriptor:
        # Until Cursor mechanisms are verified, everything is UNKNOWN.
        features: dict[PlatformFeature, CapabilityState] = {
            PlatformFeature.PROVIDER_SWITCH: CapabilityState.UNKNOWN,
            PlatformFeature.MODEL_SELECT: CapabilityState.UNKNOWN,
            PlatformFeature.CUSTOM_ENDPOINT: CapabilityState.UNKNOWN,
            PlatformFeature.CONNECTION_VERIFY: CapabilityState.UNKNOWN,
            PlatformFeature.AUTOMATED_APPLY: CapabilityState.UNKNOWN,
            PlatformFeature.AUTOMATED_ROLLBACK: CapabilityState.UNKNOWN,
        }
        limitations = (
            "No Cursor installation verified on this machine; all capabilities are "
            "reported as UNKNOWN.  Implement verified mechanisms before enabling "
            "automated switching or apply."
        )
        return PlatformDescriptor(
            platform_id=self.platform_id,
            display_name=self.display_name,
            version=None,
            config_mechanism=ConfigurationMechanism.NONE,
            features=features,
            accepted_provider_types=frozenset(),
            required_model_capabilities=frozenset(),
            limitations=tuple(limitations) if isinstance(limitations, str) else limitations,
        )

    def inspect_configuration(self) -> ConfigurationSummary:
        # No verified configuration surface; report unknown.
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
                "Cursor configuration not verified on this machine; inspect "
                "returns UNKNOWN.  Install Cursor and verify its documented "
                "configuration surface before using this adapter."
            ),
        )

    def plan_configuration(self, profile: ConnectionProfile) -> ConfigurationPlan:
        # No verified mechanisms; refuse to plan without explicit user guidance.
        return ConfigurationPlan(
            platform_id=self.platform_id,
            profile_id=profile.profile_id,
            provider_id=profile.provider_id,
            model_id=profile.model_id,
            modifies_files=False,
            affected_paths=(),
            preview_lines=(),
            notes=(
                "Cursor platform adapter: no verified configuration mechanisms "
                "available (Phase 7).  Plan refuses until Cursor's documented "
                "configuration surface is verified against a real installation."
            ),
            created_at=dt_datetime.now(UTC),
        )

    def validate_configuration(
        self, plan: ConfigurationPlan, profile: ConnectionProfile
    ) -> ValidationResult:
        # Nothing to validate when no mechanisms are available.
        return ValidationResult(ok=True, errors=(), warnings=())

    def apply_configuration(
        self, plan: ConfigurationPlan, profile: ConnectionProfile
    ) -> OperationResult:
        # Never apply without verified mechanisms.
        return OperationResult(
            operation_type=OperationType.CONFIGURATION_APPLY,
            outcome=OperationOutcome.FAILURE,
            phase_reached=OperationPhase.APPLY,
            message=(
                "Cursor platform adapter: apply refused - no verified "
                "configuration mechanisms available (Phase 7).  "
                "Install Cursor, verify its configuration surface, and "
                "implement verified adapter mechanisms before apply is supported."
            ),
            platform_id=self.platform_id,
            provider_id=profile.provider_id,
            model_id=profile.model_id,
            started_at=dt_datetime.now(UTC),
            finished_at=dt_datetime.now(UTC),
            user_action_required=True,
        )

    def verify_connection(self, profile: ConnectionProfile) -> VerificationResult:
        # Static-only verification; never claims LIVE_CONNECTION without verified mechanisms.
        checks: list[VerificationCheck] = [
            VerificationCheck(
                name="adapter.capability",
                passed=False,
                detail=(
                    "Cursor adapter: verification depth limited to STATIC; "
                    "no LIVE_CONNECTION or END_TO_END verification possible "
                    "until Cursor mechanisms are verified."
                ),
            )
        ]
        return VerificationResult(
            verified=False,
            depth=VerificationDepth.STATIC,
            checks=tuple(checks),
        )

    def restore_backup(self, backup: BackupReference) -> OperationResult:
        return OperationResult(
            operation_type=OperationType.CONFIGURATION_ROLLBACK,
            outcome=OperationOutcome.FAILURE,
            phase_reached=OperationPhase.ROLLBACK,
            message=(
                "Cursor platform adapter: rollback not supported - no "
                "verified configuration mechanisms available (Phase 7). "
                "Install Cursor, verify its configuration surface, and "
                "implement verified adapter mechanisms before rollback is supported."
            ),
            platform_id=self.platform_id,
            user_action_required=True,
            started_at=dt_datetime.now(UTC),
            finished_at=dt_datetime.now(UTC),
        )

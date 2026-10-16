"""Configurable in-memory doubles for the provider and platform protocols.

The doubles implement the structural protocols from ``modelbridge.providers.base``
and ``modelbridge.platforms.base``.  Each step of a transaction can be tuned to
succeed, fail or record its calls, so the transaction engine and the CLI can be
exercised deterministically without real processes or real configuration files.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, datetime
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
)
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.contracts.provider_v1 import (
    ModelDescriptor,
    ProviderDescriptor,
    ProviderHealth,
    ProviderType,
)
from tests.fixtures.factories import (
    make_endpoint,
    make_health,
    make_model,
    make_platform,
    make_provider,
)

PROVIDER_ID = "fake-provider"
MODEL_ID = "fake-model"
PLATFORM_ID = "fake-platform"

ApplyBehavior = Callable[[Path], OperationResult]
RestoreBehavior = Callable[[BackupReference], OperationResult]


def make_fake_profile(**overrides: object) -> ConnectionProfile:
    """Build a profile matching the fake provider/platform identifiers."""
    defaults: dict[str, object] = {
        "name": "fake",
        "provider_id": PROVIDER_ID,
        "model_id": MODEL_ID,
        "platform_id": PLATFORM_ID,
        "endpoint": make_endpoint(),
    }
    return ConnectionProfile.model_validate({**defaults, **overrides})


def make_operation_result(
    operation_type: OperationType,
    outcome: OperationOutcome,
    phase: OperationPhase,
    message: str,
    *,
    provider_id: str | None = None,
    platform_id: str | None = None,
    model_id: str | None = None,
) -> OperationResult:
    """Build a finished operation result for adapter doubles."""
    now = datetime.now(UTC)
    return OperationResult(
        operation_type=operation_type,
        outcome=outcome,
        phase_reached=phase,
        message=message,
        provider_id=provider_id,
        platform_id=platform_id,
        model_id=model_id,
        started_at=now,
        finished_at=now,
    )


def passing_verification(
    depth: VerificationDepth = VerificationDepth.LIVE_CONNECTION,
) -> VerificationResult:
    """Build a verified result with a single passing check."""
    return VerificationResult(
        verified=True,
        depth=depth,
        checks=(VerificationCheck(name="fake.check", passed=True, detail="fake check passed"),),
    )


def failing_verification(detail: str = "fake check failed") -> VerificationResult:
    """Build a failed verification with a single failing check."""
    return VerificationResult(
        verified=False,
        depth=VerificationDepth.LIVE_CONNECTION,
        checks=(VerificationCheck(name="fake.check", passed=False, detail=detail),),
    )


class FakeProvider:
    """Duck-typed provider adapter with tunable outcomes."""

    provider_id: ClassVar[str] = PROVIDER_ID
    display_name: ClassVar[str] = "Fake Provider"
    provider_type: ClassVar[ProviderType] = ProviderType.LOCAL_SERVER

    def __init__(
        self,
        *,
        health: ProviderHealth | None = None,
        model: ModelDescriptor | None = None,
        models: Sequence[ModelDescriptor] | None = None,
        describe_error: Exception | None = None,
        list_error: Exception | None = None,
    ) -> None:
        self._health = health if health is not None else make_health()
        self._model = (
            model
            if model is not None
            else make_model(provider_id=self.provider_id, model_id=MODEL_ID)
        )
        self._models = list(models) if models is not None else None
        self._describe_error = describe_error
        self._list_error = list_error
        self.calls: list[str] = []

    def discover(self) -> ProviderDescriptor:
        self.calls.append("discover")
        return make_provider(provider_id=self.provider_id, display_name=self.display_name)

    def health_check(self) -> ProviderHealth:
        self.calls.append("health_check")
        return self._health

    def list_models(self) -> list[ModelDescriptor]:
        self.calls.append("list_models")
        if self._list_error is not None:
            raise self._list_error
        if self._models is not None:
            return list(self._models)
        return [self._model]

    def describe_model(self, model_id: str) -> ModelDescriptor:
        self.calls.append(f"describe_model:{model_id}")
        if self._describe_error is not None:
            raise self._describe_error
        return self._model


class FakePlatform:
    """Duck-typed platform adapter with tunable outcomes and call recording."""

    platform_id: ClassVar[str] = PLATFORM_ID
    display_name: ClassVar[str] = "Fake Platform"

    def __init__(
        self,
        config_path: Path,
        *,
        detect_status: DetectionStatus = DetectionStatus.DETECTED,
        detect_notes: tuple[str, ...] = (),
        detect_error: Exception | None = None,
        description: PlatformDescriptor | None = None,
        plan_modifies: bool = True,
        plan_destructive: bool = False,
        plan_note: str = "fake platform change",
        validation_queue: Sequence[ValidationResult] | None = None,
        apply_behavior: ApplyBehavior | None = None,
        apply_error: Exception | None = None,
        applied_content: bytes = b'{"fake": "applied"}\n',
        verification: VerificationResult | None = None,
        verify_error: Exception | None = None,
        active_model_ref: str | None = None,
        restore_behavior: RestoreBehavior | None = None,
        restore_error: Exception | None = None,
    ) -> None:
        self.config_path = config_path
        self.calls: list[str] = []
        self._detect_status = detect_status
        self._detect_notes = detect_notes
        self._detect_error = detect_error
        self._description = description
        self._plan_modifies = plan_modifies
        self._plan_destructive = plan_destructive
        self._plan_note = plan_note
        self._validation_queue = list(validation_queue or [])
        self._apply_behavior = apply_behavior
        self._apply_error = apply_error
        self._applied_content = applied_content
        self._verification = verification
        self._verify_error = verify_error
        self._active_model_ref = active_model_ref
        self._restore_behavior = restore_behavior
        self._restore_error = restore_error

    def detect(self) -> PlatformDetection:
        self.calls.append("detect")
        if self._detect_error is not None:
            raise self._detect_error
        return PlatformDetection(
            status=self._detect_status,
            checked_at=datetime.now(UTC),
            version="1.0.0-fake",
            notes=self._detect_notes,
        )

    def describe(self) -> PlatformDescriptor:
        self.calls.append("describe")
        if self._description is not None:
            return self._description
        return make_platform(platform_id=self.platform_id)

    def inspect_configuration(self) -> ConfigurationSummary:
        self.calls.append("inspect_configuration")
        exists = self.config_path.is_file()
        return ConfigurationSummary(
            mechanism=ConfigurationMechanism.JSON_FILE,
            primary_path=str(self.config_path),
            exists=exists,
            readable=True,
            writable=True,
            active_model_ref=self._active_model_ref,
            notes=("fake configuration summary",),
        )

    def plan_configuration(self, profile: ConnectionProfile) -> ConfigurationPlan:
        self.calls.append("plan_configuration")
        modified = self._plan_modifies
        return ConfigurationPlan(
            platform_id=self.platform_id,
            profile_id=profile.profile_id,
            provider_id=profile.provider_id,
            model_id=profile.model_id,
            modifies_files=modified,
            is_destructive=self._plan_destructive,
            affected_paths=(str(self.config_path),) if modified else (),
            preview_lines=(self._plan_note,) if modified else (),
            notes=(),
            created_at=datetime.now(UTC),
        )

    def validate_configuration(
        self, plan: ConfigurationPlan, profile: ConnectionProfile
    ) -> ValidationResult:
        self.calls.append("validate_configuration")
        if self._validation_queue:
            return self._validation_queue.pop(0)
        return ValidationResult(ok=True)

    def apply_configuration(
        self, plan: ConfigurationPlan, profile: ConnectionProfile
    ) -> OperationResult:
        self.calls.append("apply_configuration")
        if self._apply_error is not None:
            raise self._apply_error
        if self._apply_behavior is not None:
            return self._apply_behavior(self.config_path)
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_bytes(self._applied_content)
        return make_operation_result(
            OperationType.CONFIGURATION_APPLY,
            OperationOutcome.SUCCESS,
            OperationPhase.APPLY,
            "fake apply succeeded",
            provider_id=profile.provider_id,
            platform_id=self.platform_id,
            model_id=profile.model_id,
        )

    def verify_connection(self, profile: ConnectionProfile) -> VerificationResult:
        self.calls.append("verify_connection")
        if self._verify_error is not None:
            raise self._verify_error
        if self._verification is not None:
            return self._verification
        return passing_verification()

    def restore_backup(self, backup: BackupReference) -> OperationResult:
        self.calls.append("restore_backup")
        if self._restore_error is not None:
            raise self._restore_error
        if self._restore_behavior is not None:
            return self._restore_behavior(backup)
        Path(backup.source_path).parent.mkdir(parents=True, exist_ok=True)
        Path(backup.source_path).write_bytes(Path(backup.backup_path).read_bytes())
        return make_operation_result(
            OperationType.CONFIGURATION_ROLLBACK,
            OperationOutcome.SUCCESS,
            OperationPhase.ROLLBACK,
            "fake restore succeeded",
        )

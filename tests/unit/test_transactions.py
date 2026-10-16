"""Unit tests for the configuration transaction engine.

The engine is exercised against in-memory adapter doubles (see
``tests.fixtures.fake_adapters``) plus real files inside ``tmp_path``, so every
phase - refusal, approval, backup, apply, validate, verify, rollback and audit -
runs end to end without a real platform or provider.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from modelbridge.config.paths import AppPaths
from modelbridge.contracts.compatibility_v1 import (
    CompatibilityAssessment,
    CompatibilityStatus,
)
from modelbridge.contracts.operation_v1 import (
    ConfigurationPlan,
    OperationOutcome,
    OperationPhase,
    OperationResult,
    OperationType,
    ValidationResult,
    VerificationDepth,
)
from modelbridge.contracts.platform_v1 import DetectionStatus
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.contracts.provider_v1 import HealthStatus
from modelbridge.core.errors import (
    ConfigurationApplyError,
    ContractError,
    ModelBridgeError,
    UnknownModelError,
)
from modelbridge.core.transactions import (
    ApprovalCallback,
    ConfigurationTransactionEngine,
    SwitchOutcome,
)
from modelbridge.security.audit import AuditLog
from modelbridge.utils import files as files_module
from modelbridge.utils.files import FileSnapshot, sha256_hex
from tests.fixtures.factories import make_health, make_platform
from tests.fixtures.fake_adapters import (
    MODEL_ID,
    PLATFORM_ID,
    PROVIDER_ID,
    FakePlatform,
    FakeProvider,
    failing_verification,
    make_fake_profile,
    make_operation_result,
    passing_verification,
)

_ORIGINAL = b'{"original": true}\n'
_APPLIED = b'{"fake": "applied"}\n'


def approve_yes(
    plan: ConfigurationPlan,
    validation: ValidationResult,
    assessment: CompatibilityAssessment,
) -> bool:
    del plan, validation, assessment
    return True


def approve_no(
    plan: ConfigurationPlan,
    validation: ValidationResult,
    assessment: CompatibilityAssessment,
) -> bool:
    del plan, validation, assessment
    return False


@dataclass
class Rig:
    """One engine wired to fake adapters and temporary paths."""

    paths: AppPaths
    engine: ConfigurationTransactionEngine
    audit: AuditLog
    config_path: Path
    provider: FakeProvider
    platform: FakePlatform
    profile: ConnectionProfile


def make_rig(
    tmp_path: Path,
    *,
    audit: bool = True,
    provider_kwargs: dict[str, Any] | None = None,
    **platform_kwargs: Any,
) -> Rig:
    paths = AppPaths(
        config_dir=tmp_path / "cfg",
        data_dir=tmp_path / "data",
        cache_dir=tmp_path / "cache",
    )
    audit_log = AuditLog(paths.audit_log_path)
    config_path = tmp_path / "fake.config.json"
    platform = FakePlatform(config_path, **platform_kwargs)
    provider = FakeProvider(**(provider_kwargs or {}))
    profile = make_fake_profile()
    engine = ConfigurationTransactionEngine(paths=paths, audit=audit_log if audit else None)
    return Rig(
        paths=paths,
        engine=engine,
        audit=audit_log,
        config_path=config_path,
        provider=provider,
        platform=platform,
        profile=profile,
    )


def run_switch(
    rig: Rig, approve: ApprovalCallback = approve_yes, dry_run: bool = False
) -> SwitchOutcome:
    return rig.engine.switch(
        provider=rig.provider,
        platform=rig.platform,
        profile=rig.profile,
        approve=approve,
        dry_run=dry_run,
    )


class TestApprovalFlow:
    def test_declined_approval_cancels_without_writes(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path)
        rig.config_path.write_bytes(_ORIGINAL)
        outcome = run_switch(rig, approve=approve_no)
        result = outcome.result
        assert result.outcome is OperationOutcome.CANCELLED
        assert result.phase_reached is OperationPhase.APPROVAL
        assert rig.config_path.read_bytes() == _ORIGINAL
        assert "apply_configuration" not in rig.platform.calls
        assert not rig.paths.backup_dir.exists()
        events = rig.audit.events()
        assert len(events) == 1
        assert events[0].outcome is OperationOutcome.CANCELLED
        assert events[0].approved is False

    def test_approval_receives_the_full_preview_context(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path)
        rig.config_path.write_bytes(_ORIGINAL)
        seen: list[tuple[ConfigurationPlan, ValidationResult, CompatibilityAssessment]] = []

        def approve(
            plan: ConfigurationPlan,
            validation: ValidationResult,
            assessment: CompatibilityAssessment,
        ) -> bool:
            seen.append((plan, validation, assessment))
            return True

        outcome = run_switch(rig, approve=approve)
        assert outcome.result.outcome is OperationOutcome.SUCCESS
        assert len(seen) == 1
        plan, validation, assessment = seen[0]
        assert plan.modifies_files is True
        assert plan.affected_paths == (str(rig.config_path),)
        assert validation.ok is True
        assert assessment.status is CompatibilityStatus.VERIFIED_COMPATIBLE


class TestDryRun:
    def test_stops_before_approval_and_writes_nothing(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path)
        rig.config_path.write_bytes(_ORIGINAL)
        approvals: list[str] = []

        def approve(
            plan: ConfigurationPlan,
            validation: ValidationResult,
            assessment: CompatibilityAssessment,
        ) -> bool:
            del plan, validation, assessment
            approvals.append("called")
            return True

        outcome = run_switch(rig, approve=approve, dry_run=True)
        result = outcome.result
        assert result.outcome is OperationOutcome.DRY_RUN
        assert result.phase_reached is OperationPhase.PREVIEW
        assert result.operation_type is OperationType.CONFIGURATION_PREVIEW
        assert "nothing was written" in result.message
        assert approvals == []
        assert rig.config_path.read_bytes() == _ORIGINAL
        assert "apply_configuration" not in rig.platform.calls
        assert "verify_connection" not in rig.platform.calls
        assert not rig.paths.backup_dir.exists()
        assert any("fake platform change" in item for item in result.diagnostics)
        events = rig.audit.events()
        assert len(events) == 1
        assert events[0].outcome is OperationOutcome.DRY_RUN
        assert events[0].approved is None

    def test_noop_plan_reports_no_file_changes(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path, plan_modifies=False)
        outcome = run_switch(rig, dry_run=True)
        assert outcome.result.outcome is OperationOutcome.DRY_RUN
        assert "no file changes are required" in outcome.result.message


class TestInspectPhase:
    def test_config_missing_is_refused_with_user_action(self, tmp_path: Path) -> None:
        rig = make_rig(
            tmp_path,
            detect_status=DetectionStatus.CONFIG_MISSING,
            detect_notes=("the configuration directory exists but is empty",),
        )
        outcome = run_switch(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.REFUSED
        assert result.phase_reached is OperationPhase.INSPECT
        assert result.user_action_required is True
        assert any("empty" in item for item in result.diagnostics)
        assert rig.provider.calls == []

    def test_not_installed_is_refused_without_user_action(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path, detect_status=DetectionStatus.NOT_INSTALLED)
        outcome = run_switch(rig)
        assert outcome.result.outcome is OperationOutcome.REFUSED
        assert outcome.result.user_action_required is False

    def test_detection_exception_is_a_failure(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path, detect_error=ContractError("detect exploded"))
        outcome = run_switch(rig)
        assert outcome.result.outcome is OperationOutcome.FAILURE
        assert outcome.result.phase_reached is OperationPhase.INSPECT
        assert "detection failed" in outcome.result.message

    def test_unknown_model_is_a_failure(self, tmp_path: Path) -> None:
        rig = make_rig(
            tmp_path,
            provider_kwargs={"describe_error": UnknownModelError(PROVIDER_ID, MODEL_ID)},
        )
        outcome = run_switch(rig)
        assert outcome.result.outcome is OperationOutcome.FAILURE
        assert outcome.result.phase_reached is OperationPhase.INSPECT
        assert "does not offer model" in outcome.result.message

    def test_unreachable_provider_is_refused(self, tmp_path: Path) -> None:
        rig = make_rig(
            tmp_path,
            provider_kwargs={
                "health": make_health(status=HealthStatus.UNREACHABLE, message="connection refused")
            },
        )
        outcome = run_switch(rig)
        assert outcome.result.outcome is OperationOutcome.REFUSED
        assert "temporarily_unavailable" in outcome.result.message
        assert "connection refused" in outcome.result.message

    def test_unsupported_provider_type_is_refused(self, tmp_path: Path) -> None:
        rig = make_rig(
            tmp_path,
            description=make_platform(platform_id=PLATFORM_ID, accepted_provider_types=frozenset()),
        )
        outcome = run_switch(rig)
        assert outcome.result.outcome is OperationOutcome.REFUSED
        assert "unsupported" in outcome.result.message


class TestPlanAndValidationPhase:
    def test_pre_validation_failure_stops_before_backup(self, tmp_path: Path) -> None:
        rig = make_rig(
            tmp_path,
            validation_queue=[ValidationResult(ok=False, errors=("bad plan",), warnings=("w1",))],
        )
        rig.config_path.write_bytes(_ORIGINAL)
        outcome = run_switch(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.FAILURE
        assert result.phase_reached is OperationPhase.PLAN
        assert "bad plan" in result.diagnostics
        assert outcome.pre_validation is not None
        assert outcome.pre_validation.ok is False
        assert "apply_configuration" not in rig.platform.calls
        assert not rig.paths.backup_dir.exists()

    def test_destructive_plan_is_refused(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path, plan_destructive=True)
        rig.config_path.write_bytes(_ORIGINAL)
        outcome = run_switch(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.REFUSED
        assert result.phase_reached is OperationPhase.PLAN
        assert result.user_action_required is True
        assert "destructive" in result.message
        assert "apply_configuration" not in rig.platform.calls

    def test_noop_plan_verifies_without_approval_or_apply(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path, plan_modifies=False)
        rig.config_path.write_bytes(_APPLIED)
        outcome = run_switch(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.SUCCESS
        assert result.phase_reached is OperationPhase.COMPLETE
        assert "no changes were required" in result.message
        assert "apply_configuration" not in rig.platform.calls
        assert "verify_connection" in rig.platform.calls
        assert outcome.verification is not None
        assert outcome.verification.verified is True
        events = rig.audit.events()
        assert len(events) == 1
        assert events[0].approved is None
        assert events[0].verification_depth is VerificationDepth.LIVE_CONNECTION

    def test_noop_plan_with_failing_verification_is_a_failure(self, tmp_path: Path) -> None:
        rig = make_rig(
            tmp_path,
            plan_modifies=False,
            verification=failing_verification("stale target"),
        )
        outcome = run_switch(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.FAILURE
        assert result.phase_reached is OperationPhase.VERIFY
        assert result.user_action_required is True
        assert "stale target" in result.message


class TestApplyValidateVerify:
    def test_success_creates_backup_and_verifies(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path)
        rig.config_path.write_bytes(_ORIGINAL)
        outcome = run_switch(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.SUCCESS
        assert result.phase_reached is OperationPhase.COMPLETE
        assert result.operation_type is OperationType.CONFIGURATION_APPLY
        assert "verified at depth live_connection" in result.message
        assert outcome.verification is not None
        assert outcome.verification.verified is True
        assert outcome.post_validation is not None
        assert outcome.post_validation.ok is True
        assert rig.config_path.read_bytes() == _APPLIED
        assert len(outcome.backups) == 1
        backup = outcome.backups[0]
        assert backup.source_path == str(rig.config_path)
        assert Path(backup.backup_path).read_bytes() == _ORIGINAL
        assert backup.sha256 == sha256_hex(_ORIGINAL)
        assert backup.size_bytes == len(_ORIGINAL)
        calls = rig.platform.calls
        assert calls.count("validate_configuration") == 2
        assert calls.index("apply_configuration") < calls.index("verify_connection")
        events = rig.audit.events()
        assert len(events) == 1
        event = events[0]
        assert event.outcome is OperationOutcome.SUCCESS
        assert event.approved is True
        assert event.verification_depth is VerificationDepth.LIVE_CONNECTION
        assert event.affected_paths == (str(rig.config_path),)
        assert event.operation_id == result.operation_id
        assert event.backup_id == backup.backup_id

    def test_created_file_is_removed_by_rollback(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path, verification=failing_verification())
        assert not rig.config_path.exists()
        outcome = run_switch(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.FAILURE
        assert result.phase_reached is OperationPhase.VERIFY
        assert result.rollback_attempted is True
        assert result.rollback_succeeded is True
        assert result.user_action_required is False
        assert not rig.config_path.exists()
        assert outcome.backups == ()

    def test_existing_file_is_restored_on_verification_failure(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path, verification=failing_verification())
        rig.config_path.write_bytes(_ORIGINAL)
        outcome = run_switch(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.FAILURE
        assert result.phase_reached is OperationPhase.VERIFY
        assert result.rollback_succeeded is True
        assert rig.config_path.read_bytes() == _ORIGINAL
        assert "restored from backup and verified" in result.message

    def test_apply_failure_rolls_back(self, tmp_path: Path) -> None:
        def failing_apply(path: Path) -> OperationResult:
            del path
            return make_operation_result(
                OperationType.CONFIGURATION_APPLY,
                OperationOutcome.FAILURE,
                OperationPhase.APPLY,
                "write failed",
            )

        rig = make_rig(tmp_path, apply_behavior=failing_apply)
        rig.config_path.write_bytes(_ORIGINAL)
        outcome = run_switch(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.FAILURE
        assert result.phase_reached is OperationPhase.APPLY
        assert "applying the configuration failed" in result.message
        assert result.rollback_succeeded is True
        assert rig.config_path.read_bytes() == _ORIGINAL

    def test_apply_exception_rolls_back(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path, apply_error=ConfigurationApplyError(PLATFORM_ID, "disk on fire"))
        rig.config_path.write_bytes(_ORIGINAL)
        outcome = run_switch(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.FAILURE
        assert result.phase_reached is OperationPhase.APPLY
        assert "disk on fire" in result.message
        assert result.rollback_succeeded is True
        assert rig.config_path.read_bytes() == _ORIGINAL

    def test_post_validation_failure_rolls_back(self, tmp_path: Path) -> None:
        rig = make_rig(
            tmp_path,
            validation_queue=[
                ValidationResult(ok=True),
                ValidationResult(ok=False, errors=("post bad",)),
            ],
        )
        rig.config_path.write_bytes(_ORIGINAL)
        outcome = run_switch(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.FAILURE
        assert result.phase_reached is OperationPhase.VALIDATE
        assert "post bad" in result.diagnostics
        assert result.rollback_succeeded is True
        assert rig.config_path.read_bytes() == _ORIGINAL

    def test_verification_exception_is_normalised(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path, verify_error=ModelBridgeError("verify exploded"))
        rig.config_path.write_bytes(_ORIGINAL)
        outcome = run_switch(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.FAILURE
        assert result.phase_reached is OperationPhase.VERIFY
        assert "verify exploded" in result.message
        assert outcome.verification is not None
        assert outcome.verification.verified is False
        assert outcome.verification.checks[0].name == "verification.error"

    def test_rollback_failure_is_surfaced_with_backup_location(self, tmp_path: Path) -> None:
        def sabotage(path: Path) -> OperationResult:
            path.unlink()
            path.mkdir()
            return make_operation_result(
                OperationType.CONFIGURATION_APPLY,
                OperationOutcome.SUCCESS,
                OperationPhase.APPLY,
                "sabotaged",
            )

        rig = make_rig(tmp_path, apply_behavior=sabotage, verification=failing_verification())
        rig.config_path.write_bytes(_ORIGINAL)
        outcome = run_switch(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.FAILURE
        assert result.rollback_attempted is True
        assert result.rollback_succeeded is False
        assert result.user_action_required is True
        assert "manual repair is required" in result.message
        assert any(item.startswith("backup available:") for item in result.diagnostics)
        events = rig.audit.events()
        assert len(events) == 1
        assert events[0].rollback_attempted is True
        assert events[0].rollback_succeeded is False

    def test_concurrent_modification_is_detected_before_apply(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        real_snapshot = files_module.snapshot_file
        calls = {"count": 0}

        def hostile_snapshot(path: Path) -> FileSnapshot:
            calls["count"] += 1
            if calls["count"] == 2:
                Path(path).write_text('{"external": true}', encoding="utf-8")
            return real_snapshot(path)

        monkeypatch.setattr("modelbridge.core.transactions.snapshot_file", hostile_snapshot)
        rig = make_rig(tmp_path)
        rig.config_path.write_bytes(_ORIGINAL)
        outcome = run_switch(rig)
        result = outcome.result
        assert result.outcome is OperationOutcome.FAILURE
        assert result.phase_reached is OperationPhase.APPLY
        assert "changed after the preview" in result.message
        assert result.rollback_attempted is False
        assert "apply_configuration" not in rig.platform.calls
        assert rig.config_path.read_text(encoding="utf-8") == '{"external": true}'
        assert any("modified externally" in item for item in result.diagnostics)


class TestAuditBehaviour:
    def test_secrets_are_redacted_before_hitting_the_log(self, tmp_path: Path) -> None:
        def failing_apply(path: Path) -> OperationResult:
            del path
            return make_operation_result(
                OperationType.CONFIGURATION_APPLY,
                OperationOutcome.FAILURE,
                OperationPhase.APPLY,
                "could not write: Authorization: Bearer abcdefghijklmnop",
            )

        rig = make_rig(tmp_path, apply_behavior=failing_apply)
        rig.config_path.write_bytes(_ORIGINAL)
        outcome = run_switch(rig)
        assert "abcdefghijklmnop" not in outcome.result.message
        audit_text = rig.audit.path.read_text(encoding="utf-8")
        assert "abcdefghijklmnop" not in audit_text
        assert "[REDACTED]" in audit_text

    def test_audit_write_failure_requires_user_action(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path)
        blocker = tmp_path / "blocker"
        blocker.write_text("this file is in the way", encoding="utf-8")
        broken = AuditLog(blocker / "audit" / "operations.jsonl")
        engine = ConfigurationTransactionEngine(paths=rig.paths, audit=broken)
        outcome = engine.switch(
            provider=rig.provider,
            platform=rig.platform,
            profile=rig.profile,
            approve=approve_yes,
            dry_run=True,
        )
        result = outcome.result
        assert result.user_action_required is True
        assert any("audit log write failed" in item for item in result.diagnostics)

    def test_engine_without_audit_log_writes_nothing(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path, audit=False)
        outcome = run_switch(rig, dry_run=True)
        assert outcome.result.outcome is OperationOutcome.DRY_RUN
        assert not rig.audit.path.exists()

    def test_every_terminal_outcome_is_recorded(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path)
        run_switch(rig, dry_run=True)
        run_switch(rig, approve=approve_no)
        events = rig.audit.events()
        outcomes = [event.outcome for event in events]
        assert outcomes == [OperationOutcome.DRY_RUN, OperationOutcome.CANCELLED]


class TestVerificationHelpers:
    def test_failing_verification_default_depth_is_live(self) -> None:
        result = failing_verification()
        assert result.verified is False
        assert result.depth is VerificationDepth.LIVE_CONNECTION

    def test_passing_verification_can_be_static(self) -> None:
        result = passing_verification(VerificationDepth.STATIC)
        assert result.verified is True
        assert result.depth is VerificationDepth.STATIC

"""Configuration transaction engine.

The engine orchestrates the transaction defined in
``docs/security/CONFIGURATION_CHANGE_POLICY.md`` around a platform adapter:

1. detect the platform;
2. check provider health and evaluate compatibility (refuse anything that is
   not ``VERIFIED_COMPATIBLE``/``COMPATIBLE_WITH_LIMITATIONS``);
3. plan the change in memory and validate the plan;
4. show the caller the preview (via the ``approve`` callback) or stop for a
   dry run;
5. back up the affected files (SHA-256 fingerprinted);
6. re-check file hashes and abort if anything changed since planning;
7. ask the adapter to apply, then validate and verify;
8. roll back from the in-memory snapshots on any failure;
9. append one redacted audit record for every terminal outcome.

The engine never writes the configuration itself and never re-derives
platform-specific content: all file semantics live in the platform adapter.
Rollback uses the snapshots this engine captured, so it also works when the
adapter's own state has been invalidated by the failure being recovered from.

Known limitation: a small time-of-check/time-of-use window remains between the
pre-apply hash check and the adapter's write.  The adapter merges into the
file as it exists at write time and atomic replacement means no half-written
state is observable; the window is documented rather than papered over.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from modelbridge import __version__
from modelbridge.config.paths import AppPaths
from modelbridge.contracts.compatibility_v1 import (
    CompatibilityAssessment,
    CompatibilityStatus,
)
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
from modelbridge.contracts.platform_v1 import DetectionStatus
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.core.compatibility import evaluate_compatibility
from modelbridge.core.errors import ModelBridgeError, UnknownModelError
from modelbridge.platforms.base import PlatformAdapter
from modelbridge.providers.base import ProviderAdapter
from modelbridge.security.audit import AuditEvent, AuditLog
from modelbridge.security.redaction import redact_exception, redact_text
from modelbridge.utils.files import FileSnapshot, atomic_write_bytes, snapshot_file

ApprovalCallback = Callable[[ConfigurationPlan, ValidationResult, CompatibilityAssessment], bool]
"""Callback invoked with the preview; returns True to approve the change."""

_PROCEEDABLE_STATUSES = frozenset(
    {CompatibilityStatus.VERIFIED_COMPATIBLE, CompatibilityStatus.COMPATIBLE_WITH_LIMITATIONS}
)


@dataclass(frozen=True, slots=True)
class SwitchOutcome:
    """Everything a caller needs to display a finished switch."""

    result: OperationResult
    assessment: CompatibilityAssessment | None = None
    plan: ConfigurationPlan | None = None
    pre_validation: ValidationResult | None = None
    post_validation: ValidationResult | None = None
    verification: VerificationResult | None = None
    backups: tuple[BackupReference, ...] = ()


class ConfigurationTransactionEngine:
    """Runs configuration transactions against a platform adapter.

    One engine instance is stateless between switches; it can be reused, but
    each :meth:`switch` call is an independent transaction.
    """

    def __init__(self, *, paths: AppPaths, audit: AuditLog | None = None) -> None:
        self._paths = paths
        self._audit = audit

    def switch(
        self,
        *,
        provider: ProviderAdapter,
        platform: PlatformAdapter,
        profile: ConnectionProfile,
        approve: ApprovalCallback,
        dry_run: bool = False,
    ) -> SwitchOutcome:
        """Execute one configuration transaction for *profile*.

        With ``dry_run=True`` the operation stops after the preview and changes
        nothing.  Otherwise *approve* is called once, after planning and
        validation, to obtain explicit user approval.
        """
        run = _SwitchRun(
            paths=self._paths,
            audit=self._audit,
            provider=provider,
            platform=platform,
            profile=profile,
            approve=approve,
            dry_run=dry_run,
        )
        return run.execute()


class _SwitchRun:
    """Per-transaction state and phase logic."""

    def __init__(
        self,
        *,
        paths: AppPaths,
        audit: AuditLog | None,
        provider: ProviderAdapter,
        platform: PlatformAdapter,
        profile: ConnectionProfile,
        approve: ApprovalCallback,
        dry_run: bool,
    ) -> None:
        self._paths = paths
        self._audit = audit
        self._provider = provider
        self._platform = platform
        self._profile = profile
        self._approve = approve
        self._dry_run = dry_run
        self._operation_type = (
            OperationType.CONFIGURATION_PREVIEW if dry_run else OperationType.CONFIGURATION_APPLY
        )
        self._started_at = datetime.now(UTC)
        self._inspect_diagnostics: tuple[str, ...] = ()
        self._plan: ConfigurationPlan | None = None
        self._assessment: CompatibilityAssessment | None = None
        self._pre_validation: ValidationResult | None = None
        self._post_validation: ValidationResult | None = None
        self._verification: VerificationResult | None = None
        self._backups: tuple[BackupReference, ...] = ()
        self._approved: bool | None = None

    def execute(self) -> SwitchOutcome:
        profile = self._profile
        platform = self._platform
        provider = self._provider

        try:
            detection = platform.detect()
        except ModelBridgeError as exc:
            return self._finish(
                OperationOutcome.FAILURE,
                OperationPhase.INSPECT,
                f"platform detection failed: {redact_exception(exc)}",
            )
        if detection.status is not DetectionStatus.DETECTED:
            return self._finish(
                OperationOutcome.REFUSED,
                OperationPhase.INSPECT,
                f"platform {platform.platform_id!r} is not ready for switching "
                f"(detection status: {detection.status.value})",
                diagnostics=detection.notes,
                user_action_required=detection.status is DetectionStatus.CONFIG_MISSING,
            )

        try:
            configuration = platform.inspect_configuration()
        except ModelBridgeError as exc:
            return self._finish(
                OperationOutcome.FAILURE,
                OperationPhase.INSPECT,
                f"the platform configuration could not be inspected: {redact_exception(exc)}",
            )
        self._inspect_diagnostics = (
            f"configuration: {configuration.mechanism.value} at {configuration.primary_path} "
            f"(exists={configuration.exists})",
            *configuration.notes,
        )

        try:
            provider_descriptor = provider.discover()
            health = provider.health_check()
            model = provider.describe_model(profile.model_id)
        except UnknownModelError as exc:
            return self._finish(OperationOutcome.FAILURE, OperationPhase.INSPECT, str(exc))
        except ModelBridgeError as exc:
            return self._finish(
                OperationOutcome.FAILURE,
                OperationPhase.INSPECT,
                redact_exception(exc),
            )

        try:
            platform_descriptor = platform.describe()
        except ModelBridgeError as exc:
            return self._finish(
                OperationOutcome.FAILURE,
                OperationPhase.INSPECT,
                f"the platform descriptor could not be read: {redact_exception(exc)}",
            )

        self._assessment = evaluate_compatibility(
            provider=provider_descriptor,
            model=model,
            platform=platform_descriptor,
            profile=profile,
            health=health,
        )
        if self._assessment.status not in _PROCEEDABLE_STATUSES:
            summary = "; ".join(
                f"{finding.code}: {finding.message}" for finding in self._assessment.findings[:5]
            )
            return self._finish(
                OperationOutcome.REFUSED,
                OperationPhase.INSPECT,
                f"compatibility assessment is {self._assessment.status.value}"
                + (f" ({summary})" if summary else ""),
                diagnostics=tuple(
                    f"{finding.code}: {finding.message}" for finding in self._assessment.findings
                ),
            )

        try:
            plan = platform.plan_configuration(profile)
        except ModelBridgeError as exc:
            return self._finish(
                OperationOutcome.FAILURE,
                OperationPhase.PLAN,
                f"planning failed: {redact_exception(exc)}",
            )
        self._plan = plan

        try:
            self._pre_validation = platform.validate_configuration(plan, profile)
        except ModelBridgeError as exc:
            return self._finish(
                OperationOutcome.FAILURE,
                OperationPhase.PLAN,
                f"plan validation failed: {redact_exception(exc)}",
            )
        if not self._pre_validation.ok:
            return self._finish(
                OperationOutcome.FAILURE,
                OperationPhase.PLAN,
                "the planned change failed validation; nothing was modified",
                diagnostics=(*self._pre_validation.errors, *self._pre_validation.warnings),
            )
        if plan.is_destructive:
            return self._finish(
                OperationOutcome.REFUSED,
                OperationPhase.PLAN,
                "the plan is marked destructive; this build does not automate destructive "
                "configuration changes",
                diagnostics=plan.notes,
                user_action_required=True,
            )

        if self._dry_run:
            planned = (
                "no file changes are required"
                if not plan.modifies_files
                else f"{len(plan.preview_lines)} change(s) would be applied to "
                f"{', '.join(plan.affected_paths)}"
            )
            return self._finish(
                OperationOutcome.DRY_RUN,
                OperationPhase.PREVIEW,
                f"dry run: {planned}; nothing was written",
                diagnostics=(*plan.preview_lines, *plan.notes),
            )

        if not plan.modifies_files:
            return self._verify_without_changes(plan)

        self._approved = bool(self._approve(plan, self._pre_validation, self._assessment))
        if not self._approved:
            return self._finish(
                OperationOutcome.CANCELLED,
                OperationPhase.APPROVAL,
                "the change was not approved; nothing was modified",
            )

        try:
            snapshots = [snapshot_file(Path(path)) for path in plan.affected_paths]
        except OSError as exc:
            return self._finish(
                OperationOutcome.FAILURE,
                OperationPhase.BACKUP,
                "the current configuration could not be read before backup; nothing was modified",
                diagnostics=(redact_exception(exc),),
            )
        try:
            self._backups = tuple(self._create_backups(snapshots, plan))
        except OSError as exc:
            return self._finish(
                OperationOutcome.FAILURE,
                OperationPhase.BACKUP,
                "backup creation failed; nothing was modified",
                diagnostics=(redact_exception(exc),),
            )

        try:
            changed = [
                snapshot.path
                for snapshot in snapshots
                if not snapshot.unchanged_since(snapshot_file(snapshot.path))
            ]
        except OSError as exc:
            return self._finish(
                OperationOutcome.FAILURE,
                OperationPhase.APPLY,
                "the configuration could not be re-read before apply; nothing was modified",
                diagnostics=(redact_exception(exc),),
            )
        if changed:
            return self._finish(
                OperationOutcome.FAILURE,
                OperationPhase.APPLY,
                "the configuration changed after the preview was created; nothing was "
                "written (run the switch again to preview the current state)",
                diagnostics=tuple(f"modified externally: {path}" for path in changed),
            )

        try:
            apply_result = platform.apply_configuration(plan, profile)
            apply_ok = apply_result.outcome is OperationOutcome.SUCCESS
            apply_message = apply_result.message
        except ModelBridgeError as exc:
            apply_ok = False
            apply_message = redact_exception(exc)
        if not apply_ok:
            rollback_ok, rollback_diagnostics = self._rollback(snapshots)
            return self._finish(
                OperationOutcome.FAILURE,
                OperationPhase.APPLY,
                f"applying the configuration failed ({apply_message}); "
                f"{self._rollback_sentence(rollback_ok)}",
                diagnostics=rollback_diagnostics,
                rollback_attempted=True,
                rollback_succeeded=rollback_ok,
                user_action_required=not rollback_ok,
            )

        try:
            self._post_validation = platform.validate_configuration(plan, profile)
        except ModelBridgeError as exc:
            self._post_validation = ValidationResult(ok=False, errors=(redact_exception(exc),))
        if not self._post_validation.ok:
            rollback_ok, rollback_diagnostics = self._rollback(snapshots)
            return self._finish(
                OperationOutcome.FAILURE,
                OperationPhase.VALIDATE,
                f"the applied configuration failed validation; "
                f"{self._rollback_sentence(rollback_ok)}",
                diagnostics=(*self._post_validation.errors, *rollback_diagnostics),
                rollback_attempted=True,
                rollback_succeeded=rollback_ok,
                user_action_required=not rollback_ok,
            )

        try:
            self._verification = platform.verify_connection(profile)
        except ModelBridgeError as exc:
            self._verification = VerificationResult(
                verified=False,
                depth=VerificationDepth.STATIC,
                checks=(
                    VerificationCheck(
                        name="verification.error", passed=False, detail=redact_exception(exc)
                    ),
                ),
            )
        if not self._verification.verified:
            rollback_ok, rollback_diagnostics = self._rollback(snapshots)
            return self._finish(
                OperationOutcome.FAILURE,
                OperationPhase.VERIFY,
                f"verification failed at depth {self._verification.depth.value} "
                f"({_first_failure_detail(self._verification)}); "
                f"{self._rollback_sentence(rollback_ok)}",
                diagnostics=(
                    *self._check_diagnostics(self._verification),
                    *rollback_diagnostics,
                ),
                rollback_attempted=True,
                rollback_succeeded=rollback_ok,
                user_action_required=not rollback_ok,
            )

        suffix = (
            " (static verification only: the platform CLI was not available for a live check)"
            if self._verification.depth is VerificationDepth.STATIC
            else ""
        )
        return self._finish(
            OperationOutcome.SUCCESS,
            OperationPhase.COMPLETE,
            f"configuration updated and verified at depth {self._verification.depth.value}{suffix}",
            diagnostics=self._check_diagnostics(self._verification),
        )

    def _verify_without_changes(self, plan: ConfigurationPlan) -> SwitchOutcome:
        try:
            self._verification = self._platform.verify_connection(self._profile)
        except ModelBridgeError as exc:
            return self._finish(
                OperationOutcome.FAILURE,
                OperationPhase.VERIFY,
                f"verification failed: {redact_exception(exc)}",
            )
        if not self._verification.verified:
            return self._finish(
                OperationOutcome.FAILURE,
                OperationPhase.VERIFY,
                "no changes were required, but the existing configuration did not "
                f"verify ({_first_failure_detail(self._verification)})",
                diagnostics=self._check_diagnostics(self._verification),
                user_action_required=True,
            )
        return self._finish(
            OperationOutcome.SUCCESS,
            OperationPhase.COMPLETE,
            "no changes were required; the existing configuration already selects the "
            f"target and verified at depth {self._verification.depth.value}",
            diagnostics=(*plan.notes, *self._check_diagnostics(self._verification)),
        )

    def _create_backups(
        self, snapshots: list[FileSnapshot], plan: ConfigurationPlan
    ) -> list[BackupReference]:
        created: list[BackupReference] = []
        backup_id = f"{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}-{plan.plan_id[:8]}"
        root = self._paths.backup_dir / backup_id
        for index, snapshot in enumerate(snapshots):
            if not snapshot.existed or snapshot.data is None or snapshot.sha256 is None:
                continue
            destination = root / f"{index:02d}-{snapshot.path.name}"
            atomic_write_bytes(destination, snapshot.data)
            created.append(
                BackupReference(
                    backup_id=backup_id,
                    source_path=str(snapshot.path),
                    backup_path=str(destination),
                    sha256=snapshot.sha256,
                    size_bytes=snapshot.size_bytes if snapshot.size_bytes is not None else 0,
                    created_at=datetime.now(UTC),
                )
            )
        return created

    def _rollback(self, snapshots: list[FileSnapshot]) -> tuple[bool, tuple[str, ...]]:
        """Restore *snapshots*; verify each restore and report per-path problems."""
        problems: list[str] = []
        for snapshot in reversed(snapshots):
            try:
                if snapshot.existed and snapshot.data is not None and snapshot.sha256 is not None:
                    atomic_write_bytes(snapshot.path, snapshot.data)
                    if snapshot_file(snapshot.path).sha256 != snapshot.sha256:
                        problems.append(
                            f"{snapshot.path}: restored content does not match the recorded SHA-256"
                        )
                else:
                    if snapshot.path.exists():
                        snapshot.path.unlink()
                    if snapshot.path.exists():
                        problems.append(
                            f"{snapshot.path}: the file created by the change could not be removed"
                        )
            except OSError as exc:
                problems.append(redact_text(f"{snapshot.path}: {exc}"))
        diagnostics = list(problems)
        if problems:
            diagnostics.extend(
                f"backup available: {backup.source_path} <- {backup.backup_path}"
                for backup in self._backups
            )
        return (not problems, tuple(diagnostics))

    def _rollback_sentence(self, rollback_ok: bool) -> str:
        if rollback_ok:
            return "the previous state was restored from backup and verified"
        return (
            "automatic rollback did not fully succeed; manual repair is required "
            "(see diagnostics for backup locations)"
        )

    @staticmethod
    def _check_diagnostics(verification: VerificationResult) -> tuple[str, ...]:
        return tuple(
            f"{check.name}: {'pass' if check.passed else 'fail'} - {check.detail}"
            for check in verification.checks
        )

    def _finish(
        self,
        outcome: OperationOutcome,
        phase: OperationPhase,
        message: str,
        *,
        diagnostics: tuple[str, ...] = (),
        rollback_attempted: bool = False,
        rollback_succeeded: bool | None = None,
        user_action_required: bool = False,
    ) -> SwitchOutcome:
        finished_at = datetime.now(UTC)
        backup = self._backups[0] if self._backups else None
        combined = (*self._inspect_diagnostics, *diagnostics)[:100]
        result = OperationResult(
            operation_type=self._operation_type,
            outcome=outcome,
            phase_reached=phase,
            message=redact_text(message)[:4096] or "operation finished",
            provider_id=self._profile.provider_id,
            platform_id=self._profile.platform_id,
            model_id=self._profile.model_id,
            diagnostics=tuple(redact_text(item)[:2048] for item in combined),
            backup=backup,
            rollback_attempted=rollback_attempted,
            rollback_succeeded=rollback_succeeded,
            user_action_required=user_action_required,
            started_at=self._started_at,
            finished_at=finished_at,
        )
        result = self._record(result)
        return SwitchOutcome(
            result=result,
            assessment=self._assessment,
            plan=self._plan,
            pre_validation=self._pre_validation,
            post_validation=self._post_validation,
            verification=self._verification,
            backups=self._backups,
        )

    def _record(self, result: OperationResult) -> OperationResult:
        if self._audit is None:
            return result
        event = AuditEvent.from_operation_result(
            result,
            app_version=__version__,
            profile_id=self._profile.profile_id,
            verification_depth=(
                self._verification.depth if self._verification is not None else None
            ),
            affected_paths=self._plan.affected_paths if self._plan is not None else (),
            approved=self._approved,
        )
        try:
            self._audit.append(event)
        except OSError as exc:
            return result.model_copy(
                update={
                    "user_action_required": True,
                    "diagnostics": (
                        *result.diagnostics[:99],
                        f"audit log write failed: {redact_exception(exc)}",
                    ),
                }
            )
        return result


def _first_failure_detail(verification: VerificationResult) -> str:
    for check in verification.checks:
        if not check.passed:
            return check.detail or check.name
    return "no passing check was recorded"

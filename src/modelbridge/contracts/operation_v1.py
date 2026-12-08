"""Operation result contract, schema version 1.

Every ModelBridge activity that inspects, plans, changes, verifies or restores
configuration reports through the structures defined here.  This keeps CLI
output, audit records, and future API responses consistent, and makes redaction
guarantees reviewable in one place.

Phases mirror the configuration transaction defined in
``docs/security/CONFIGURATION_CHANGE_POLICY.md``; ``phase_reached`` records how far an
operation progressed before it stopped.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION: Literal[1] = 1


class _ContractModel(BaseModel):
    """Shared base for serialized data: immutable and strict about extra fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class OperationType(StrEnum):
    """Kinds of recorded operations."""

    PROVIDER_DISCOVERY = "provider_discovery"
    MODEL_DISCOVERY = "model_discovery"
    HEALTH_CHECK = "health_check"
    PLATFORM_DETECTION = "platform_detection"
    CONFIGURATION_PREVIEW = "configuration_preview"
    CONFIGURATION_APPLY = "configuration_apply"
    CONFIGURATION_VALIDATE = "configuration_validate"
    CONNECTION_VERIFY = "connection_verify"
    CONFIGURATION_ROLLBACK = "configuration_rollback"
    CAPABILITY_EXECUTE = "capability_execute"


class OperationPhase(StrEnum):
    """Ordered phases of a configuration transaction.

    The order listed here is the order of execution; an operation records the
    furthest phase it reached.
    """

    INSPECT = "inspect"
    PLAN = "plan"
    PREVIEW = "preview"
    APPROVAL = "approval"
    BACKUP = "backup"
    APPLY = "apply"
    VALIDATE = "validate"
    VERIFY = "verify"
    AUDIT = "audit"
    ROLLBACK = "rollback"
    COMPLETE = "complete"


class OperationOutcome(StrEnum):
    """Terminal state of an operation."""

    SUCCESS = "success"
    FAILURE = "failure"
    CANCELLED = "cancelled"
    """The user aborted before completion (for example declined the preview)."""
    REFUSED = "refused"
    """ModelBridge policy or permissions denied the operation."""
    DRY_RUN = "dry_run"
    """The operation stopped at the preview phase without modifying anything."""


class VerificationDepth(StrEnum):
    """How deeply a result was verified.

    ``STATIC`` only proves the configuration artefact parses and carries the
    expected values.  It never claims the platform can use the model.
    """

    STATIC = "static"
    LIVE_CONNECTION = "live_connection"
    END_TO_END = "end_to_end"


class ValidationResult(_ContractModel):
    """Outcome of validating a proposed or applied configuration."""

    ok: bool
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    schema_version: Literal[1] = SCHEMA_VERSION


class VerificationCheck(_ContractModel):
    """One named check performed during verification."""

    name: str = Field(min_length=1, max_length=256)
    passed: bool
    detail: str = Field(default="", max_length=2048)
    schema_version: Literal[1] = SCHEMA_VERSION


class VerificationResult(_ContractModel):
    """Outcome of verifying a connection at an explicit depth."""

    verified: bool
    depth: VerificationDepth
    checks: tuple[VerificationCheck, ...] = ()
    schema_version: Literal[1] = SCHEMA_VERSION


class BackupReference(_ContractModel):
    """Pointer to an immutable backup of a configuration file.

    Backups are never deleted silently; retention policy is documented in
    ``docs/security/CONFIGURATION_CHANGE_POLICY.md``.
    """

    backup_id: str = Field(min_length=1, max_length=64)
    source_path: str = Field(min_length=1, max_length=2048)
    backup_path: str = Field(min_length=1, max_length=2048)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=0)
    created_at: datetime
    schema_version: Literal[1] = SCHEMA_VERSION


class ConfigurationPlan(_ContractModel):
    """A proposed configuration change, built in memory and never applied yet.

    ``affected_paths`` bounds the blast radius: only these files may be touched.
    ``preview_lines`` is a human-readable diff summary; it must already be
    redacted because it may be displayed or stored.
    """

    plan_id: str = Field(default_factory=lambda: uuid.uuid4().hex, min_length=1, max_length=64)
    platform_id: str = Field(min_length=1, max_length=128)
    profile_id: str = Field(min_length=1, max_length=64)
    provider_id: str = Field(min_length=1, max_length=128)
    model_id: str = Field(min_length=1, max_length=256)
    modifies_files: bool
    is_destructive: bool = False
    """True when the change removes or replaces data in a way that a plain
    restore cannot obviously reverse; such plans require additional approval."""
    affected_paths: tuple[str, ...] = ()
    preview_lines: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    created_at: datetime
    schema_version: Literal[1] = SCHEMA_VERSION


class OperationResult(_ContractModel):
    """Standardised, redacted record of an operation.

    ``message`` and ``diagnostics`` must contain no credential material; the
    helpers in :mod:`modelbridge.security.redaction` exist for that purpose.
    """

    operation_id: str = Field(default_factory=lambda: uuid.uuid4().hex, min_length=1, max_length=64)
    operation_type: OperationType
    outcome: OperationOutcome
    phase_reached: OperationPhase
    message: str = Field(min_length=1, max_length=4096)
    provider_id: str | None = Field(default=None, max_length=128)
    platform_id: str | None = Field(default=None, max_length=128)
    model_id: str | None = Field(default=None, max_length=256)
    diagnostics: tuple[str, ...] = ()
    backup: BackupReference | None = None
    rollback_attempted: bool = False
    rollback_succeeded: bool | None = None
    """Meaningful only when ``rollback_attempted`` is True."""
    user_action_required: bool = False
    """True when the user must finish or repair something by hand; the message
    explains what."""
    started_at: datetime
    finished_at: datetime | None = None
    schema_version: Literal[1] = SCHEMA_VERSION

    @field_validator("diagnostics")
    @classmethod
    def _diagnostics_bounded(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if len(value) > 100:
            raise ValueError("diagnostics is limited to 100 entries")
        return value

    @model_validator(mode="after")
    def _rollback_coherence(self) -> OperationResult:
        if not self.rollback_attempted and self.rollback_succeeded is not None:
            raise ValueError("rollback_succeeded requires rollback_attempted")
        if self.finished_at is not None and self.finished_at < self.started_at:
            raise ValueError("finished_at must not be earlier than started_at")
        return self

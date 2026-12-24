"""Permission Enrollment UI Surface (M4.7).

Provides API endpoints and data structures for the ALLOW/ASK/DENY
enrollment user interface, including pending approvals, policy management,
and approval workflows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any

from modelbridge.permissions import (
    ApprovalRecord,
    AuthorizationEngine,
    Permission,
    Scope,
)


class EnrollmentStatus(Enum):
    """Status of a permission enrollment."""

    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"
    EXPIRED = "expired"
    REVOKED = "revoked"


class EnrollmentAction(Enum):
    """Actions that can be performed on enrollments."""

    ENROLL = "enroll"
    APPROVE = "approve"
    DENY = "deny"
    REVOKE = "revoke"
    EXTEND = "extend"


@dataclass(frozen=True, slots=True)
class EnrollmentRequest:
    """Request to enroll an action with specific permissions."""

    action: str
    display_name: str
    description: str
    default_decision: Permission
    required_scopes: set[Scope]
    caller: str
    context: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    requested_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True, slots=True)
class EnrollmentRecord:
    """Record of a permission enrollment."""

    enrollment_id: str
    action: str
    display_name: str
    description: str
    status: EnrollmentStatus
    default_decision: Permission
    required_scopes: set[Scope]
    approval_record: ApprovalRecord | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    expires_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def is_pending(self) -> bool:
        return self.status == EnrollmentStatus.PENDING

    def is_approved(self) -> bool:
        return self.status == EnrollmentStatus.APPROVED

    def is_expired(self) -> bool:
        if self.expires_at is None:
            return False
        return datetime.now(UTC) > self.expires_at


class EnrollmentManager:
    """Manages permission enrollments for the UI surface.

    Provides APIs for listing pending enrollments, approving/denying,
    and managing enrollment lifecycle.
    """

    def __init__(
        self,
        authorization_engine: AuthorizationEngine,
        enrollment_path: Path | None = None,
    ) -> None:
        self._engine = authorization_engine
        self._enrollment_path = enrollment_path
        self._enrollments: dict[str, EnrollmentRecord] = {}
        self._load_enrollments()

    def _load_enrollments(self) -> None:
        """Load enrollments from disk."""
        if self._enrollment_path is None or not self._enrollment_path.exists():
            return
        # Implementation would load from JSON
        pass

    def _save_enrollments(self) -> None:
        """Save enrollments to disk."""
        if self._enrollment_path is None:
            return
        # Implementation would save to JSON
        pass

    # -- Enrollment CRUD ----------------------------------------------------

    def enroll_action(self, request: EnrollmentRequest) -> EnrollmentRecord:
        """Enroll a new action with permission policy.

        Args:
            request: The enrollment request.

        Returns:
            The created enrollment record.
        """
        enrollment_id = (
            f"enr-{request.action.replace('.', '-')}-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
        )

        # Register the policy in the authorization engine
        self._engine.register_policy(
            request.action,
            request.default_decision,
            request.required_scopes,
        )

        enrollment = EnrollmentRecord(
            enrollment_id=enrollment_id,
            action=request.action,
            display_name=request.display_name,
            description=request.description,
            status=EnrollmentStatus.PENDING,
            default_decision=request.default_decision,
            required_scopes=request.required_scopes,
        )

        self._enrollments[enrollment_id] = enrollment
        self._save_enrollments()
        return enrollment

    def get_enrollment(self, enrollment_id: str) -> EnrollmentRecord | None:
        """Get an enrollment by ID."""
        return self._enrollments.get(enrollment_id)

    def get_enrollment_by_action(self, action: str) -> EnrollmentRecord | None:
        """Get an enrollment by action name."""
        for enrollment in self._enrollments.values():
            if enrollment.action == action:
                return enrollment
        return None

    def list_enrollments(
        self,
        status: EnrollmentStatus | None = None,
        caller: str | None = None,
    ) -> list[EnrollmentRecord]:
        """List enrollments, optionally filtered by status or caller."""
        enrollments = list(self._enrollments.values())
        if status is not None:
            enrollments = [e for e in enrollments if e.status == status]
        if caller is not None:
            enrollments = [e for e in enrollments if e.metadata.get("caller") == caller]
        return sorted(enrollments, key=lambda e: e.created_at, reverse=True)

    def list_pending_enrollments(self) -> list[EnrollmentRecord]:
        """List all pending enrollments."""
        return self.list_enrollments(status=EnrollmentStatus.PENDING)

    # -- Approval workflow --------------------------------------------------

    def approve_enrollment(
        self,
        enrollment_id: str,
        approved_by: str = "user",
    ) -> EnrollmentRecord:
        """Approve a pending enrollment."""
        enrollment = self._enrollments.get(enrollment_id)
        if enrollment is None:
            raise ValueError(f"Enrollment {enrollment_id!r} not found")
        if enrollment.status != EnrollmentStatus.PENDING:
            raise ValueError(f"Enrollment {enrollment_id!r} is not pending")

        approval = self._engine.approve_request(enrollment.action, approved_by)

        updated = EnrollmentRecord(
            enrollment_id=enrollment.enrollment_id,
            action=enrollment.action,
            display_name=enrollment.display_name,
            description=enrollment.description,
            status=EnrollmentStatus.APPROVED,
            default_decision=enrollment.default_decision,
            required_scopes=enrollment.required_scopes,
            approval_record=approval,
            created_at=enrollment.created_at,
            updated_at=datetime.now(UTC),
            expires_at=enrollment.expires_at,
            metadata=enrollment.metadata,
        )
        self._enrollments[enrollment_id] = updated
        self._save_enrollments()
        return updated

    def deny_enrollment(self, enrollment_id: str, denied_by: str = "user") -> EnrollmentRecord:
        """Deny a pending enrollment."""
        enrollment = self._enrollments.get(enrollment_id)
        if enrollment is None:
            raise ValueError(f"Enrollment {enrollment_id!r} not found")
        if enrollment.status != EnrollmentStatus.PENDING:
            raise ValueError(f"Enrollment {enrollment_id!r} is not pending")

        # Update the policy to DENY
        self._engine.register_policy(enrollment.action, Permission.DENY, enrollment.required_scopes)

        updated = EnrollmentRecord(
            enrollment_id=enrollment.enrollment_id,
            action=enrollment.action,
            display_name=enrollment.display_name,
            description=enrollment.description,
            status=EnrollmentStatus.DENIED,
            default_decision=Permission.DENY,
            required_scopes=enrollment.required_scopes,
            created_at=enrollment.created_at,
            updated_at=datetime.now(UTC),
            metadata=enrollment.metadata,
        )
        self._enrollments[enrollment_id] = updated
        self._save_enrollments()
        return updated

    def revoke_enrollment(self, enrollment_id: str, revoked_by: str = "user") -> EnrollmentRecord:
        """Revoke an approved enrollment."""
        enrollment = self._enrollments.get(enrollment_id)
        if enrollment is None:
            raise ValueError(f"Enrollment {enrollment_id!r} not found")
        if enrollment.status != EnrollmentStatus.APPROVED:
            raise ValueError(f"Enrollment {enrollment_id!r} is not approved")

        self._engine.revoke_approval(enrollment.action)

        updated = EnrollmentRecord(
            enrollment_id=enrollment.enrollment_id,
            action=enrollment.action,
            display_name=enrollment.display_name,
            description=enrollment.description,
            status=EnrollmentStatus.REVOKED,
            default_decision=enrollment.default_decision,
            required_scopes=enrollment.required_scopes,
            created_at=enrollment.created_at,
            updated_at=datetime.now(UTC),
            metadata=enrollment.metadata,
        )
        self._enrollments[enrollment_id] = updated
        self._save_enrollments()
        return updated

    def extend_enrollment(
        self,
        enrollment_id: str,
        expires_at: datetime,
        extended_by: str = "user",
    ) -> EnrollmentRecord:
        """Extend an enrollment expiration."""
        enrollment = self._enrollments.get(enrollment_id)
        if enrollment is None:
            raise ValueError(f"Enrollment {enrollment_id!r} not found")

        updated = EnrollmentRecord(
            enrollment_id=enrollment.enrollment_id,
            action=enrollment.action,
            display_name=enrollment.display_name,
            description=enrollment.description,
            status=enrollment.status,
            default_decision=enrollment.default_decision,
            required_scopes=enrollment.required_scopes,
            approval_record=enrollment.approval_record,
            created_at=enrollment.created_at,
            updated_at=datetime.now(UTC),
            expires_at=expires_at,
            metadata={**enrollment.metadata, "extended_by": extended_by},
        )
        self._enrollments[enrollment_id] = updated
        self._save_enrollments()
        return updated

    # -- UI helpers ---------------------------------------------------------

    def get_enrollment_summary(self) -> dict[str, Any]:
        """Get summary statistics for the enrollment UI."""
        all_enrollments = list(self._enrollments.values())
        pending = [e for e in all_enrollments if e.status == EnrollmentStatus.PENDING]
        approved = [e for e in all_enrollments if e.status == EnrollmentStatus.APPROVED]
        denied = [e for e in all_enrollments if e.status == EnrollmentStatus.DENIED]
        revoked = [e for e in all_enrollments if e.status == EnrollmentStatus.REVOKED]
        expired = [e for e in all_enrollments if e.is_expired()]

        return {
            "total": len(all_enrollments),
            "pending": len(pending),
            "approved": len(approved),
            "denied": len(denied),
            "revoked": len(revoked),
            "expired": len(expired),
            "actions": [
                {
                    "enrollment_id": e.enrollment_id,
                    "action": e.action,
                    "display_name": e.display_name,
                    "status": e.status.value,
                    "default_decision": e.default_decision.value,
                    "scopes": [s.value for s in e.required_scopes],
                    "created_at": e.created_at.isoformat(),
                    "updated_at": e.updated_at.isoformat(),
                    "expires_at": e.expires_at.isoformat() if e.expires_at else None,
                }
                for e in all_enrollments
            ],
        }

    def get_pending_approvals_for_ui(self) -> list[dict[str, Any]]:
        """Get pending approvals formatted for UI display."""
        pending = self.list_pending_enrollments()
        return [
            {
                "enrollment_id": e.enrollment_id,
                "action": e.action,
                "display_name": e.display_name,
                "description": e.description,
                "default_decision": e.default_decision.value,
                "scopes": [s.value for s in e.required_scopes],
                "created_at": e.created_at.isoformat(),
                "metadata": e.metadata,
            }
            for e in pending
        ]


# -- Predefined enrollment actions for common operations ---------------------

COMMON_ENROLLMENT_ACTIONS: list[EnrollmentRequest] = [
    EnrollmentRequest(
        action="profile.switch",
        display_name="Switch Profile",
        description="Switch the active connection profile",
        default_decision=Permission.ASK,
        required_scopes={Scope.WRITE, Scope.CREDENTIAL},
        caller="dashboard",
        context={"category": "profile_management"},
    ),
    EnrollmentRequest(
        action="model.download",
        display_name="Download Model",
        description="Download and install a new model from a provider",
        default_decision=Permission.ASK,
        required_scopes={Scope.WRITE, Scope.NETWORK, Scope.CREDENTIAL},
        caller="dashboard",
        context={"category": "model_management"},
    ),
    EnrollmentRequest(
        action="provider.configure",
        display_name="Configure Provider",
        description="Add or modify a provider configuration",
        default_decision=Permission.ASK,
        required_scopes={Scope.WRITE, Scope.CREDENTIAL, Scope.ADMIN},
        caller="dashboard",
        context={"category": "provider_management"},
    ),
    EnrollmentRequest(
        action="credential.store",
        display_name="Store Credential",
        description="Store a new credential reference in the vault",
        default_decision=Permission.ASK,
        required_scopes={Scope.CREDENTIAL, Scope.ADMIN},
        caller="dashboard",
        context={"category": "credential_management"},
    ),
    EnrollmentRequest(
        action="credential.delete",
        display_name="Delete Credential",
        description="Delete a credential reference from the vault",
        default_decision=Permission.DENY,
        required_scopes={Scope.CREDENTIAL, Scope.ADMIN},
        caller="dashboard",
        context={"category": "credential_management"},
    ),
    EnrollmentRequest(
        action="config.rollback",
        display_name="Rollback Configuration",
        description="Rollback to a previous configuration version",
        default_decision=Permission.ASK,
        required_scopes={Scope.ADMIN},
        caller="dashboard",
        context={"category": "configuration_management"},
    ),
    EnrollmentRequest(
        action="capability.execute",
        display_name="Execute Capability",
        description="Execute a registered capability handler",
        default_decision=Permission.ALLOW,
        required_scopes={Scope.EXECUTE},
        caller="api",
        context={"category": "capability_execution"},
    ),
]


__all__ = [
    "COMMON_ENROLLMENT_ACTIONS",
    "EnrollmentAction",
    "EnrollmentManager",
    "EnrollmentRecord",
    "EnrollmentRequest",
    "EnrollmentStatus",
]

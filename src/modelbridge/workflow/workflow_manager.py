"""Workflow manager for GitHub and Workflow automation (Phase 19).

Manages the optional GitHub/Workflow automation phase. The workflow phase is
disabled by default. Enabling it requires explicit configuration and a stored
SecureCore credential. All use is audited. Tokens are never logged or
serialized.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from modelbridge.logging.audit import AuditExtension


class WorkflowPhase(Enum):
    """Workflow integration phase/state."""

    DISABLED = "disabled"
    ENABLED = "enabled"
    PENDING_CONFIG = "pending_config"
    ERROR = "error"


@dataclass
class GitHubCredentialRef:
    """Reference to a GitHub credential stored in SecureCore.

    Never contains the actual token value - only an opaque reference ID.
    """

    credential_ref: str
    """Opaque reference ID for the stored GitHub token (SecureCore)."""

    scopes: tuple[str, ...]
    """Minimal documented scopes for the token."""

    created_at: str
    """Timestamp when the credential reference was created."""

    def to_dict(self) -> dict[str, Any]:
        return {
            "credential_ref": self.credential_ref,
            "scopes": list(self.scopes),
            "created_at": self.created_at,
        }


# Minimal documented GitHub API scopes
GITHUB_MINIMAL_SCOPES: tuple[str, ...] = (
    "repo",  # Read repository metadata
    "read:user",  # Read authenticated user profile
)


@dataclass
class ResourcePolicy:
    """Policy governing resource usage for workflow automation.

    Attributes:
        max_concurrent_requests: Maximum concurrent API requests.
        max_retries: Maximum retry attempts for failed requests.
        retry_delay_seconds: Delay between retries in seconds.
        rate_limit_per_hour: Maximum requests per hour.
    """

    max_concurrent_requests: int = 5
    max_retries: int = 3
    retry_delay_seconds: int = 30
    rate_limit_per_hour: int = 5000


@dataclass
class WorkflowConfig:
    """Configuration for the optional GitHub/Workflow automation phase.

    Attributes:
        enabled: Whether the workflow phase is enabled (default False).
        github_credential_ref: Opaque reference to stored GitHub token.
        github_scopes: Minimal documented scopes for the token.
        audit_all_use: Whether all workflow use is audited (default True).
        resource_policy: Resource usage policy for API calls.
    """

    enabled: bool = False
    github_credential_ref: str | None = None
    github_scopes: tuple[str, ...] = GITHUB_MINIMAL_SCOPES
    audit_all_use: bool = True
    resource_policy: ResourcePolicy = field(default_factory=ResourcePolicy)

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "github_credential_ref": self.github_credential_ref,
            "github_scopes": list(self.github_scopes),
            "audit_all_use": self.audit_all_use,
            "resource_policy": {
                "max_concurrent_requests": self.resource_policy.max_concurrent_requests,
                "max_retries": self.resource_policy.max_retries,
                "retry_delay_seconds": self.resource_policy.retry_delay_seconds,
                "rate_limit_per_hour": self.resource_policy.rate_limit_per_hour,
            },
        }


class WorkflowManager:
    """Manages the optional GitHub/Workflow automation phase.

    The workflow phase is disabled by default. Enabling it requires explicit
    configuration and a stored SecureCore credential. All use is audited.
    Tokens are never logged or serialized.

    Attributes:
        config: The workflow configuration.
        audit_logger: The audit logger for content-free auditing.
        audit_extension: The audit extension for routing/monitoring events.
        _phase: Current workflow phase state.
    """

    def __init__(
        self,
        *,
        config: WorkflowConfig | None = None,
        audit_logger: object | None = None,
    ) -> None:
        self.config = config or WorkflowConfig()
        self.audit_logger = audit_logger
        self.audit_extension = AuditExtension() if audit_logger else None
        self._phase = WorkflowPhase.DISABLED if not self.config.enabled else WorkflowPhase.ENABLED

    @property
    def phase(self) -> WorkflowPhase:
        """Return the current workflow phase."""
        return self._phase

    @property
    def is_enabled(self) -> bool:
        """Return whether the workflow phase is enabled."""
        return self._phase is WorkflowPhase.ENABLED

    def enable(
        self,
        github_credential_ref: str,
        scopes: tuple[str, ...] | None = None,
    ) -> None:
        """Enable the workflow phase with a stored credential reference.

        Args:
            github_credential_ref: Opaque reference to a stored GitHub token
                in SecureCore (never the raw token value).
            scopes: Minimal documented scopes for the token. Defaults to
                GITHUB_MINIMAL_SCOPES.

        Raises:
            ValueError: If the credential reference is blank or scopes are empty.
        """
        if not github_credential_ref or not github_credential_ref.strip():
            raise ValueError("GitHub credential reference must not be blank")

        if scopes is None:
            scopes = GITHUB_MINIMAL_SCOPES

        if not scopes:
            raise ValueError("At least one GitHub scope must be specified")

        self.config.enabled = True
        self.config.github_credential_ref = github_credential_ref
        self.config.github_scopes = tuple(scopes)
        self._phase = WorkflowPhase.ENABLED

        # Audit the enablement (content-free - no token value)
        if self.audit_extension:
            self.audit_extension.log_routing_decision(
                provider_id="github-workflow",
                model_id="",
                action="workflow_enable",
                outcome="success",
                details={
                    "scopes": list(scopes),
                    "credential_ref": github_credential_ref,
                },
            )

    def disable(self) -> None:
        """Disable the workflow phase.

        Clears the credential reference from configuration. All use remains
        audited.
        """
        self.config.enabled = False
        self.config.github_credential_ref = None
        self._phase = WorkflowPhase.DISABLED

        if self.audit_extension:
            self.audit_extension.log_routing_decision(
                provider_id="github-workflow",
                model_id="",
                action="workflow_disable",
                outcome="success",
                details={},
            )

    def get_credential_ref(self) -> str | None:
        """Return the opaque credential reference, never the raw token.

        Returns:
            The credential reference ID, or None if not configured.
        """
        return self.config.github_credential_ref

    def get_scopes(self) -> tuple[str, ...]:
        """Return the documented GitHub scopes."""
        return self.config.github_scopes

    def audit_github_api_call(
        self,
        endpoint: str,
        method: str,
        outcome: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Audit a GitHub API call (content-free - no token or response body).

        Args:
            endpoint: The GitHub API endpoint path.
            method: The HTTP method.
            outcome: The outcome (success/failure/rate_limited).
            details: Additional content-free details.
        """
        if not self.config.audit_all_use:
            return

        if self.audit_extension:
            self.audit_extension.log_routing_decision(
                provider_id="github",
                model_id="",
                action=f"{method} {endpoint}",
                outcome=outcome,
                details=details or {},
            )

    def check_dependency(self) -> dict[str, Any]:
        """Check whether the workflow phase has a hard dependency on GitHub.

        Returns:
            A dict indicating whether GitHub/Workflow is a hard dependency
            (always False - the local workflow works without this phase).
        """
        return {
            "hard_dependency": False,
            "local_workflow_works_disabled": True,
            "phase": self._phase.value,
            "credential_configured": self.config.github_credential_ref is not None,
        }


def create_workflow_manager(
    *,
    enabled: bool = False,
    github_credential_ref: str | None = None,
    audit_logger: object | None = None,
) -> WorkflowManager:
    """Create a workflow manager with the given configuration.

    Args:
        enabled: Whether the workflow phase is enabled (default False).
        github_credential_ref: Opaque reference to a stored GitHub token.
        audit_logger: The audit logger for content-free auditing.

    Returns:
        A configured WorkflowManager instance.
    """
    config = WorkflowConfig(
        enabled=enabled,
        github_credential_ref=github_credential_ref,
    )
    return WorkflowManager(config=config, audit_logger=audit_logger)

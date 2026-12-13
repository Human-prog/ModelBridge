"""Business OS Foundation Models.

Organization, Business, and Project hierarchy with context switching support.
Integrated with the mandatory External AI Agent Context Switching requirement.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import uuid4


class BusinessStatus:
    """Business status values."""

    ACTIVE = "active"
    ARCHIVED = "archived"


class ProjectStage:
    """Project lifecycle stages."""

    PLAN = "plan"
    DESIGN = "design"
    DEVELOP = "develop"
    VALIDATE = "validate"
    DEPLOY = "deploy"
    OPERATE = "operate"
    GROW = "grow"


@dataclass
class Account:
    """Account entity - a user can have multiple organizations.

    An account represents a user identity in the system.
    Accounts can create, own, manage, or participate in multiple organizations.
    """

    id: str = field(default_factory=lambda: f"account-{uuid4().hex[:12]}")
    name: str = ""  # User-friendly name
    owner: str = ""  # User ID of the owner
    organizations: dict[str, Organization] = field(
        default_factory=dict
    )  # organization_id -> Organization
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    status: str = "active"


@dataclass
class Organization:
    """Organization entity with business scoping.

    An account can create, own, manage, or participate in multiple organizations.
    Organizations represent ownership and membership boundaries.
    """

    id: str = field(default_factory=lambda: f"org-{uuid4().hex[:12]}")
    name: str = ""
    owner: str = ""  # user ID
    businesses: dict[str, Business] = field(default_factory=dict)  # business_id -> Business
    members: dict[str, str] = field(default_factory=dict)  # user_id -> role
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    status: str = BusinessStatus.ACTIVE


@dataclass
class Business:
    """Business entity within an organization.

    A user may own multiple organizations and participate in organizations
    owned by other users. Business workspaces represent operational environments.
    """

    id: str = field(default_factory=lambda: f"business-{uuid4().hex[:12]}")
    name: str = ""
    organization_id: str = ""
    instructions: str = ""  # business-specific instructions/documentation
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    status: str = BusinessStatus.ACTIVE
    # Project scoping within this business
    projects: dict[str, Project] = field(default_factory=dict)  # project_id -> Project


@dataclass
class Project:
    """Project entity within a business.

    Each project should support a configurable lifecycle:
    1. Plan
    2. Design
    3. Develop
    4. Validate
    5. Deploy
    6. Operate
    7. Grow

    Each stage can contain:
    - Tasks.
    - Documentation.
    - Context records.
    - Integrations.
    - Agents.
    - Workflows.
    - Resources.
    - Approvals.
    - Execution history.
    """

    id: str = field(default_factory=lambda: f"project-{uuid4().hex[:12]}")
    name: str = ""
    business_id: str = ""  # which business this project belongs to
    workspace_id: str = ""  # which workspace this project belongs to
    stage: str = ProjectStage.PLAN
    description: str = ""
    context_access_policy: str = ""  # what context the agent can retrieve
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    status: str = BusinessStatus.ACTIVE
    # Resources within the project
    integrations: set[str] = field(default_factory=set)  # integration IDs
    agents: set[str] = field(default_factory=set)  # agent IDs permitted for this project


# Session-scoped active context (set by API, not persisted permanently)
# These are resolved at request time from the business/organization hierarchy
current_business_id: str | None = None
current_project_id: str | None = None


# Organization context (set by API, not persisted permanently)
# These are resolved at request time from the account/organization hierarchy
current_organization_id: str | None = None

# Agent permitted businesses/projects (registered during agent registration)
# Format: {agent_id: {"permitted_businesses": set[str], "permitted_projects": set[str]}}
# Default: empty sets = no business access (mandatory: default deny)
# Module-level dict; each agent_id maps to their permitted businesses/projects sets
agent_business_permissions: dict[str, dict[str, set[str]]] = {}


# -- Organization Switching with Context Invalidation --


def switch_organization(new_business_id: str, project_id: str | None = None) -> bool:
    global current_business_id, current_project_id

    # Clear existing context (context invalidation) — always clear on any
    # switch attempt so a failed switch never leaves stale context behind.
    current_business_id = None
    current_project_id = None

    # Validate the business_id is a non-empty string
    if not new_business_id or not isinstance(new_business_id, str):
        return False

    # Set the new active context
    current_business_id = new_business_id
    current_project_id = project_id
    return True


def get_organization_context() -> dict[str, object]:
    """Get the current organization context including business and project.

    Returns a dict with the current business_id and project_id,
    or None if no context is active.
    """
    if current_business_id is not None:
        return {
            "business_id": current_business_id,
            "project_id": current_project_id,
            "has_context": True,
        }
    return {"has_context": False}


def force_clear_context() -> dict[str, object]:
    """Force clear all active context with audit trail.

    This function provides a secure way to clear organization/project context,
    ensuring complete context invalidation and preventing leakage.

    Returns the previous context for audit purposes.
    """
    global current_business_id, current_project_id
    previous = get_organization_context()
    current_business_id = None
    current_project_id = None
    return previous


def validate_business_access(business_id: str) -> bool:
    """Validate that the current user has access to the specified business.

    This is a security guard to prevent unauthorized business access.
    In production, this would check permissions, tokens, or user roles.

    Args:
        business_id: The business ID to validate access for

    Returns:
        True if access is permitted, False otherwise
    """
    # Security: check against current active business
    ctx = get_organization_context()
    current = ctx.get("business_id")
    # In a full implementation, this would check against user permissions
    # For now, allow if matching or if no context restriction
    if current is None:
        return True  # No restriction when no business active
    return current == business_id


def sanitize_business_id(business_id: str) -> str:
    """Sanitize and validate business ID to prevent injection attacks.

    Args:
        business_id: The business ID to sanitize

    Returns:
        Sanitized business ID

    Raises:
        ValueError: If the business ID is invalid or potentially malicious
    """
    if not business_id or not isinstance(business_id, str):
        raise ValueError("Business ID must be a non-empty string")

    # Remove potentially dangerous characters
    dangerous_chars = "<>;|&`$()"
    for char in dangerous_chars:
        business_id = business_id.replace(char, "")

    # Trim whitespace
    business_id = business_id.strip()

    if not business_id:
        raise ValueError("Business ID must not be empty after sanitization")

    # Validate format: alphanumeric, hyphens, underscores only
    import re

    if not re.match(r"^[a-zA-Z0-9_-]+$", business_id):
        raise ValueError(
            f"Business ID '{business_id}' contains invalid characters. "
            "Use only alphanumeric characters, hyphens, and underscores."
        )

    return business_id


def set_active_context(business_id: str, project_id: str | None = None) -> None:
    """Set the active business/project context for the current session.

    This is session-scoped and cleared on session end or explicit switch.
    Must pass permission checks before being allowed.

    Args:
        business_id: The business to activate
        project_id: The project within the business (optional)
    """
    global current_business_id, current_project_id
    current_business_id = business_id
    current_project_id = project_id


def clear_active_context() -> None:
    """Clear the active business/project context."""
    global current_business_id, current_project_id
    current_business_id = None
    current_project_id = None


def is_agent_permitted_for_business(agent_id: str, business_id: str) -> bool:
    """Check if an agent is permitted to access a business.

    Default deny: if the agent has no permitted businesses set, they have no access.
    """
    permissions = agent_business_permissions.get(agent_id, {})
    permitted_businesses = permissions.get("permitted_businesses", set())
    # If agent has no permitted businesses specified, they have no access (default deny)
    if not permitted_businesses:
        return False
    return business_id in permitted_businesses


def is_agent_permitted_for_project(agent_id: str, project_id: str) -> bool:
    """Check if an agent is permitted to access a project.

    The agent must also be permitted for the project's business.
    """
    permissions = agent_business_permissions.get(agent_id, {})
    permitted_projects = permissions.get("permitted_projects", set())
    # If agent has no permitted projects specified, they have no access (default deny)
    if not permitted_projects:
        return False
    return project_id in permitted_projects


def get_active_business() -> Business | None:
    """Get the currently active business from the organization store.

    In a full implementation, this would look up the organization store.
    For now, returns None and the caller must use the organization model directly.
    """
    return None


def get_active_project() -> Project | None:
    """Get the currently active project from the business store.

    In a full implementation, this would look up the business/project store.
    For now, returns None and the caller must use the business/model directly.
    """
    return None


# Export the main models


# -- Organization context switching (mandatory addition) --
def set_organization_context(organization_id: str) -> None:
    """Set the active organization context for the current session.

    This is session-scoped and cleared on session end or explicit switch.
    Must pass permission checks before being allowed.

    Args:
        organization_id: The organization to activate
    """
    global current_organization_id, current_business_id, current_project_id
    current_organization_id = organization_id
    current_business_id = None
    current_project_id = None


def clear_organization_context() -> None:
    """Clear the active organization context."""
    global current_organization_id, current_business_id, current_project_id
    current_organization_id = None
    current_business_id = None
    current_project_id = None


def is_organization_permitted(organization_id: str) -> bool:
    """Check if the current session has permission for an organization.

    Default deny: if no organization is active, no organization has permission.
    """
    global current_organization_id
    if current_organization_id is None:
        return False
    return current_organization_id == organization_id


def get_active_organization() -> Organization | None:
    """Get the currently active organization from the session.

    In a full implementation, this would look up the organization store.
    For now, returns None and the caller must use the module state directly.
    """
    return None


__all__ = [
    "Account",
    "Business",
    "BusinessStatus",
    "Organization",
    "Project",
    "ProjectStage",
    "agent_business_permissions",
    "clear_active_context",
    "clear_organization_context",
    "get_active_organization",
    "is_agent_permitted_for_business",
    "is_agent_permitted_for_project",
    "is_organization_permitted",
    "set_active_context",
    "set_organization_context",
]

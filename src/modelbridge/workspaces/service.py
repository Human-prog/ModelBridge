"""Workspace and membership management service.

Phase 2 (extended): Account and workspace management building on the authentication
foundation from Phase 1. Provides workspace creation, membership management, role-based
access control, and team/collaboration features for Phase 5.

Team structure:
- Teams are nested within workspaces
- Each team has an owner and members with roles
- Teams can have independent entitlements based on the workspace plan
"""

from __future__ import annotations

import base64
import hashlib
import logging
from datetime import UTC, datetime
from typing import Any, cast

from modelbridge.auth.account import (
    _FREE_PLAN,
)
from modelbridge.config.paths import resolve_paths
from modelbridge.persistence.storage import StorageEngine

_LOGGER = logging.getLogger(__name__)

# Team-related constants
_TEAM_FEATURES = {
    "free": {"max_teams": 1, "roles": ["owner", "member"]},
    "pro": {"max_teams": 5, "roles": ["owner", "admin", "member"]},
    "enterprise": {"max_teams": -1, "roles": ["owner", "admin", "member"]},
}


class WorkspaceError(Exception):
    """Base class for workspace management errors."""


class WorkspaceNotFoundError(WorkspaceError):
    """Raised when a workspace is not found."""


class MembershipNotFoundError(WorkspaceError):
    """Raised when a membership is not found."""


class WorkspaceAlreadyExistsError(WorkspaceError):
    """Raised when attempting to create a workspace that already exists."""


class MembershipAlreadyExistsError(WorkspaceError):
    """Raised when attempting to add a member that already exists."""


class InsufficientPermissionsError(WorkspaceError):
    """Raised when a user lacks sufficient permissions."""


class TeamNotFoundError(WorkspaceError):
    """Raised when a team is not found or does not belong to a workspace."""


class WorkspaceService:
    """Workspace and membership management service."""

    def __init__(self, storage: StorageEngine | None = None) -> None:
        self._paths = resolve_paths()
        self._storage = storage or StorageEngine(state_dir=self._paths.storage_dir)

    # ---- Workspace management ----

    def create_workspace(
        self,
        name: str,
        owner_id: str,
        description: str | None = None,
    ) -> dict[str, Any]:
        """Create a new workspace owned by the specified user.

        Args:
            name: Workspace display name (unique within the system).
            owner_id: Account ID of the workspace owner.
            description: Optional workspace description.

        Returns:
            Workspace dictionary with metadata.

        Raises:
            WorkspaceAlreadyExistsError: If a workspace with this name already exists.
            WorkspaceNotFoundError: If the owner account doesn't exist.
        """
        # Verify owner exists
        owner = self._storage.find_account_by_id(owner_id)
        if owner is None:
            raise WorkspaceNotFoundError(f"Owner account not found: {owner_id}")

        # Check if workspace name already exists
        existing = self._storage.find_workspace_by_name(name)
        if existing is not None:
            raise WorkspaceAlreadyExistsError(f"Workspace already exists with name: {name}")

        workspace_id = (
            base64.urlsafe_b64encode(
                hashlib.sha256(
                    f"modelbridge:workspace:{name}:{datetime.now(UTC).isoformat()}".encode()
                ).digest()
            )
            .decode()
            .rstrip("=")
        )

        workspace_data: dict[str, Any] = {
            "id": workspace_id,
            "name": name,
            "description": description or "",
            "owner_id": owner_id,
            "created_at": datetime.now(UTC).isoformat(),
            "member_count": 1,  # Owner is automatically a member
        }

        self._storage.upsert_workspace(workspace_data)

        # Auto-add owner as admin member
        self.add_member(workspace_id, owner_id, role="admin")

        _LOGGER.info("Workspace created: %s (owner: %s)", name, owner_id)

        return workspace_data

    def get_workspace(self, workspace_id: str) -> dict[str, Any]:
        """Get workspace details by ID.

        Args:
            workspace_id: The workspace's stable identifier.

        Returns:
            Workspace dictionary if found.

        Raises:
            WorkspaceNotFoundError: If the workspace doesn't exist.
        """
        workspace = self._storage.find_workspace_by_id(workspace_id)
        if workspace is None:
            raise WorkspaceNotFoundError(f"Workspace not found: {workspace_id}")
        return workspace

    def list_workspaces(self) -> list[dict[str, Any]]:
        """List all workspaces.

        Returns:
            List of workspace dictionaries.
        """
        return self._storage.list_workspaces()

    # ---- Membership management ----

    def add_member(
        self,
        workspace_id: str,
        user_id: str,
        role: str = "member",
    ) -> dict[str, Any]:
        """Add a member to a workspace.

        Args:
            workspace_id: The workspace's stable identifier.
            user_id: The account ID of the user to add.
            role: Member role ("admin" or "member"). Defaults to "member".

        Returns:
            Membership dictionary.

        Raises:
            WorkspaceNotFoundError: If the workspace doesn't exist.
            MembershipAlreadyExistsError: If the user is already a member.
            ValueError: If the user account doesn't exist.
        """
        # Verify workspace exists
        workspace = self._storage.find_workspace_by_id(workspace_id)
        if workspace is None:
            raise WorkspaceNotFoundError(f"Workspace not found: {workspace_id}")

        # Verify user exists
        if self._storage.find_account_by_id(user_id) is None:
            raise ValueError(f"User account not found: {user_id}")

        # Check if user is already a member
        existing = self._storage.find_membership_by_user_and_workspace(user_id, workspace_id)
        if existing is not None:
            raise MembershipAlreadyExistsError(
                f"User {user_id} is already a member of workspace {workspace_id}"
            )

        # Verify owner can add members (owner always can)
        # In a full implementation, would check owner permissions

        membership_id = (
            base64.urlsafe_b64encode(
                hashlib.sha256(
                    f"membership:{workspace_id}:{user_id}:{datetime.now(UTC).isoformat()}".encode()
                ).digest()
            )
            .decode()
            .rstrip("=")
        )

        membership_data: dict[str, Any] = {
            "id": membership_id,
            "workspace_id": workspace_id,
            "user_id": user_id,
            "role": role,
            "joined_at": datetime.now(UTC).isoformat(),
        }

        self._storage.upsert_membership(membership_data)

        # Increment workspace member count
        workspace = self._storage.find_workspace_by_id(workspace_id)
        if workspace:
            workspace["member_count"] = workspace.get("member_count", 0) + 1
            self._storage.upsert_workspace(workspace)

        _LOGGER.info("Member added: %s to workspace %s (role: %s)", user_id, workspace_id, role)

        return membership_data

    def remove_member(self, workspace_id: str, user_id: str) -> bool:
        """Remove a member from a workspace.

        Args:
            workspace_id: The workspace's stable identifier.
            user_id: The account ID of the user to remove.

        Returns:
            True if the member was removed, False if not found.

        Raises:
            WorkspaceNotFoundError: If the workspace doesn't exist.
        """
        # Verify workspace exists
        workspace = self._storage.find_workspace_by_id(workspace_id)
        if workspace is None:
            raise WorkspaceNotFoundError(f"Workspace not found: {workspace_id}")

        # Verify the user is a member
        membership = self._storage.find_membership_by_user_and_workspace(user_id, workspace_id)
        if membership is None:
            return False

        # Don't allow removing the owner (would orphan the workspace)
        owner_id = workspace.get("owner_id")
        if user_id == owner_id:
            raise WorkspaceError("Cannot remove the workspace owner. Transfer ownership first.")

        # Remove the membership
        result = self._storage.delete_record("memberships", membership["id"])

        # Decrement workspace member count
        if result:
            workspace = self._storage.find_workspace_by_id(workspace_id)
            if workspace:
                workspace["member_count"] = max(0, workspace.get("member_count", 0) - 1)
                self._storage.upsert_workspace(workspace)

        _LOGGER.info("Member removed: %s from workspace %s", user_id, workspace_id)

        return result

    def list_members(self, workspace_id: str) -> list[dict[str, Any]]:
        """List all members of a workspace.

        Args:
            workspace_id: The workspace's stable identifier.

        Returns:
            List of membership dictionaries enriched with user info.

        Raises:
            WorkspaceNotFoundError: If the workspace doesn't exist.
        """
        # Verify workspace exists
        workspace = self._storage.find_workspace_by_id(workspace_id)
        if workspace is None:
            raise WorkspaceNotFoundError(f"Workspace not found: {workspace_id}")

        memberships = self._storage.find_memberships_by_workspace(workspace_id)

        # Enrich with user account info
        member_details: list[dict[str, Any]] = []
        for mem in memberships:
            user = self._storage.find_account_by_id(mem.get("user_id", ""))
            member_details.append(
                {
                    "membership": mem,
                    "user_email": user.get("email", "unknown") if user else "unknown",
                    "user_id": mem.get("user_id"),
                    "role": mem.get("role"),
                    "joined_at": mem.get("joined_at"),
                }
            )

        return member_details

    def get_user_role(self, workspace_id: str, user_id: str) -> str | None:
        """Get a user's role in a workspace.

        Args:
            workspace_id: The workspace's stable identifier.
            user_id: The account ID of the user.

        Returns:
            Role string ("admin" or "member"), or None if not a member.
        """
        membership = self._storage.find_membership_by_user_and_workspace(user_id, workspace_id)
        if membership is None:
            return None
        return membership.get("role")

    # ---- Team management (Phase 5) ----

    def create_team(
        self,
        workspace_id: str,
        name: str,
        owner_id: str,
        description: str | None = None,
    ) -> dict[str, Any]:
        """Create a new team within a workspace.

        Phase 5: Team management building on the workspace foundation.

        Args:
            workspace_id: The workspace's stable identifier.
            name: Team display name (unique within the workspace).
            owner_id: Account ID of the team owner.
            description: Optional team description.

        Returns:
            Team dictionary with metadata.

        Raises:
            WorkspaceNotFoundError: If the workspace doesn't exist.
            WorkspaceAlreadyExistsError: If a team with this name already exists.
            ValueError: If the owner is not a member of the workspace.
        """
        # Verify workspace exists
        workspace = self._storage.find_workspace_by_id(workspace_id)
        if workspace is None:
            raise WorkspaceNotFoundError(f"Workspace not found: {workspace_id}")

        # Verify owner is a member of the workspace
        owner_membership = self._storage.find_membership_by_user_and_workspace(
            owner_id, workspace_id
        )
        if owner_membership is None:
            raise ValueError(f"Owner {owner_id} is not a member of workspace {workspace_id}")

        # Check team name uniqueness within workspace
        existing = self._find_team_by_name(workspace_id, name)
        if existing is not None:
            raise WorkspaceAlreadyExistsError(f"Team already exists with name: {name}")

        # Check team limit based on workspace plan
        plan = workspace.get("plan", _FREE_PLAN)
        plan_info = _TEAM_FEATURES.get(plan, _TEAM_FEATURES[_FREE_PLAN])

        # Count existing teams in this workspace
        existing_teams = self._find_all_teams(workspace_id)
        max_teams = cast(int, plan_info.get("max_teams", -1))
        if max_teams > 0 and len(existing_teams) >= max_teams:
            raise ValueError(
                f"Workspace plan '{plan}' allows max {max_teams} teams, "
                f"but {len(existing_teams)} already exist"
            )

        team_id = (
            base64.urlsafe_b64encode(
                hashlib.sha256(
                    f"modelbridge:team:{workspace_id}:{name}:{datetime.now(UTC).isoformat()}".encode()
                ).digest()
            )
            .decode()
            .rstrip("=")
        )

        team_data: dict[str, Any] = {
            "id": team_id,
            "workspace_id": workspace_id,
            "name": name,
            "description": description or "",
            "owner_id": owner_id,
            "member_count": 1,  # Owner is automatically a member
            "created_at": datetime.now(UTC).isoformat(),
        }

        self._storage.upsert_team(team_data)

        # Auto-add owner as admin member
        self.add_team_member(workspace_id, team_id, owner_id, role="admin")

        _LOGGER.info("Team created: %s in workspace %s (owner: %s)", name, workspace_id, owner_id)

        return team_data

    def _find_team_by_name(self, workspace_id: str, name: str) -> dict[str, Any] | None:
        """Find a team by name within a workspace."""
        teams = self.list_teams(workspace_id)
        for team in teams:
            if team.get("name") == name:
                return team
        return None

    def _find_all_teams(self, workspace_id: str) -> list[dict[str, Any]]:
        """Find all teams within a workspace."""
        return self.list_teams(workspace_id)

    def list_teams(self, workspace_id: str) -> list[dict[str, Any]]:
        """List all teams within a workspace.

        Phase 5: List all teams in a workspace.

        Args:
            workspace_id: The workspace's stable identifier.

        Returns:
            List of team dictionaries.
        """
        # Teams are stored in the teams collection, filtered by workspace_id
        all_teams = self._storage.list_teams()
        return [team for team in all_teams if team.get("workspace_id") == workspace_id]

    def add_team_member(
        self,
        workspace_id: str,
        team_id: str,
        user_id: str,
        role: str = "member",
    ) -> dict[str, Any]:
        """Add a member to a team within a workspace.

        Phase 5: Add a member to a team.

        Args:
            workspace_id: The workspace's stable identifier.
            team_id: The team's stable identifier.
            user_id: The account ID of the user to add.
            role: Member role ("owner", "admin", or "member"). Defaults to "member".

        Returns:
            Membership dictionary.

        Raises:
            WorkspaceNotFoundError: If the workspace doesn't exist.
            TeamNotFoundError: If the team doesn't exist.
            MembershipAlreadyExistsError: If the user is already a member.
            ValueError: If the user account doesn't exist.
        """
        # Verify workspace exists
        workspace = self._storage.find_workspace_by_id(workspace_id)
        if workspace is None:
            raise WorkspaceNotFoundError(f"Workspace not found: {workspace_id}")

        # Verify team exists
        team = self._storage.find_team_by_id(team_id)
        if team is None:
            raise TeamNotFoundError(f"Team not found: {team_id}")

        # Verify team belongs to workspace
        if team.get("workspace_id") != workspace_id:
            raise TeamNotFoundError(f"Team {team_id} does not belong to workspace {workspace_id}")

        # Verify user exists
        if self._storage.find_account_by_id(user_id) is None:
            raise ValueError(f"User account not found: {user_id}")

        # Check if user is already a member
        # Note: Teams use a different membership model; check memberships by user and team
        # We'll use the workspace membership check as a proxy, or create team-specific memberships
        # For now, check if user is already added to the team
        team_members = self.list_team_members(team_id)
        if any(m.get("user_id") == user_id for m in team_members):
            raise MembershipAlreadyExistsError(
                f"User {user_id} is already a member of team {team_id}"
            )

        # Determine role based on existing permissions
        # Owner can always add members; admins can add regular members
        role = role  # Use the specified role

        membership_id = (
            base64.urlsafe_b64encode(
                hashlib.sha256(
                    f"team_membership:{team_id}:{user_id}:{datetime.now(UTC).isoformat()}".encode()
                ).digest()
            )
            .decode()
            .rstrip("=")
        )

        membership_data: dict[str, Any] = {
            "id": membership_id,
            "team_id": team_id,
            "user_id": user_id,
            "role": role,
            "joined_at": datetime.now(UTC).isoformat(),
        }

        self._storage.upsert_team_membership(membership_data)

        # Increment team member count
        team = self._storage.find_team_by_id(team_id)
        if team:
            team["member_count"] = team.get("member_count", 0) + 1
            self._storage.upsert_team(team)

        _LOGGER.info(
            "Team member added: %s to team %s (role: %s) in workspace %s",
            user_id,
            team_id,
            role,
            workspace_id,
        )

        return membership_data

    def remove_team_member(self, workspace_id: str, team_id: str, user_id: str) -> bool:
        """Remove a member from a team within a workspace.

        Phase 5: Remove a member from a team.

        Args:
            workspace_id: The workspace's stable identifier.
            team_id: The team's stable identifier.
            user_id: The account ID of the user to remove.

        Returns:
            True if the member was removed, False if not found.

        Raises:
            WorkspaceNotFoundError: If the workspace doesn't exist.
            TeamNotFoundError: If the team doesn't exist.
        """
        # Verify workspace exists
        workspace = self._storage.find_workspace_by_id(workspace_id)
        if workspace is None:
            raise WorkspaceNotFoundError(f"Workspace not found: {workspace_id}")

        # Verify team exists
        team = self._storage.find_team_by_id(team_id)
        if team is None:
            raise TeamNotFoundError(f"Team not found: {team_id}")

        # Verify team belongs to workspace
        if team.get("workspace_id") != workspace_id:
            raise TeamNotFoundError(f"Team {team_id} does not belong to workspace {workspace_id}")

        # Check if the user is the team owner (can't remove owner)
        team_owner_id = team.get("owner_id")
        if user_id == team_owner_id:
            raise WorkspaceError("Cannot remove the team owner. Transfer ownership first.")

        # Remove the membership
        result = self._storage.delete_team_membership(team_id, user_id)

        # Decrement team member count
        if result:
            team = self._storage.find_team_by_id(team_id)
            if team:
                team["member_count"] = max(0, team.get("member_count", 0) - 1)
                self._storage.upsert_team(team)

        _LOGGER.info(
            "Team member removed: %s from team %s in workspace %s", user_id, team_id, workspace_id
        )

        return result

    def list_team_members(self, team_id: str) -> list[dict[str, Any]]:
        """List all members of a team.

        Phase 5: List all members of a team.

        Args:
            team_id: The team's stable identifier.

        Returns:
            List of membership dictionaries enriched with user info.
        """
        # Verify team exists
        team = self._storage.find_team_by_id(team_id)
        if team is None:
            raise TeamNotFoundError(f"Team not found: {team_id}")

        # Get team memberships
        memberships = self._storage.list_team_memberships(team_id)

        # Enrich with user account info
        member_details: list[dict[str, Any]] = []
        for mem in memberships:
            user = self._storage.find_account_by_id(mem.get("user_id", ""))
            member_details.append(
                {
                    "membership": mem,
                    "user_email": user.get("email", "unknown") if user else "unknown",
                    "user_id": mem.get("user_id"),
                    "role": mem.get("role"),
                    "joined_at": mem.get("joined_at"),
                }
            )

        return member_details

    def get_team_member_role(self, workspace_id: str, team_id: str, user_id: str) -> str | None:
        """Get a user's role in a team.

        Phase 5: Get a user's role in a team.

        Args:
            workspace_id: The workspace's stable identifier.
            team_id: The team's stable identifier.
            user_id: The account ID of the user.

        Returns:
            Role string ("owner", "admin", or "member"), or None if not a member.
        """
        # Verify team exists
        team = self._storage.find_team_by_id(team_id)
        if team is None:
            raise TeamNotFoundError(f"Team not found: {team_id}")

        # Verify team belongs to workspace
        if team.get("workspace_id") != workspace_id:
            raise TeamNotFoundError(f"Team {team_id} does not belong to workspace {workspace_id}")

        # Look up the membership
        membership = self._storage.find_membership_by_user_and_workspace(user_id, team_id)
        if membership is not None:
            return membership.get("role")

        # Also check team-specific memberships
        team_membership = self._storage.find_team_membership(team_id, user_id)
        if team_membership is not None:
            return team_membership.get("role")

        return None

    def transfer_team_ownership(
        self, workspace_id: str, team_id: str, new_owner_id: str
    ) -> dict[str, Any]:
        """Transfer team ownership to another user.

        Phase 5: Transfer team ownership.

        Args:
            workspace_id: The workspace's stable identifier.
            team_id: The team's stable identifier.
            new_owner_id: The account ID of the new owner.

        Returns:
            Updated team dictionary.

        Raises:
            WorkspaceNotFoundError: If the workspace doesn't exist.
            TeamNotFoundError: If the team doesn't exist.
            ValueError: If the new owner is not a member of the team.
        """
        # Verify workspace exists
        workspace = self._storage.find_workspace_by_id(workspace_id)
        if workspace is None:
            raise WorkspaceNotFoundError(f"Workspace not found: {workspace_id}")

        # Verify team exists
        team = self._storage.find_team_by_id(team_id)
        if team is None:
            raise TeamNotFoundError(f"Team not found: {team_id}")

        # Verify team belongs to workspace
        if team.get("workspace_id") != workspace_id:
            raise TeamNotFoundError(f"Team {team_id} does not belong to workspace {workspace_id}")

        # Verify new owner is a member of the team
        current_role = self.get_team_member_role(workspace_id, team_id, new_owner_id)
        if current_role is None:
            raise ValueError(f"User {new_owner_id} is not a member of team {team_id}")

        # Transfer ownership
        team["owner_id"] = new_owner_id
        self._storage.upsert_team(team)

        _LOGGER.info(
            "Team ownership transferred: team %s in workspace %s, new owner %s",
            team_id,
            workspace_id,
            new_owner_id,
        )

        return team

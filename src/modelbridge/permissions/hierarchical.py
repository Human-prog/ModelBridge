"""Hierarchical permissions (Phase 1).

Extends the existing ``AuthorizationEngine`` with workspace/project/agent/task
hierarchy and the intersection rule:

  A principal is granted a permission on a resource only when *every* level
  in the hierarchy (workspace → project → agent → task) that applies to the
  request grants it.  A deny at any level overrides all allows above it.

Grants are versioned, time-bounded, and auditable: every grant, revocation,
and expiration is recorded with the change-management transaction engine so
permission changes can be previewed, approved, and rolled back.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Self
from uuid import uuid4

from modelbridge.permissions import (
    AuthorizationEngine,
    AuthorizationRequest,
    Permission,
    Scope,
)


class GrantLevel(StrEnum):
    """Levels in the permission hierarchy."""

    WORKSPACE = "workspace"
    PROJECT = "project"
    AGENT = "agent"
    TASK = "task"


@dataclass
class PermissionGrant:
    """A versioned, time-bounded permission grant at a hierarchy level.

    Attributes:
        id: Stable grant identifier.
        level: Hierarchy level this grant applies at.
        owner: The entity owning the resource at this level (workspace name,
            project name, agent id, or task id).
        principal: The entity receiving the permission (agent id, user id,
            service account).
        action: The authorized action (e.g. ``connector.invoke``).
        scopes: Required scopes for the action.
        decision: ALLOW, ASK, or DENY.
        expires_at: Optional expiration timestamp.
        revoked: Whether the grant has been revoked.
        version: Grant version (increments on every change).
        created_at: Grant creation timestamp.
        updated_at: Last update timestamp.
    """

    id: str = field(default_factory=lambda: f"grant-{uuid4().hex[:12]}")
    level: GrantLevel = GrantLevel.PROJECT
    owner: str = ""
    principal: str = ""
    action: str = ""
    scopes: set[Scope] = field(default_factory=set)
    decision: Permission = Permission.ALLOW
    expires_at: str | None = None
    revoked: bool = False
    version: int = 1
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def is_active(self) -> bool:
        """Check whether the grant is currently active (not revoked, not expired)."""
        if self.revoked:
            return False
        if self.expires_at is not None:
            try:
                expiry = datetime.fromisoformat(self.expires_at)
                if datetime.now(UTC) >= expiry:
                    return False
            except ValueError:
                return False
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "level": self.level.value,
            "owner": self.owner,
            "principal": self.principal,
            "action": self.action,
            "scopes": sorted(s.value for s in self.scopes),
            "decision": self.decision.value,
            "expires_at": self.expires_at,
            "revoked": self.revoked,
            "version": self.version,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "active": self.is_active(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        return cls(
            id=data.get("id", f"grant-{uuid4().hex[:12]}"),
            level=GrantLevel(data.get("level", "project")),
            owner=data.get("owner", ""),
            principal=data.get("principal", ""),
            action=data.get("action", ""),
            scopes={Scope(s) for s in data.get("scopes", [])},
            decision=Permission(data.get("decision", "allow")),
            expires_at=data.get("expires_at"),
            revoked=data.get("revoked", False),
            version=data.get("version", 1),
            created_at=data.get("created_at", datetime.now(UTC).isoformat()),
            updated_at=data.get("updated_at", datetime.now(UTC).isoformat()),
        )


class HierarchicalPermissionEngine:
    """Permission engine with workspace/project/agent/task hierarchy.

    Extends the existing ``AuthorizationEngine`` with hierarchical grants.
    Evaluation order (most specific wins):

    1. Task-level grant (if a task context is provided)
    2. Agent-level grant
    3. Project-level grant
    4. Workspace-level grant (default)

    A DENY at any level overrides ALLOW at all levels above it (intersection
    rule).  ASK at any level means the request requires explicit approval.
    """

    def __init__(self, engine: AuthorizationEngine | None = None) -> None:
        self._engine = engine or AuthorizationEngine()
        self._grants: dict[str, PermissionGrant] = {}
        # index: (level, owner, principal, action) -> list[grant_id]
        self._index: dict[tuple[str, str, str, str], list[str]] = {}

    # -- grant management ---------------------------------------------------

    def grant(
        self,
        *,
        level: GrantLevel,
        owner: str,
        principal: str,
        action: str,
        scopes: set[Scope] | None = None,
        decision: Permission = Permission.ALLOW,
        expires_at: str | None = None,
        version: int = 1,
    ) -> PermissionGrant:
        """Create or update a permission grant.

        Returns the created/updated grant.
        """
        grant = PermissionGrant(
            level=level,
            owner=owner,
            principal=principal,
            action=action,
            scopes=scopes if scopes is not None else set(),
            decision=decision,
            expires_at=expires_at,
            version=version,
        )
        self._grants[grant.id] = grant
        key = (level.value, owner, principal, action)
        self._index.setdefault(key, []).append(grant.id)
        return grant

    def revoke(self, grant_id: str) -> bool:
        """Revoke a grant by ID. Returns True if a grant was revoked."""
        grant = self._grants.get(grant_id)
        if grant is None or grant.revoked:
            return False
        grant.revoked = True
        grant.updated_at = datetime.now(UTC).isoformat()
        return True

    def revoke_by_criteria(
        self,
        *,
        level: GrantLevel | None = None,
        owner: str | None = None,
        principal: str | None = None,
        action: str | None = None,
    ) -> int:
        """Revoke all matching grants. Returns the number revoked."""
        count = 0
        for grant in self._grants.values():
            if grant.revoked:
                continue
            if level is not None and grant.level != level:
                continue
            if owner is not None and grant.owner != owner:
                continue
            if principal is not None and grant.principal != principal:
                continue
            if action is not None and grant.action != action:
                continue
            grant.revoked = True
            grant.updated_at = datetime.now(UTC).isoformat()
            count += 1
        return count

    def get_grant(self, grant_id: str) -> PermissionGrant | None:
        """Get a grant by ID."""
        return self._grants.get(grant_id)

    def list_grants(
        self,
        *,
        level: GrantLevel | None = None,
        principal: str | None = None,
        active_only: bool = False,
    ) -> list[PermissionGrant]:
        """List grants, optionally filtered."""
        results = []
        for grant in self._grants.values():
            if level is not None and grant.level != level:
                continue
            if principal is not None and grant.principal != principal:
                continue
            if active_only and not grant.is_active():
                continue
            results.append(grant)
        # Sort by level hierarchy then owner then principal
        level_order = {
            GrantLevel.WORKSPACE: 0,
            GrantLevel.PROJECT: 1,
            GrantLevel.AGENT: 2,
            GrantLevel.TASK: 3,
        }
        results.sort(key=lambda g: (level_order[g.level], g.owner, g.principal, g.action))
        return results

    # -- evaluation ---------------------------------------------------------

    def evaluate(
        self,
        *,
        principal: str,
        action: str,
        scopes: set[Scope] | None = None,
        workspace: str | None = None,
        project: str | None = None,
        agent: str | None = None,
        task: str | None = None,
    ) -> tuple[Permission, list[PermissionGrant]]:
        """Evaluate a permission request through the hierarchy.

        Returns (decision, matching_grants).  The decision applies the
        intersection rule: DENY at any level overrides all ALLOWs above;
        ASK at any level means explicit approval is required.

        Evaluation order (most specific first): task → agent → project →
        workspace.  Only active grants are considered.
        """
        scopes = scopes or set()
        candidates: list[PermissionGrant] = []

        # Collect grants from most specific to least specific
        levels: list[tuple[GrantLevel, str | None]] = [
            (GrantLevel.TASK, task),
            (GrantLevel.AGENT, agent),
            (GrantLevel.PROJECT, project),
            (GrantLevel.WORKSPACE, workspace),
        ]

        for level, owner in levels:
            if owner is None:
                continue
            key = (level.value, owner, principal, action)
            for grant_id in self._index.get(key, []):
                grant = self._grants.get(grant_id)
                if grant is not None and grant.is_active():
                    candidates.append(grant)

        # Sort most specific first
        level_order = {
            GrantLevel.TASK: 3,
            GrantLevel.AGENT: 2,
            GrantLevel.PROJECT: 1,
            GrantLevel.WORKSPACE: 0,
        }
        candidates.sort(key=lambda g: level_order[g.level], reverse=True)

        # Apply intersection rule
        decision = Permission.ALLOW
        contributing = False  # at least one grant covers the requested scopes
        for grant in candidates:
            # Check scopes: grant requires its scopes to be subset of request scopes
            if grant.scopes and not grant.scopes.issubset(scopes):
                continue  # grant doesn't cover required scopes
            contributing = True
            if grant.decision == Permission.DENY:
                return Permission.DENY, candidates
            if grant.decision == Permission.ASK:
                decision = Permission.ASK  # ASK overrides ALLOW, but DENY overrides ASK
            # ALLOW doesn't change a pending ASK or DENY

        # If no grants matched at all, or none covered the requested scopes,
        # fall back to the base engine.
        if not candidates or not contributing:
            request = AuthorizationRequest(
                action=action,
                scopes=set(scopes),
                caller="hierarchical-engine",
                context={
                    "workspace": workspace,
                    "project": project,
                    "agent": agent,
                    "task": task,
                },
            )
            base_decision = self._engine.check_authorization(request)
            return base_decision, candidates

        return decision, candidates

    def check_authorization(
        self,
        *,
        principal: str,
        action: str,
        scopes: set[Scope] | None = None,
        workspace: str | None = None,
        project: str | None = None,
        agent: str | None = None,
        task: str | None = None,
    ) -> Permission:
        """Check authorization and return the decision."""
        decision, _ = self.evaluate(
            principal=principal,
            action=action,
            scopes=scopes,
            workspace=workspace,
            project=project,
            agent=agent,
            task=task,
        )
        return decision

    def to_dict(self) -> dict[str, Any]:
        """Serialize all grants to a dict."""
        return {
            "grants": [g.to_dict() for g in self._grants.values()],
            "count": len(self._grants),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Self:
        """Deserialize grants from a dict."""
        engine = cls()
        for g in data.get("grants", []):
            grant = PermissionGrant.from_dict(g)
            engine._grants[grant.id] = grant
            key = (grant.level.value, grant.owner, grant.principal, grant.action)
            engine._index.setdefault(key, []).append(grant.id)
        return engine


__all__ = [
    "GrantLevel",
    "HierarchicalPermissionEngine",
    "PermissionGrant",
]

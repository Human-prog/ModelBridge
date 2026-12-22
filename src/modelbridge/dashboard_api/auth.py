"""Authentication and authorization for the versioned dashboard API.

The legacy API keeps its loopback trust model and bearer-token principal.
This module adds the dashboard's role model on top of that principal:

* ``viewer``  - read-only,
* ``member``  - read and create/update workspace resources,
* ``admin``   - member plus deletes, integrations, connections and settings,
* ``owner``   - admin plus member management and permission policies.

Authorization is default-deny.  Loopback requests keep the existing ``local``
principal and resolve to ``owner`` for the default local tenant.  Remote
requests must either have an active tenant membership or be an authenticated
account whose ``business_ids`` include the resolved tenant.  A request that
resolves to no role is refused with ``403`` before any resource is touched.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from modelbridge.auth import Principal
from modelbridge.dashboard_api.errors import Forbidden
from modelbridge.dashboard_api.store import DashboardStore

ROLE_RANK: dict[str, int] = {
    "viewer": 1,
    "member": 2,
    "admin": 3,
    "owner": 4,
}

MEMBERSHIP_COLLECTION = "dashboard_memberships"


@dataclass(frozen=True)
class PrincipalContext:
    """Resolved identity, tenant and role for a single v1 request."""

    principal: Principal
    tenant_id: str
    role: str
    account_id: str | None = None
    email: str | None = None

    @property
    def principal_id(self) -> str:
        """Return the identifier used for ownership and audit records."""

        return self.account_id or self.principal.id

    def has_role(self, required: str) -> bool:
        """Return whether this principal meets ``required``."""

        return ROLE_RANK.get(self.role, 0) >= ROLE_RANK.get(required, 0)

    def require(self, required: str, *, action: str = "") -> None:
        """Raise :class:`Forbidden` when the role is insufficient."""

        if not self.has_role(required):
            detail = f" for {action}" if action else ""
            raise Forbidden(
                f"Role {self.role!r} is not permitted{detail}; requires {required!r}",
                details={"required_role": required, "current_role": self.role},
            )


def _highest_role(roles: list[str]) -> str | None:
    valid = [role for role in roles if role in ROLE_RANK]
    if not valid:
        return None
    return max(valid, key=lambda role: ROLE_RANK[role])


def resolve_principal_context(
    principal: Principal,
    tenant_id: str,
    store: DashboardStore,
    *,
    account: Any | None = None,
) -> PrincipalContext:
    """Resolve the dashboard role for ``principal`` in ``tenant_id``.

    Raises:
        Forbidden: when no membership or account grant exists (default deny).
    """

    account_id = getattr(account, "id", None) if account is not None else None
    email = getattr(account, "email", None) if account is not None else None

    if principal.source == "loopback":
        return PrincipalContext(
            principal=principal,
            tenant_id=tenant_id,
            role="owner",
            account_id=account_id,
            email=email,
        )

    candidates = {principal.id}
    if account_id:
        candidates.add(str(account_id))
    if email:
        candidates.add(str(email))

    memberships = store.list(MEMBERSHIP_COLLECTION, tenant_id)
    roles = [
        str(record.get("role", ""))
        for record in memberships
        if record.get("status", "active") == "active" and record.get("user_id") in candidates
    ]
    role = _highest_role(roles)

    business_ids = getattr(account, "business_ids", None) if account is not None else None
    if role is None and isinstance(business_ids, list) and tenant_id in business_ids:
        # An authenticated account explicitly linked to the tenant is an admin
        # unless a more specific membership says otherwise.
        role = "admin"

    if role is None:
        raise Forbidden(
            "No membership grants access to this tenant",
            details={"tenant_id": tenant_id},
        )

    return PrincipalContext(
        principal=principal,
        tenant_id=tenant_id,
        role=role,
        account_id=account_id,
        email=email,
    )

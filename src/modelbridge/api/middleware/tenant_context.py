"""Tenant context for request-scoped tenant access."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from modelbridge.persistence.tenant import Tenant


class TenantContext:
    """Thread-local tenant context for request-scoped tenant access."""

    _tenant: Tenant | None = None
    _tenant_id: str | None = None

    @classmethod
    def set_tenant(cls, tenant: Tenant) -> None:
        cls._tenant = tenant
        cls._tenant_id = tenant.id

    @classmethod
    def set_tenant_id(cls, tenant_id: str) -> None:
        cls._tenant_id = tenant_id
        cls._tenant = None

    @classmethod
    def clear(cls) -> None:
        cls._tenant = None
        cls._tenant_id = None

    @classmethod
    def get_tenant(cls) -> Tenant | None:
        return cls._tenant

    @classmethod
    def get_tenant_id(cls) -> str | None:
        return cls._tenant_id

    @classmethod
    def require_tenant(cls) -> Tenant:
        if cls._tenant is None:
            raise RuntimeError("No tenant context set")
        return cls._tenant

    @classmethod
    def require_tenant_id(cls) -> str:
        if cls._tenant_id is None:
            raise RuntimeError("No tenant ID in context")
        return cls._tenant_id

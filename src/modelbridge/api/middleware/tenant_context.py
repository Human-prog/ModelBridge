"""Tenant context for request-scoped tenant access."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from modelbridge.persistence.tenant import Tenant


class TenantContext:
    """Thread-local tenant context for request-scoped tenant access.

    Each thread maintains its own tenant context, preventing leakage between
    concurrent requests (e.g. test HTTP server threads and the calling test
    thread).  In production all service calls for a request happen on the same
    server thread that resolved the tenant, so thread-local storage preserves
    the existing request-scoped behaviour while fixing cross-test contamination.
    """

    _local = threading.local()

    @classmethod
    def _get(cls) -> tuple[Tenant | None, str | None]:
        return getattr(cls._local, "context", (None, None))

    @classmethod
    def _set(cls, tenant: Tenant | None, tenant_id: str | None) -> None:
        cls._local.context = (tenant, tenant_id)

    @classmethod
    def set_tenant(cls, tenant: Tenant) -> None:
        cls._set(tenant, tenant.id)

    @classmethod
    def set_tenant_id(cls, tenant_id: str) -> None:
        cls._set(None, tenant_id)

    @classmethod
    def clear(cls) -> None:
        cls._set(None, None)

    @classmethod
    def get_tenant(cls) -> Tenant | None:
        return cls._get()[0]

    @classmethod
    def get_tenant_id(cls) -> str | None:
        return cls._get()[1]

    @classmethod
    def require_tenant(cls) -> Tenant:
        tenant = cls.get_tenant()
        if tenant is None:
            raise RuntimeError("No tenant context set")
        return tenant

    @classmethod
    def require_tenant_id(cls) -> str:
        tenant_id = cls.get_tenant_id()
        if tenant_id is None:
            raise RuntimeError("No tenant ID in context")
        return tenant_id

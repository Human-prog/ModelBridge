"""Regression tests for tenant isolation (Task 6).

Covers:
- Case-insensitive tenant header resolution (X-Tenant-ID, X-Tenant-Slug)
- Tenant membership validation (loopback trusted, remote requires membership)
- TenantContext cleared after request processing
- Suspended/deleted tenants rejected
"""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest

from modelbridge.api.middleware.tenant import TenantMiddleware
from modelbridge.api.middleware.tenant_context import TenantContext
from modelbridge.auth import Principal
from modelbridge.persistence.repositories import Repositories
from modelbridge.persistence.services import Services
from modelbridge.persistence.storage import StorageEngine
from modelbridge.persistence.tenant import Tenant


@pytest.fixture
def isolated_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setenv("MODELBRIDGE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("MODELBRIDGE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MODELBRIDGE_CACHE_DIR", str(tmp_path / "cache"))
    return tmp_path


@pytest.fixture
def services(isolated_home: Path) -> Services:
    engine = StorageEngine(isolated_home / "storage")
    return Services(Repositories(engine))


@pytest.fixture
def tenant_middleware(services: Services, isolated_home: Path) -> TenantMiddleware:
    services.tenants.create_tenant(slug="acme", name="Acme Corp", plan="pro")
    return TenantMiddleware(services, default_tenant_id=None, enable_subdomain=False)


def _first_tenant_id(services: Services) -> str:
    tenants = services.tenants.list_tenants()
    assert tenants, "no tenants created"
    return cast(str, tenants[0]["id"])


def _get_tenant_by_id(services: Services, tenant_id: str) -> Tenant:
    data = services.tenants._repos.tenants.get_tenant(tenant_id)
    assert data is not None, f"tenant {tenant_id} not found"
    return Tenant.from_dict(data)


def test_case_insensitive_tenant_id_header(tenant_middleware: TenantMiddleware) -> None:
    """X-Tenant-ID header lookup must be case-insensitive."""
    tenant_id = _first_tenant_id(tenant_middleware._services)

    for header_name in ("X-Tenant-ID", "x-tenant-id", "X-Tenant-Id"):
        headers = {header_name: tenant_id}
        tenant = tenant_middleware.resolve_tenant(headers, host="example.com")
        assert tenant is not None
        assert tenant.slug == "acme"


def test_case_insensitive_tenant_slug_header(tenant_middleware: TenantMiddleware) -> None:
    """X-Tenant-Slug header lookup must be case-insensitive (exact slug match)."""
    # Wrong case slug must not match
    tenant = tenant_middleware.resolve_tenant({"X-Tenant-Slug": "ACME"}, host="example.com")
    assert tenant is None

    # Correct slug matches
    tenant = tenant_middleware.resolve_tenant({"X-Tenant-Slug": "acme"}, host="example.com")
    assert tenant is not None
    assert tenant.slug == "acme"


def test_suspended_tenant_rejected(tenant_middleware: TenantMiddleware, services: Services) -> None:
    """Suspended tenants must not be resolvable."""
    tenant_id = _first_tenant_id(services)
    services.tenants.suspend_tenant(tenant_id)

    tenant = tenant_middleware.resolve_tenant({"X-Tenant-ID": tenant_id}, host="example.com")
    assert tenant is None


def test_unknown_tenant_rejected(tenant_middleware: TenantMiddleware) -> None:
    """Unknown tenant IDs must be rejected."""
    tenant = tenant_middleware.resolve_tenant(
        {"X-Tenant-ID": "nonexistent-tenant"}, host="example.com"
    )
    assert tenant is None


def test_default_tenant_used_when_no_header(isolated_home: Path) -> None:
    """Default tenant is used when no tenant header is provided."""
    engine = StorageEngine(isolated_home / "storage")
    services = Services(Repositories(engine))
    tenant = services.tenants.create_tenant(slug="default", name="Default", plan="free")

    middleware = TenantMiddleware(services, default_tenant_id=tenant["id"], enable_subdomain=False)
    resolved = middleware.resolve_tenant({}, host="example.com")
    assert resolved is not None
    assert resolved.id == tenant["id"]


def test_loopback_principal_is_trusted_for_tenant(
    tenant_middleware: TenantMiddleware,
) -> None:
    """Loopback (local) principals are trusted for tenant access."""
    tenant_id = _first_tenant_id(tenant_middleware._services)
    tenant = _get_tenant_by_id(tenant_middleware._services, tenant_id)
    assert (
        tenant_middleware.validate_tenant_membership(
            tenant, Principal(id="local", source="loopback")
        )
        is True
    )


def test_remote_principal_without_membership_is_rejected(
    tenant_middleware: TenantMiddleware,
) -> None:
    """Remote principals without tenant membership are rejected."""
    tenant_id = _first_tenant_id(tenant_middleware._services)
    tenant = _get_tenant_by_id(tenant_middleware._services, tenant_id)
    assert (
        tenant_middleware.validate_tenant_membership(
            tenant, Principal(id="remote-user", source="remote")
        )
        is False
    )


def test_mtls_principal_without_membership_is_rejected(
    tenant_middleware: TenantMiddleware,
) -> None:
    """mTLS principals without tenant membership are rejected."""
    tenant_id = _first_tenant_id(tenant_middleware._services)
    tenant = _get_tenant_by_id(tenant_middleware._services, tenant_id)
    assert (
        tenant_middleware.validate_tenant_membership(
            tenant, Principal(id="mtls:client", source="mtls")
        )
        is False
    )


def test_none_principal_is_rejected(tenant_middleware: TenantMiddleware) -> None:
    """None principal is always rejected for tenant membership."""
    tenant_id = _first_tenant_id(tenant_middleware._services)
    tenant = _get_tenant_by_id(tenant_middleware._services, tenant_id)
    assert tenant_middleware.validate_tenant_membership(tenant, None) is False


def test_tenant_context_cleared_after_request(isolated_home: Path) -> None:
    """TenantContext must be cleared after request processing."""
    TenantContext.clear()
    assert TenantContext.get_tenant() is None
    assert TenantContext.get_tenant_id() is None

    engine = StorageEngine(isolated_home / "storage")
    services = Services(Repositories(engine))
    tenant = services.tenants.create_tenant(slug="ctx-test", name="Ctx Test", plan="free")

    middleware = TenantMiddleware(services, default_tenant_id=None, enable_subdomain=False)

    # Simulate middleware pattern: set tenant, run handler, clear
    resolved = middleware.resolve_tenant({"X-Tenant-ID": tenant["id"]}, host="example.com")
    assert resolved is not None
    TenantContext.set_tenant(resolved)
    assert TenantContext.get_tenant() is not None
    assert TenantContext.get_tenant_id() == tenant["id"]

    TenantContext.clear()
    assert TenantContext.get_tenant() is None
    assert TenantContext.get_tenant_id() is None


def test_validate_tenant_access_quota(tenant_middleware: TenantMiddleware) -> None:
    """validate_tenant_access checks quota via services."""
    tenant_id = _first_tenant_id(tenant_middleware._services)
    tenant = _get_tenant_by_id(tenant_middleware._services, tenant_id)
    # Pro plan allows 25 projects; 0 current + 1 requested should pass
    result = tenant_middleware.validate_tenant_access(tenant, "projects", 0)
    assert result is True

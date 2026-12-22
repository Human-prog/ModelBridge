"""Tenant resolution middleware for multi-tenant API requests.

Phase 1: Resolves tenant from request context (header, subdomain, mTLS cert).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from modelbridge.api.middleware.tenant_context import TenantContext
from modelbridge.auth import Principal
from modelbridge.persistence.services import Services
from modelbridge.persistence.tenant import Tenant

logger = logging.getLogger(__name__)

# Header names for tenant identification
TENANT_HEADER = "X-Tenant-ID"
TENANT_SLUG_HEADER = "X-Tenant-Slug"


class TenantMiddleware:
    """Middleware for resolving tenant from incoming requests.

    Resolution order:
    1. mTLS client certificate (future: CN/SAN contains tenant ID)
    2. X-Tenant-ID header (explicit tenant ID)
    3. X-Tenant-Slug header (human-readable slug)
    4. Subdomain from Host header (e.g., tenant.example.com)
    4. Default tenant (for local development)
    """

    def __init__(
        self,
        services: Services,
        default_tenant_id: str | None = None,
        enable_subdomain: bool = False,
    ) -> None:
        self._services = services
        self._default_tenant_id = default_tenant_id
        self._enable_subdomain = enable_subdomain

    @staticmethod
    def _header_value(headers: Any, name: str) -> str | None:
        """Case-insensitive header lookup for dict-like / HTTPMessage inputs."""
        if headers is None:
            return None
        target = name.lower()
        try:
            items = headers.items()
        except AttributeError:
            return None
        for key, value in items:
            if str(key).lower() == target:
                return str(value)
        return None

    def resolve_tenant(
        self,
        headers: dict[str, str],
        host: str | None = None,
        authenticated_account_id: str | None = None,
        require_auth: bool = False,
    ) -> Tenant | None:
        """Resolve tenant from request headers and host."""
        # 1. Explicit tenant ID header
        tenant_id = self._header_value(headers, TENANT_HEADER)
        if tenant_id:
            # Require authentication before accepting explicit tenant header
            if require_auth and not authenticated_account_id:
                logger.warning(
                    "X-Tenant-ID header provided without authenticated account; ignoring header"
                )
            else:
                tenant = self._services.tenants._repos.tenants.get_tenant(tenant_id)
                if tenant and tenant.get("status") == "active":
                    return Tenant.from_dict(tenant)
                return None

        # 2. Explicit tenant slug header
        tenant_slug = self._header_value(headers, TENANT_SLUG_HEADER)
        if tenant_slug:
            # Require authentication before accepting explicit tenant slug header
            if require_auth and not authenticated_account_id:
                logger.warning(
                    "X-Tenant-Slug header provided without authenticated account; ignoring header"
                )
            else:
                tenant = self._services.tenants._repos.tenants.get_tenant_by_slug(tenant_slug)
                if tenant and tenant.get("status") == "active":
                    return Tenant.from_dict(tenant)
                return None

        # 3. Subdomain resolution (if enabled)
        if self._enable_subdomain and host:
            subdomain = self._extract_subdomain(host)
            if subdomain:
                tenant = self._services.tenants._repos.tenants.get_tenant_by_slug(subdomain)
                if tenant and tenant.get("status") == "active":
                    return Tenant.from_dict(tenant)

        # 4. Default tenant (local development)
        if self._default_tenant_id:
            tenant = self._services.tenants._repos.tenants.get_tenant(self._default_tenant_id)
            if tenant and tenant.get("status") == "active":
                return Tenant.from_dict(tenant)

        return None

    def validate_tenant_membership(self, tenant: Tenant, principal: Principal | None) -> bool:
        """Validate that a principal is a member of the given tenant.

        Loopback (local) principals are trusted for local development.
        Remote principals must have an explicit membership in the tenant
        (workspace membership or direct tenant membership).
        """
        if principal is None:
            return False

        # Local development context: loopback principal is fully trusted
        if principal.source == "loopback":
            return True

        # Remote principals: check workspace membership via services
        if principal.source in ("remote", "mtls", "oidc", "webauthn"):
            try:
                membership = self._services.workspaces.get_user_role(tenant.id, principal.id)
                return membership is not None
            except (AttributeError, KeyError, ValueError):
                # Workspace service not available or no membership record
                return False

        return False

    def _extract_subdomain(self, host: str) -> str | None:
        """Extract subdomain from Host header (e.g., 'acme.example.com' -> 'acme')."""
        host = host.lower().strip()
        if host.startswith("localhost") or host.startswith("127.0.0.1") or host.startswith("["):
            return None  # Local dev - no subdomain
        parts = host.split(".")
        if len(parts) >= 3:
            return parts[0]
        return None

    def validate_tenant_access(
        self, tenant: Tenant, required_resource: str, current_count: int
    ) -> bool:
        """Check if tenant has quota for a resource."""
        return self._services.tenants.check_quota(tenant.id, required_resource, current_count)

    def middleware(self, handler: Callable[..., Any]) -> Callable[..., Any]:
        """Decorator to inject tenant context into request handler."""

        def wrapped(self_handler: Any, *args: Any, **kwargs: Any) -> Any:
            # Extract headers from request
            headers = {}
            if hasattr(self_handler, "headers"):
                headers = {k.lower(): v for k, v in self_handler.headers.items()}

            host = headers.get("host")

            # Resolve tenant
            tenant = self.resolve_tenant(headers, host)
            if tenant:
                TenantContext.set_tenant(tenant)
            elif self._default_tenant_id:
                # Set default tenant ID for local dev
                TenantContext.set_tenant_id(self._default_tenant_id)
            else:
                TenantContext.clear()

            try:
                return handler(self_handler, *args, **kwargs)
            finally:
                TenantContext.clear()

        return wrapped


def get_current_tenant() -> Tenant | None:
    """Get the current request's tenant (or None if not set)."""
    return TenantContext.get_tenant()


def get_current_tenant_id() -> str | None:
    """Get the current request's tenant ID (or None if not set)."""
    return TenantContext.get_tenant_id()


def require_tenant() -> Tenant:
    """Require a tenant in context; raise if missing."""
    return TenantContext.require_tenant()


def require_tenant_id() -> str:
    """Require a tenant ID in context; raise if missing."""
    return TenantContext.require_tenant_id()


def enforce_tenant_quota(
    services: Services, resource: str, current_count: int, requested: int = 1
) -> None:
    """Enforce tenant quota for a resource; raise if exceeded."""
    tenant_id = require_tenant_id()
    if not services.tenants.check_quota(tenant_id, resource, current_count, requested):
        quotas = services.tenants.get_quotas(tenant_id)
        limit = getattr(quotas, resource)
        raise ValueError(
            f"Quota exceeded for {resource}: limit={limit}, current={current_count}, requested={requested}"
        )

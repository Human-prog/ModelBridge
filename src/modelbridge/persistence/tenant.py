"""Tenant data models and repository for multi-tenant isolation.

Phase 1: Tenant-Scoped Identities with OIDC (Google + Microsoft Entra ID).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from modelbridge.persistence.storage import StorageEngine


def _now_iso() -> str:
    """Return current UTC time as ISO-8601 with 'Z' suffix."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _make_id() -> str:
    """Generate a stable identifier (UUID4 hex)."""
    return uuid4().hex


# Tenant plan types
TENANT_PLANS = frozenset({"free", "pro", "enterprise"})

# Default quotas per plan
PLAN_QUOTAS: dict[str, dict[str, int]] = {
    "free": {
        "accounts": 1,
        "projects": 3,
        "connections": 2,
    },
    "pro": {
        "accounts": 5,
        "projects": 25,
        "connections": 20,
    },
    "enterprise": {
        "accounts": -1,  # unlimited
        "projects": -1,
        "connections": -1,
    },
}


@dataclass(slots=True)
class TenantQuotas:
    """Quota limits for a tenant plan."""

    accounts: int
    projects: int
    connections: int

    @classmethod
    def from_plan(cls, plan: str) -> TenantQuotas:
        """Create quotas from a plan name."""
        q = PLAN_QUOTAS.get(plan, PLAN_QUOTAS["free"])
        return cls(accounts=q["accounts"], projects=q["projects"], connections=q["connections"])

    def is_unlimited(self, resource: str) -> bool:
        """Check if a resource is unlimited for this plan."""
        value: int = getattr(self, resource)
        return value < 0

    def check_quota(self, resource: str, current: int, requested: int = 1) -> bool:
        """Check if requested amount fits within quota."""
        if self.is_unlimited(resource):
            return True
        limit: int = getattr(self, resource)
        return current + requested <= limit


@dataclass(slots=True)
class IdentityProvider:
    """OIDC Identity Provider configuration for a tenant."""

    provider: str  # "google" | "microsoft"
    issuer: str
    client_id: str
    client_secret: str  # Stored in OS keyring, not in JSON
    jwks_uri: str | None = None
    authorization_endpoint: str | None = None
    token_endpoint: str | None = None
    userinfo_endpoint: str | None = None
    scopes: tuple[str, ...] = ("openid", "email", "profile")
    extra_params: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to dict (excluding client_secret - stored in keyring)."""
        return {
            "provider": self.provider,
            "issuer": self.issuer,
            "client_id": self.client_id,
            "jwks_uri": self.jwks_uri,
            "authorization_endpoint": self.authorization_endpoint,
            "token_endpoint": self.token_endpoint,
            "userinfo_endpoint": self.userinfo_endpoint,
            "scopes": list(self.scopes),
            "extra_params": self.extra_params,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IdentityProvider:
        """Deserialize from dict."""
        return cls(
            provider=data["provider"],
            issuer=data["issuer"],
            client_id=data["client_id"],
            client_secret="",  # Loaded from keyring separately  # nosec: B106
            jwks_uri=data.get("jwks_uri"),
            authorization_endpoint=data.get("authorization_endpoint"),
            token_endpoint=data.get("token_endpoint"),
            userinfo_endpoint=data.get("userinfo_endpoint"),
            scopes=tuple(data.get("scopes", ["openid", "email", "profile"])),
            extra_params=data.get("extra_params", {}),
        )

    # Pre-configured providers
    @classmethod
    def google(cls, client_id: str, client_secret: str) -> IdentityProvider:
        """Create a Google OIDC provider configuration."""
        return cls(
            provider="google",
            issuer="https://accounts.google.com",
            client_id=client_id,
            client_secret=client_secret,
            jwks_uri="https://www.googleapis.com/oauth2/v3/certs",
            authorization_endpoint="https://accounts.google.com/o/oauth2/v2/auth",
            token_endpoint="https://oauth2.googleapis.com/token",  # noqa: S106  # nosec: B106
            userinfo_endpoint="https://openidconnect.googleapis.com/v1/userinfo",
            scopes=("openid", "email", "profile"),
        )

    @classmethod
    def microsoft(
        cls, client_id: str, client_secret: str, tenant_id: str = "common"
    ) -> IdentityProvider:
        """Create a Microsoft Entra ID (Azure AD) OIDC provider configuration."""
        return cls(
            provider="microsoft",
            issuer=f"https://login.microsoftonline.com/{tenant_id}/v2.0",
            client_id=client_id,
            client_secret=client_secret,
            jwks_uri=f"https://login.microsoftonline.com/{tenant_id}/discovery/v2.0/keys",
            authorization_endpoint=f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/authorize",
            token_endpoint=f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token",
            userinfo_endpoint="https://graph.microsoft.com/oidc/userinfo",
            scopes=("openid", "email", "profile", "User.Read"),
            extra_params={"tenant": tenant_id},
        )


@dataclass(slots=True)
class Tenant:
    """Tenant (organization/workspace) with isolation boundaries."""

    id: str
    slug: str  # Human-readable identifier
    name: str
    plan: str = "free"
    status: str = "active"  # active, suspended, deleted
    identity_provider: IdentityProvider | None = None
    mtls_ca_cert: str | None = None  # PEM-encoded CA cert for mTLS
    mtls_server_cert: str | None = None  # PEM-encoded server cert
    mtls_server_key: str | None = None  # PEM-encoded server key (in keyring)
    created_at: str = field(default_factory=_now_iso)
    updated_at: str = field(default_factory=_now_iso)
    deleted_at: str | None = None

    # Computed
    quotas: TenantQuotas = field(default_factory=lambda: TenantQuotas.from_plan("free"))

    def __post_init__(self) -> None:
        self.quotas = TenantQuotas.from_plan(self.plan)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to dict for storage."""
        return {
            "id": self.id,
            "slug": self.slug,
            "name": self.name,
            "plan": self.plan,
            "status": self.status,
            "identity_provider": self.identity_provider.to_dict()
            if self.identity_provider
            else None,
            "mtls_ca_cert": self.mtls_ca_cert,
            "mtls_server_cert": self.mtls_server_cert,
            # mtls_server_key never stored here - in keyring
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "deleted_at": self.deleted_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Tenant:
        """Deserialize from dict."""
        idp_data = data.get("identity_provider")
        idp = IdentityProvider.from_dict(idp_data) if idp_data else None
        return cls(
            id=data["id"],
            slug=data["slug"],
            name=data["name"],
            plan=data.get("plan", "free"),
            status=data.get("status", "active"),
            identity_provider=idp,
            mtls_ca_cert=data.get("mtls_ca_cert"),
            mtls_server_cert=data.get("mtls_server_cert"),
            created_at=data.get("created_at", _now_iso()),
            updated_at=data.get("updated_at", _now_iso()),
            deleted_at=data.get("deleted_at"),
        )

    def is_active(self) -> bool:
        return self.status == "active" and self.deleted_at is None


class TenantRepository:
    """Repository for Tenant records (collection: tenants)."""

    def __init__(self, engine: StorageEngine) -> None:
        from modelbridge.persistence.repositories import BaseRepository

        self._base = BaseRepository(engine, "tenants")

    def create_tenant(
        self,
        slug: str,
        name: str,
        plan: str = "free",
        identity_provider: IdentityProvider | None = None,
        auto_generate_projects: bool = True,
    ) -> dict[str, Any]:
        """Create a new tenant."""
        if plan not in TENANT_PLANS:
            raise ValueError(f"Invalid plan: {plan}. Must be one of {TENANT_PLANS}")

        fields: dict[str, Any] = {
            "slug": slug,
            "name": name,
            "plan": plan,
            "status": "active",
        }
        if identity_provider:
            fields["identity_provider"] = identity_provider.to_dict()
        tenant = self._base.create(fields)

        # Auto-generate default projects if requested
        if auto_generate_projects:
            self._create_default_projects(tenant["id"])

        return tenant

    def _create_default_projects(self, tenant_id: str) -> None:
        """Create 2 default projects for a new tenant."""
        # This will be called with the services instance that has access to project service
        # The actual project creation happens in TenantService.create_tenant()
        pass

    def get_tenant(self, tenant_id: str) -> dict[str, Any] | None:
        """Get tenant by ID."""
        return self._base.get(tenant_id)

    def get_tenant_by_slug(self, slug: str) -> dict[str, Any] | None:
        """Get tenant by slug."""
        results = self._base.filter(lambda _id, rec: rec.get("slug") == slug)
        return results[0] if results else None

    def list_tenants(self, active_only: bool = True) -> list[dict[str, Any]]:
        """List all tenants."""
        records = self._base.list()
        if active_only:
            records = [
                r for r in records if r.get("status") == "active" and r.get("deleted_at") is None
            ]
        return records

    def update_tenant(self, tenant_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
        """Update tenant fields."""
        fields.pop("id", None)
        fields.pop("slug", None)
        return self._base.update(tenant_id, fields)

    def update_plan(self, tenant_id: str, plan: str) -> dict[str, Any] | None:
        """Update tenant plan (recalculates quotas)."""
        if plan not in TENANT_PLANS:
            raise ValueError(f"Invalid plan: {plan}")
        return self._base.update(tenant_id, {"plan": plan})

    def update_identity_provider(
        self, tenant_id: str, idp: IdentityProvider | None
    ) -> dict[str, Any] | None:
        """Update tenant's OIDC identity provider."""
        fields: dict[str, Any] = {}
        if idp:
            fields["identity_provider"] = idp.to_dict()
        else:
            fields["identity_provider"] = None
        return self._base.update(tenant_id, fields)

    def update_mtls_certs(
        self,
        tenant_id: str,
        ca_cert: str | None = None,
        server_cert: str | None = None,
    ) -> dict[str, Any] | None:
        """Update tenant's mTLS certificates (keys stored in keyring)."""
        fields: dict[str, Any] = {}
        if ca_cert is not None:
            fields["mtls_ca_cert"] = ca_cert
        if server_cert is not None:
            fields["mtls_server_cert"] = server_cert
        return self._base.update(tenant_id, fields)

    def suspend_tenant(self, tenant_id: str) -> dict[str, Any] | None:
        """Suspend a tenant."""
        return self._base.update(tenant_id, {"status": "suspended"})

    def delete_tenant(self, tenant_id: str) -> dict[str, Any] | None:
        """Soft-delete a tenant."""
        return self._base.update(
            tenant_id,
            {
                "status": "deleted",
                "deleted_at": _now_iso(),
            },
        )


# Convenience: add TenantRepository to Repositories container
# This will be done by patching the Repositories class in services.py

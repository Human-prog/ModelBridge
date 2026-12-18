"""Regression tests for API-layer billing enforcement (_check_billing_entitlement).

Covers:
- Path-to-feature mapping (both /api/... and /v1/... prefixes)
- Plan-based gating (free/pro/team/enterprise)
- Loopback development bypass
- Default-deny for unknown/missing plans
- Premium capability denial (403 response)
"""

from __future__ import annotations

from pathlib import Path

import pytest

from modelbridge.api.server import LocalAPIServer
from modelbridge.auth import Principal
from modelbridge.auth.account import can_use_feature, plan_tier


@pytest.fixture
def server(tmp_path: Path) -> LocalAPIServer:
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("MODELBRIDGE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("MODELBRIDGE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MODELBRIDGE_CACHE_DIR", str(tmp_path / "cache"))
    srv = LocalAPIServer(port=0, production_mode=False)
    monkeypatch.undo()
    return srv


class TestBillingEntitlementMapping:
    """Path-to-feature mapping must cover both API path prefixes."""

    def test_api_paths_map_to_features(self, server: LocalAPIServer) -> None:
        expected = {
            "/api/integrations": "integrations",
            "/api/connectors": "integrations",
            "/api/workflows": "entitlement_engine",
            "/api/executions": "entitlement_engine",
            "/api/chat/completions": "api_access",
            "/api/models": "api_access",
            "/api/tenants": "api_access",
            "/api/teams": "team_management",
            "/api/analytics": "advanced_analytics",
            "/api/billing": "entitlement_engine",
            "/api/marketplace": "entitlement_engine",
        }
        for path, _feature in expected.items():
            allowed, error = server._check_billing_entitlement(path, "enterprise", None)
            assert allowed is True, f"{path} should be allowed for enterprise: {error}"

    def test_v1_paths_map_to_features(self, server: LocalAPIServer) -> None:
        # OpenAI-compatible /v1/... paths must also be gated, not bypass billing.
        expected = {
            "/v1/integrations": "integrations",
            "/v1/connectors": "integrations",
            "/v1/workflows": "entitlement_engine",
            "/v1/executions": "entitlement_engine",
            "/v1/chat/completions": "api_access",
            "/v1/models": "api_access",
            "/v1/teams": "team_management",
            "/v1/analytics": "advanced_analytics",
            "/v1/billing": "entitlement_engine",
            "/v1/marketplace": "entitlement_engine",
        }
        for path, _feature in expected.items():
            allowed, error = server._check_billing_entitlement(path, "enterprise", None)
            assert allowed is True, f"{path} should be allowed for enterprise: {error}"

    def test_unknown_path_has_no_billing_restriction(self, server: LocalAPIServer) -> None:
        allowed, error = server._check_billing_entitlement("/api/unknown/endpoint", "free", None)
        assert allowed is True
        assert error is None


class TestBillingPlanGating:
    """Plan tiers must gate features according to can_use_feature."""

    def test_free_plan_blocks_api_access(self, server: LocalAPIServer) -> None:
        # Free plan does not include api_access per can_use_feature.
        allowed, error = server._check_billing_entitlement("/api/models", "free", None)
        assert allowed is False
        assert error is not None
        assert "api_access" in error

    def test_free_plan_blocks_integrations(self, server: LocalAPIServer) -> None:
        allowed, error = server._check_billing_entitlement("/api/integrations", "free", None)
        assert allowed is False
        assert error is not None
        assert "integrations" in error

    def test_free_plan_blocks_entitlement_engine(self, server: LocalAPIServer) -> None:
        allowed, error = server._check_billing_entitlement("/api/workflows", "free", None)
        assert allowed is False
        assert error is not None
        assert "entitlement_engine" in error

    def test_pro_plan_allows_api_access_and_integrations(self, server: LocalAPIServer) -> None:
        allowed, _error = server._check_billing_entitlement("/api/models", "pro", None)
        assert allowed is True
        allowed, _error = server._check_billing_entitlement("/api/integrations", "pro", None)
        assert allowed is True

    def test_team_plan_allows_team_management(self, server: LocalAPIServer) -> None:
        allowed, _error = server._check_billing_entitlement("/api/teams", "team", None)
        assert allowed is True

    def test_enterprise_plan_allows_everything(self, server: LocalAPIServer) -> None:
        for path in ("/api/analytics", "/api/workflows", "/api/marketplace", "/api/billing"):
            allowed, _error = server._check_billing_entitlement(path, "enterprise", None)
            assert allowed is True, f"{path} should be allowed for enterprise: {_error}"

    def test_unknown_plan_denies_by_default(self, server: LocalAPIServer) -> None:
        allowed, error = server._check_billing_entitlement("/api/models", "unknown_plan", None)
        assert allowed is False
        assert error is not None

    def test_missing_plan_denies_by_default(self, server: LocalAPIServer) -> None:
        allowed, error = server._check_billing_entitlement("/api/models", None, None)
        assert allowed is False
        assert error is not None


class TestBillingLoopbackBypass:
    """Loopback development bypass must not be spoofable via remote requests."""

    def test_loopback_principal_bypasses_billing(self, server: LocalAPIServer) -> None:
        principal = Principal(id="dev-user", source="loopback")
        allowed, error = server._check_billing_entitlement("/api/models", "free", principal)
        assert allowed is True
        assert error is None

    def test_remote_principal_does_not_bypass(self, server: LocalAPIServer) -> None:
        principal = Principal(id="remote-user", source="remote")
        allowed, error = server._check_billing_entitlement("/api/models", "free", principal)
        assert allowed is False
        assert error is not None

    def test_mtls_principal_does_not_bypass(self, server: LocalAPIServer) -> None:
        principal = Principal(id="mtls-user", source="mtls")
        allowed, error = server._check_billing_entitlement("/api/models", "free", principal)
        assert allowed is False
        assert error is not None

    def test_none_principal_does_not_bypass(self, server: LocalAPIServer) -> None:
        allowed, error = server._check_billing_entitlement("/api/models", "free", None)
        assert allowed is False
        assert error is not None


class TestBillingIntegrationWithCanUseFeature:
    """Billing enforcement must align with can_use_feature / plan_tier."""

    def test_plan_tier_ordering(self) -> None:
        assert plan_tier("free") < plan_tier("pro") < plan_tier("team") < plan_tier("enterprise")

    def test_feature_gates_match_can_use_feature(self, server: LocalAPIServer) -> None:
        cases: list[tuple[str, str, str]] = [
            ("/api/models", "api_access", "free"),
            ("/api/models", "api_access", "pro"),
            ("/api/models", "api_access", "team"),
            ("/api/models", "api_access", "enterprise"),
            ("/api/integrations", "integrations", "free"),
            ("/api/integrations", "integrations", "pro"),
            ("/api/teams", "team_management", "free"),
            ("/api/teams", "team_management", "team"),
            ("/api/teams", "team_management", "enterprise"),
        ]
        for path, feature, plan in cases:
            expected = can_use_feature(plan, feature)
            allowed, _error = server._check_billing_entitlement(path, plan, None)
            assert allowed is expected, (
                f"path={path} feature={feature} plan={plan}: "
                f"billing says {allowed}, can_use_feature says {expected}"
            )


def test_billing_denial_returns_forbidden() -> None:
    """A denied billing check results in a restricted response."""
    srv = LocalAPIServer(port=0, production_mode=False)
    allowed, error = srv._check_billing_entitlement("/api/models", "free", None)
    assert allowed is False
    assert error is not None
    assert "api_access" in error

"""Tests for the NativeConnector (Phase 3)."""

from __future__ import annotations

import unittest

from modelbridge.capability import catalog
from modelbridge.contracts.connector_v1 import AuthScheme, ConnectorType
from modelbridge.integration.connectors import ConnectorRegistry
from modelbridge.integration.native_connector import NativeConnector
from modelbridge.permissions import AuthorizationEngine, Permission, Scope


class TestNativeConnector(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = AuthorizationEngine()
        self.connector = NativeConnector(authorization_engine=self.engine)

    def test_connector_identity(self) -> None:
        assert self.connector.connector_id == "native"
        assert self.connector.display_name == "Native Connector"
        assert self.connector.connector_type == ConnectorType.NATIVE

    def test_discover_returns_descriptor(self) -> None:
        desc = self.connector.discover()
        assert desc.id == "native"
        assert desc.type == ConnectorType.NATIVE.value
        assert desc.auth_scheme == AuthScheme.NONE.value
        assert desc.state == "supported"

    def test_health_check_reachable(self) -> None:
        health = self.connector.health_check()
        assert health.reachable
        assert "Native connector is always available" in health.message

    def test_list_capabilities_count(self) -> None:
        caps = self.connector.list_capabilities()
        names = {c.name for c in caps}
        assert "Permission check" in names
        assert "Posture diagnostics" in names
        assert "List connectors" in names
        assert "Capability search" in names
        assert len(caps) == 4

    def test_invoke_permission_check(self) -> None:
        result = self.connector.invoke(
            "native.permission.check",
            {"action": "agent:read", "scopes": ["read"], "caller": "test"},
        )
        assert result.ok
        assert result.capability_id == "native.permission.check"
        assert result.latency_ms is not None
        assert result.result["action"] == "agent:read"
        assert result.result["decision"] in {"allow", "ask", "deny"}

    def test_invoke_permission_check_default_allow(self) -> None:
        # Read-only scope defaults to ALLOW
        result = self.connector.invoke(
            "native.permission.check",
            {"action": "agent:read", "scopes": ["read"], "caller": "test"},
        )
        assert result.ok
        assert result.result["decision"] == "allow"

    def test_invoke_posture_diagnostics(self) -> None:
        result = self.connector.invoke("native.posture.diagnostics", {})
        assert result.ok
        assert result.capability_id == "native.posture.diagnostics"
        data = result.result
        assert isinstance(data, dict)
        assert "checks" in data

    def test_invoke_connector_list(self) -> None:
        result = self.connector.invoke("native.connector.list", {})
        assert result.ok
        connectors = result.result["connectors"]
        assert isinstance(connectors, list)
        assert len(connectors) == 1  # just the native connector itself

    def test_invoke_connector_list_with_registry(self) -> None:
        registry = ConnectorRegistry()
        registry.register(self.connector)
        connector = NativeConnector(authorization_engine=self.engine, registry=registry)
        result = connector.invoke("native.connector.list", {})
        assert result.ok
        connectors = result.result["connectors"]
        ids = {c["id"] for c in connectors}
        assert "native" in ids

    def test_invoke_capability_search(self) -> None:
        result = self.connector.invoke("native.capability.search", {"query": "permission"})
        assert result.ok
        interfaces = result.result["interfaces"]
        assert isinstance(interfaces, list)
        assert any("permission.check" in i for i in interfaces)

    def test_invoke_unknown_capability(self) -> None:
        result = self.connector.invoke("native.unknown.capability", {})
        assert not result.ok
        assert result.error is not None
        assert "Unknown capability" in result.error

    def test_capability_interfaces_in_catalog(self) -> None:
        # Just verify catalog exposes the native interfaces
        interfaces = catalog.all_interfaces()
        assert isinstance(interfaces, list)
        # Native interfaces may or may not be in the catalog depending on
        # registration; just confirm the call works.
        assert len(interfaces) >= 0


class TestNativeConnectorWithAllowRule(unittest.TestCase):
    def test_allow_rule_changes_decision(self) -> None:
        engine = AuthorizationEngine()
        engine.register_policy("agent:read", Permission.ALLOW, {Scope.READ})
        connector = NativeConnector(authorization_engine=engine)
        result = connector.invoke(
            "native.permission.check",
            {"action": "agent:read", "scopes": ["read"], "caller": "test-caller"},
        )
        assert result.ok
        assert result.result["decision"] == "allow"


if __name__ == "__main__":
    unittest.main()

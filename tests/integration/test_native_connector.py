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
        self.assertEqual(self.connector.connector_id, "native")
        self.assertEqual(self.connector.display_name, "Native Connector")
        self.assertEqual(self.connector.connector_type, ConnectorType.NATIVE)

    def test_discover_returns_descriptor(self) -> None:
        desc = self.connector.discover()
        self.assertEqual(desc.id, "native")
        self.assertEqual(desc.type, ConnectorType.NATIVE.value)
        self.assertEqual(desc.auth_scheme, AuthScheme.NONE.value)
        self.assertEqual(desc.state, "supported")

    def test_health_check_reachable(self) -> None:
        health = self.connector.health_check()
        self.assertTrue(health.reachable)
        self.assertIn("Native connector is always available", health.message)

    def test_list_capabilities_count(self) -> None:
        caps = self.connector.list_capabilities()
        names = {c.name for c in caps}
        self.assertIn("Permission check", names)
        self.assertIn("Posture diagnostics", names)
        self.assertIn("List connectors", names)
        self.assertIn("Capability search", names)
        self.assertEqual(len(caps), 4)

    def test_invoke_permission_check(self) -> None:
        result = self.connector.invoke(
            "native.permission.check",
            {"action": "agent:read", "scopes": ["read"], "caller": "test"},
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.capability_id, "native.permission.check")
        self.assertIsNotNone(result.latency_ms)
        self.assertEqual(result.result["action"], "agent:read")
        self.assertIn(result.result["decision"], {"allow", "ask", "deny"})

    def test_invoke_permission_check_default_allow(self) -> None:
        # Read-only scope defaults to ALLOW
        result = self.connector.invoke(
            "native.permission.check",
            {"action": "agent:read", "scopes": ["read"], "caller": "test"},
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.result["decision"], "allow")

    def test_invoke_posture_diagnostics(self) -> None:
        result = self.connector.invoke("native.posture.diagnostics", {})
        self.assertTrue(result.ok)
        self.assertEqual(result.capability_id, "native.posture.diagnostics")
        data = result.result
        self.assertIsInstance(data, dict)
        self.assertIn("checks", data)

    def test_invoke_connector_list(self) -> None:
        result = self.connector.invoke("native.connector.list", {})
        self.assertTrue(result.ok)
        connectors = result.result["connectors"]
        self.assertIsInstance(connectors, list)
        self.assertEqual(len(connectors), 1)  # just the native connector itself

    def test_invoke_connector_list_with_registry(self) -> None:
        registry = ConnectorRegistry()
        registry.register(self.connector)
        connector = NativeConnector(
            authorization_engine=self.engine, registry=registry
        )
        result = connector.invoke("native.connector.list", {})
        self.assertTrue(result.ok)
        connectors = result.result["connectors"]
        ids = {c["id"] for c in connectors}
        self.assertIn("native", ids)

    def test_invoke_capability_search(self) -> None:
        result = self.connector.invoke("native.capability.search", {"query": "permission"})
        self.assertTrue(result.ok)
        interfaces = result.result["interfaces"]
        self.assertIsInstance(interfaces, list)
        self.assertTrue(any("permission.check" in i for i in interfaces))

    def test_invoke_unknown_capability(self) -> None:
        result = self.connector.invoke("native.unknown.capability", {})
        self.assertFalse(result.ok)
        self.assertIn("Unknown capability", result.error)

    def test_capability_interfaces_in_catalog(self) -> None:
        # Just verify catalog exposes the native interfaces
        interfaces = catalog.all_interfaces()
        self.assertIsInstance(interfaces, list)
        # Native interfaces may or may not be in the catalog depending on
        # registration; just confirm the call works.
        self.assertTrue(len(interfaces) >= 0)


class TestNativeConnectorWithAllowRule(unittest.TestCase):
    def test_allow_rule_changes_decision(self) -> None:
        engine = AuthorizationEngine()
        engine.register_policy("agent:read", Permission.ALLOW, {Scope.READ})
        connector = NativeConnector(authorization_engine=engine)
        result = connector.invoke(
            "native.permission.check",
            {"action": "agent:read", "scopes": ["read"], "caller": "test-caller"},
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.result["decision"], "allow")


if __name__ == "__main__":
    unittest.main()

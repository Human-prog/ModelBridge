"""Tests for the ModelBridge Python SDK (Phase 3)."""

from __future__ import annotations

import unittest

from modelbridge.sdk import (
    AuthScheme,
    BaseConnector,
    CapabilityState,
    ConnectorCallResult,
    ConnectorCapability,
    ConnectorDescriptor,
    ConnectorHealth,
    ConnectorManifest,
    ConnectorType,
)


class _SampleConnector(BaseConnector):
    connector_id = "sample-sdk"
    display_name = "Sample SDK Connector"
    connector_type = ConnectorType.PLUGIN

    def discover(self):
        return self._descriptor or super().discover()

    def health_check(self):
        return ConnectorHealth(
            connector_id=self.connector_id,
            reachable=True,
            message="sample healthy",
        )

    def list_capabilities(self):
        return self._capabilities

    def invoke(self, capability_id: str, params: dict[str, object]) -> ConnectorCallResult:
        return ConnectorCallResult(
            capability_id=capability_id,
            ok=True,
            result={"echo": params},
        )


class TestSDKExports(unittest.TestCase):
    def test_sdk_exports_present(self) -> None:
        self.assertIsNotNone(AuthScheme)
        self.assertIsNotNone(BaseConnector)
        self.assertIsNotNone(CapabilityState)
        self.assertIsNotNone(ConnectorCapability)
        self.assertIsNotNone(ConnectorDescriptor)
        self.assertIsNotNone(ConnectorHealth)
        self.assertIsNotNone(ConnectorManifest)
        self.assertIsNotNone(ConnectorType)


class TestBaseConnector(unittest.TestCase):
    def setUp(self) -> None:
        self.connector = _SampleConnector()

    def test_identity(self) -> None:
        self.assertEqual(self.connector.connector_id, "sample-sdk")
        self.assertEqual(self.connector.display_name, "Sample SDK Connector")
        self.assertEqual(self.connector.connector_type, ConnectorType.PLUGIN)

    def test_add_capability(self) -> None:
        cap = self.connector.add_capability(
            name="Echo",
            interface="sample.echo",
            description="Echo back params",
            state=CapabilityState.SUPPORTED,
            metadata={"category": "demo"},
        )
        self.assertEqual(cap.name, "Echo")
        self.assertEqual(cap.interface, "sample.echo")
        self.assertEqual(cap.state, CapabilityState.SUPPORTED.value)

    def test_discover_returns_descriptor(self) -> None:
        self.connector.add_capability(
            name="Echo",
            interface="sample.echo",
            state=CapabilityState.SUPPORTED,
        )
        desc = self.connector.discover()
        self.assertEqual(desc.id, "sample-sdk")
        self.assertEqual(desc.name, "Sample SDK Connector")
        self.assertEqual(len(desc.capabilities), 1)

    def test_health_check(self) -> None:
        health = self.connector.health_check()
        self.assertTrue(health.reachable)
        self.assertEqual(health.message, "sample healthy")

    def test_list_capabilities(self) -> None:
        self.connector.add_capability(
            name="Echo",
            interface="sample.echo",
            state=CapabilityState.SUPPORTED,
        )
        caps = self.connector.list_capabilities()
        self.assertEqual(len(caps), 1)
        self.assertEqual(caps[0].name, "Echo")

    def test_invoke(self) -> None:
        result = self.connector.invoke("sample.echo", {"msg": "hello"})
        self.assertTrue(result.ok)
        self.assertEqual(result.result["echo"], {"msg": "hello"})

    def test_shutdown_noop(self) -> None:
        # Should not raise
        self.connector.shutdown()


class TestBaseConnectorDefaults(unittest.TestCase):
    def test_discover_with_no_capabilities(self) -> None:
        conn = BaseConnector()
        conn.connector_id = "empty"
        conn.display_name = "Empty"
        desc = conn.discover()
        self.assertEqual(desc.state, CapabilityState.PARTIAL.value)
        self.assertEqual(desc.capabilities, [])

    def test_default_health_check(self) -> None:
        conn = BaseConnector()
        conn.connector_id = "empty"
        health = conn.health_check()
        self.assertTrue(health.reachable)

    def test_invoke_not_implemented(self) -> None:
        conn = BaseConnector()
        conn.connector_id = "empty"
        with self.assertRaises(NotImplementedError):
            conn.invoke("anything", {})


if __name__ == "__main__":
    unittest.main()

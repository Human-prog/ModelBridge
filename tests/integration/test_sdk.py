"""Tests for the ModelBridge Python SDK (Phase 3)."""

from __future__ import annotations

import unittest

import pytest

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

    def discover(self) -> ConnectorDescriptor:
        return self._descriptor or super().discover()

    def health_check(self) -> ConnectorHealth:
        return ConnectorHealth(
            connector_id=self.connector_id,
            reachable=True,
            message="sample healthy",
        )

    def list_capabilities(self) -> list[ConnectorCapability]:
        return self._capabilities

    def invoke(self, capability_id: str, params: dict[str, object]) -> ConnectorCallResult:
        return ConnectorCallResult(
            capability_id=capability_id,
            ok=True,
            result={"echo": params},
        )


class TestSDKExports(unittest.TestCase):
    def test_sdk_exports_present(self) -> None:
        assert AuthScheme is not None
        assert BaseConnector is not None
        assert CapabilityState is not None
        assert ConnectorCapability is not None
        assert ConnectorDescriptor is not None
        assert ConnectorHealth is not None
        assert ConnectorManifest is not None
        assert ConnectorType is not None


class TestBaseConnector(unittest.TestCase):
    def setUp(self) -> None:
        self.connector = _SampleConnector()

    def test_identity(self) -> None:
        assert self.connector.connector_id == "sample-sdk"
        assert self.connector.display_name == "Sample SDK Connector"
        assert self.connector.connector_type == ConnectorType.PLUGIN

    def test_add_capability(self) -> None:
        cap = self.connector.add_capability(
            name="Echo",
            interface="sample.echo",
            description="Echo back params",
            state=CapabilityState.SUPPORTED,
            metadata={"category": "demo"},
        )
        assert cap.name == "Echo"
        assert cap.interface == "sample.echo"
        assert cap.state == CapabilityState.SUPPORTED.value

    def test_discover_returns_descriptor(self) -> None:
        self.connector.add_capability(
            name="Echo",
            interface="sample.echo",
            state=CapabilityState.SUPPORTED,
        )
        desc = self.connector.discover()
        assert desc.id == "sample-sdk"
        assert desc.name == "Sample SDK Connector"
        assert len(desc.capabilities) == 1

    def test_health_check(self) -> None:
        health = self.connector.health_check()
        assert health.reachable
        assert health.message == "sample healthy"

    def test_list_capabilities(self) -> None:
        self.connector.add_capability(
            name="Echo",
            interface="sample.echo",
            state=CapabilityState.SUPPORTED,
        )
        caps = self.connector.list_capabilities()
        assert len(caps) == 1
        assert caps[0].name == "Echo"

    def test_invoke(self) -> None:
        result = self.connector.invoke("sample.echo", {"msg": "hello"})
        assert result.ok
        assert result.result["echo"] == {"msg": "hello"}

    def test_shutdown_noop(self) -> None:
        # Should not raise
        self.connector.shutdown()


class TestBaseConnectorDefaults(unittest.TestCase):
    def test_discover_with_no_capabilities(self) -> None:
        conn = BaseConnector()
        conn.connector_id = "empty"
        conn.display_name = "Empty"
        desc = conn.discover()
        assert desc.state == CapabilityState.PARTIAL.value
        assert desc.capabilities == []

    def test_default_health_check(self) -> None:
        conn = BaseConnector()
        conn.connector_id = "empty"
        health = conn.health_check()
        assert health.reachable

    def test_invoke_not_implemented(self) -> None:
        conn = BaseConnector()
        conn.connector_id = "empty"
        with pytest.raises(NotImplementedError):
            conn.invoke("anything", {})


if __name__ == "__main__":
    unittest.main()

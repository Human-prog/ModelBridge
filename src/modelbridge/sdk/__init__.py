"""ModelBridge Python SDK (Phase 3).

The SDK is the public API for external developers building connectors,
capabilities, and integrations for ModelBridge.

Example::

    from modelbridge.sdk import BaseConnector, ConnectorType, AuthScheme

    class MyConnector(BaseConnector):
        connector_id = "my-service"
        display_name = "My Service"
        connector_type = ConnectorType.REST

        def discover(self):
            return self._descriptor

        def health_check(self):
            ...

        def list_capabilities(self):
            return self._capabilities

        def invoke(self, capability_id, params):
            ...
"""

from __future__ import annotations

from modelbridge.contracts.connector_v1 import (
    AuthScheme,
    CapabilityState,
    ConnectorCallResult,
    ConnectorCapability,
    ConnectorDescriptor,
    ConnectorHealth,
    ConnectorManifest,
    ConnectorType,
)
from modelbridge.sdk.connector import BaseConnector

__all__ = [
    "AuthScheme",
    "CapabilityState",
    "ConnectorCallResult",
    "ConnectorCapability",
    "ConnectorDescriptor",
    "ConnectorHealth",
    "ConnectorManifest",
    "ConnectorType",
    "BaseConnector",
]

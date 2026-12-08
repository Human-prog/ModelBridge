"""Example SDK connector demonstrating the BaseConnector developer interface.

This is a reference implementation that external connector developers can
copy and adapt.  It models a simple echo service with two capabilities:

  * ``echo.text``  — returns the input message unchanged
  * ``echo.reverse`` — returns the input message reversed

No network calls are made, so the connector is fully offline and safe to
run in any environment.  It registers with the ConnectorRegistry and can be
probed via the integration health endpoint.
"""

from __future__ import annotations

from modelbridge.contracts.connector_v1 import (
    AuthScheme,
    CapabilityState,
    ConnectorCallResult,
    ConnectorHealth,
    ConnectorType,
)
from modelbridge.sdk import BaseConnector


class ExampleEchoConnector(BaseConnector):
    """Example echo connector built on the BaseConnector SDK.

    Use this as a template for building your own connectors.  Subclass
    ``BaseConnector``, set the class attributes, declare capabilities with
    ``add_capability``, and implement ``invoke``.
    """

    connector_id = "example-echo"
    display_name = "Example Echo Connector"
    connector_type = ConnectorType.PLUGIN

    def __init__(self) -> None:
        super().__init__(auth_scheme=AuthScheme.NONE)
        self.add_capability(
            name="Echo text",
            interface="echo.text",
            description="Returns the input message unchanged.",
            state=CapabilityState.SUPPORTED,
            input_schema={
                "type": "object",
                "properties": {"message": {"type": "string"}},
                "required": ["message"],
            },
            output_schema={
                "type": "object",
                "properties": {"echo": {"type": "string"}},
                "required": ["echo"],
            },
        )
        self.add_capability(
            name="Reverse text",
            interface="echo.reverse",
            description="Returns the input message reversed.",
            state=CapabilityState.SUPPORTED,
            input_schema={
                "type": "object",
                "properties": {"message": {"type": "string"}},
                "required": ["message"],
            },
            output_schema={
                "type": "object",
                "properties": {"reversed": {"type": "string"}},
                "required": ["reversed"],
            },
        )

    def health_check(self) -> ConnectorHealth:
        from modelbridge.contracts.connector_v1 import ConnectorHealth

        return ConnectorHealth(
            connector_id=self.connector_id,
            reachable=True,
            message="Example echo connector is operational.",
        )

    def invoke(self, capability_id: str, params: dict[str, object]) -> ConnectorCallResult:
        message = params.get("message", "")
        if not isinstance(message, str):
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error="message must be a string",
            )
        # Resolve the capability by ID, then dispatch by interface.
        cap = next((c for c in self._capabilities if c.id == capability_id), None)
        if cap is None:
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=f"unknown capability: {capability_id}",
            )
        if cap.interface == "echo.text":
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=True,
                result={"echo": message},
            )
        if cap.interface == "echo.reverse":
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=True,
                result={"reversed": message[::-1]},
            )
        return ConnectorCallResult(
            capability_id=capability_id,
            ok=False,
            error=f"unknown capability: {capability_id}",
        )


__all__ = ["ExampleEchoConnector"]

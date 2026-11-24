"""MCP client connector (Phase 1).

Connects ModelBridge to external Model Context Protocol (MCP) servers,
listing their tools as capabilities and invoking them through the common
internal capability interface.

MCP is a client-server protocol: ModelBridge acts as an MCP *client*, connecting
to servers that expose tools, resources, and prompts.  This connector bridges
MCP capabilities into ModelBridge's capability gateway.
"""

from __future__ import annotations

import json
import subprocess
from typing import Any

from modelbridge.contracts.connector_v1 import (
    AuthScheme,
    ConnectorCallResult,
    ConnectorCapability,
    ConnectorDescriptor,
    ConnectorHealth,
    ConnectorType,
    CapabilityState,
)
from modelbridge.core.errors import ConnectorError, ConnectorUnreachableError
from modelbridge.integration.connectors import ConnectorAdapter


class MCPClientError(ConnectorError):
    """MCP client-specific errors."""


class MCPClientConnector(ConnectorAdapter):
    """Connector adapter for external MCP servers.

    Spawns an MCP server process and communicates over stdio using the
    MCP JSON-RPC protocol.  Each tool exposed by the server becomes a
    ``ConnectorCapability`` with interface ``mcp.tool.<tool_name>``.
    """

    connector_id: str = "mcp-client"
    display_name: str = "MCP Client Connector"
    connector_type: ConnectorType = ConnectorType.MCP

    def __init__(self, command: list[str], *, env: dict[str, str] | None = None) -> None:
        self._command = command
        self._env = env
        self._proc: subprocess.Popen[str] | None = None
        self._request_id = 0
        self._descriptor: ConnectorDescriptor | None = None
        self._capabilities: list[ConnectorCapability] = []

    def discover(self) -> ConnectorDescriptor:
        """Start the MCP server, list tools, and return the identity card."""
        self._start()
        try:
            self._initialize()
            tools = self._list_tools()
            self._capabilities = [
                ConnectorCapability.create(
                    name=tool["name"],
                    interface=f"mcp.tool.{tool['name']}",
                    description=tool.get("description", ""),
                    input_schema=tool.get("inputSchema", {}),
                    state=CapabilityState.SUPPORTED,
                    metadata={"mcp_server": " ".join(self._command)},
                )
                for tool in tools
            ]
            self._descriptor = ConnectorDescriptor(
                id=self.connector_id,
                name=self.display_name,
                type=self.connector_type,
                auth_scheme=AuthScheme.NONE,
                capabilities=self._capabilities,
                state=CapabilityState.SUPPORTED if tools else CapabilityState.PARTIAL,
                metadata={"command": " ".join(self._command), "tool_count": len(tools)},
            )
        except Exception:
            self._descriptor = ConnectorDescriptor(
                id=self.connector_id,
                name=self.display_name,
                type=self.connector_type,
                auth_scheme=AuthScheme.NONE,
                state=CapabilityState.UNSUPPORTED,
                metadata={"command": " ".join(self._command)},
            )
        return self._descriptor

    def health_check(self) -> ConnectorHealth:
        """Probe MCP server reachability."""
        try:
            if self._proc is None or self._proc.poll() is not None:
                return ConnectorHealth(
                    connector_id=self.connector_id,
                    reachable=False,
                    message="MCP server process is not running",
                )
            # A simple initialize ping is sufficient for a read-only probe.
            self._send_request("initialize", {})
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=True,
                message="MCP server is reachable",
            )
        except Exception as exc:  # noqa: BLE001 - health never raises
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=False,
                message=f"MCP server unreachable: {exc}",
            )

    def list_capabilities(self) -> list[ConnectorCapability]:
        """Return advertised MCP tool capabilities."""
        return list(self._capabilities)

    def invoke(
        self,
        capability_id: str,
        params: dict[str, object],
    ) -> ConnectorCallResult:
        """Invoke an MCP tool by capability id.

        capability_id is expected to be ``mcp.tool.<tool_name>``.
        """
        import time

        if not capability_id.startswith("mcp.tool."):
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=f"Unknown capability interface: {capability_id}",
            )

        tool_name = capability_id[len("mcp.tool."):]
        start = time.perf_counter()
        try:
            result = self._send_request("tools/call", {"name": tool_name, "arguments": params})
            latency_ms = (time.perf_counter() - start) * 1000
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=True,
                result=result,
                latency_ms=latency_ms,
            )
        except Exception as exc:  # noqa: BLE001 - convert to result data
            latency_ms = (time.perf_counter() - start) * 1000
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=str(exc),
                latency_ms=latency_ms,
            )

    def shutdown(self) -> None:
        """Terminate the MCP server process."""
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None

    # -- internal MCP protocol ---------------------------------------------

    def _start(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            return
        self._proc = subprocess.Popen(
            self._command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=self._env,
        )

    def _send_request(self, method: str, params: dict[str, object]) -> Any:
        if self._proc is None or self._proc.stdin is None or self._proc.stdout is None:
            raise MCPClientError("MCP server process is not running")
        self._request_id += 1
        request = {
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": method,
            "params": params,
        }
        line = json.dumps(request) + "\n"
        self._proc.stdin.write(line)
        self._proc.stdin.flush()
        response_line = self._proc.stdout.readline()
        if not response_line:
            raise MCPClientError("MCP server closed the connection")
        response = json.loads(response_line)
        if "error" in response:
            raise MCPClientError(
                f"MCP error {response['error'].get('code')}: {response['error'].get('message')}"
            )
        return response.get("result")

    def _initialize(self) -> None:
        self._send_request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "modelbridge", "version": "0.7.0"},
            },
        )
        # Send initialized notification (no response expected per spec)
        if self._proc and self._proc.stdin:
            notification = {"jsonrpc": "2.0", "method": "initialized", "params": {}}
            self._proc.stdin.write(json.dumps(notification) + "\n")
            self._proc.stdin.flush()

    def _list_tools(self) -> list[dict[str, Any]]:
        result = self._send_request("tools/list", {})
        return result.get("tools", []) if isinstance(result, dict) else []


__all__ = ["MCPClientConnector", "MCPClientError"]

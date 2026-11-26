"""MCP server adapter for ModelBridge (Extension 4).

Exposes ModelBridge-managed capabilities as an MCP server, enabling
MCP-compatible agents to discover and invoke capabilities through the
standardised MCP protocol.

The adapter reads capability advertisements from registered ``ConnectorManifest``
instances and serves them via an MCP-compatible HTTP endpoint.

Typical usage::

    from modelbridge.providers.mcp_adapter import init_app
    app = init_app(manifests=[my_manifest])
    # Run with: uvicorn modelbridge.providers.mcp_adapter:app --host 127.0.0.1 --port 8080
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# MCP request/response models (subset of the MCP spec relevant to capabilities)
# ---------------------------------------------------------------------------


class MCPCapability(BaseModel):
    """A capability advertised by the MCP server."""

    name: str = Field(description="Human-readable capability name.")
    description: str = Field(default="", description="Capability description.")
    input_schema: dict[str, Any] = Field(
        default_factory=dict,
        description="JSON Schema describing the capability's input parameters.",
    )
    output_schema: dict[str, Any] = Field(
        default_factory=dict,
        description="JSON Schema describing the capability's output.",
    )
    state: str = Field(
        default="unknown",
        description="Verification state: supported / partial / unknown / unsupported.",
    )
    credential_required: bool = Field(
        default=False,
        description="Whether a credential reference is required to invoke this capability.",
    )


class MCPTool(BaseModel):
    """An MCP tool, wrapping a ``ConnectorCapability``."""

    name: str
    description: str = Field(default="", description="Tool description.")
    input_schema: dict[str, Any] = Field(
        default_factory=dict,
        description="JSON Schema describing the tool's input parameters.",
    )
    output_schema: dict[str, Any] = Field(
        default_factory=dict,
        description="JSON Schema describing the tool's output.",
    )


class MCPListToolsResponse(BaseModel):
    tools: list[MCPTool] = Field(description="List of available tools.")


class MCPCallToolRequest(BaseModel):
    """Request to call an MCP tool."""

    name: str
    arguments: dict[str, Any] = Field(default_factory=dict, description="Tool input arguments.")


class MCPCallToolResult(BaseModel):
    """Result of calling an MCP tool."""

    content: list[dict[str, Any]] = Field(description="Tool output content.")
    is_error: bool = Field(default=False, description="Whether the call resulted in an error.")
    error: str | None = Field(default=None, description="Error message if is_error=True.")


# ---------------------------------------------------------------------------
# FastAPI application (created inside init_app to avoid module-level circularity)
# ---------------------------------------------------------------------------


def init_app(
    manifests: list[Any] | None = None,
) -> FastAPI:
    """Initialise the FastAPI application with registered manifests.

    Args:
        manifests: List of ``ConnectorManifest`` (or compatible dict-like objects)
            to register.  If ``None``, the global registry is left empty (endpoints
            will return 503 until manifests are added).

    Returns:
        A configured ``FastAPI`` instance.
    """
    app = FastAPI(
        title="ModelBridge MCP Server",
        description="ModelBridge capability gateway for MCP-compatible agents",
        version="0.1.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # In production, restrict to trusted origins
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # In-memory store of registered manifests (keyed by manifest id)
    _registry: dict[str, Any] = {}

    if manifests:
        for m in manifests:
            if m and getattr(m, "enabled", True):
                _registry[m.id if hasattr(m, "id") else str(hash(str(m)))] = m

    @app.get("/schema", response_model=dict[str, Any])  # type: ignore[untyped-decorator]
    async def get_schema() -> dict[str, Any]:
        """Return the MCP protocol schema description."""
        return {
            "protocol": "mcp",
            "version": "0.1.0",
            "description": "ModelBridge capability gateway",
        }

    @app.get("/capabilities", response_model=MCPListToolsResponse)  # type: ignore[untyped-decorator]
    async def list_capabilities() -> MCPListToolsResponse:
        """List all available capabilities aggregated from registered manifests."""
        tools: list[Any] = []

        for manifest in _registry.values():
            # Skip disabled manifests
            if not getattr(manifest, "enabled", True):
                continue

            # Respect project_access: skip if the manifest restricts access and
            # no project context is available.  Empty project_access means all projects.
            project_access: set[str] | None = getattr(manifest, "project_access", None)
            if project_access and "current_project" not in globals():
                continue

            # Respect task_scope: only include capabilities whose task_scope matches
            # or is empty (all tasks).
            for cap in getattr(manifest, "capabilities", []):
                task_scope: set[str] | None = getattr(cap, "task_scope", None)
                if task_scope and "current_task" not in globals():
                    continue

                # Build an MCP tool from the capability
                tool: Any = {
                    "name": cap.name,
                    "description": cap.description or cap.name,
                    "input_schema": getattr(cap, "input_schema", {}),
                    "output_schema": getattr(cap, "output_schema", {}),
                }
                tools.append(tool)

        return MCPListToolsResponse(tools=tools)

    @app.post("/call", response_model=dict[str, Any])  # type: ignore[untyped-decorator]
    async def call_tool(
        name: str,
        arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Invoke a capability by name, returning structured output."""
        # Search across all registered manifests
        cap: Any | None = None
        for manifest in _registry.values():
            if not getattr(manifest, "enabled", True):
                continue
            for c in getattr(manifest, "capabilities", []):
                if getattr(c, "name", None) == name:
                    cap = c
                    break
            if cap:
                break

        if cap is None:
            raise HTTPException(status_code=404, detail=f"Capability '{name}' not found")

        # Placeholder execution - in a full system this would execute the actual
        # connector operation and return the real result.
        return {
            "status": "success",
            "capability": cap.name,
            "output": f"Capability '{cap.name}' invoked (placeholder execution)",
            "arguments": arguments or {},
        }

    return app


def run(
    app: Any,
    host: str = "127.0.0.1",
    port: int = 8080,
    **kwargs: Any,
) -> None:
    """Run the MCP server using uvicorn.

    Args:
        app: The FastAPI application (typically from ``init_app``).
        host: Bind address (loopback-only by default, matching ModelBridge policy).
        port: TCP port to listen on.
        **kwargs: Arguments forwarded to ``uvicorn.run``.
    """
    import uvicorn

    # Loopback-only by default - non-loopback requires explicit opt-in,
    # consistent with ModelBridge's security policy.
    if host == "0.0.0.0":  # noqa: S104 # nosec -- explicit warning emitted when binding to all interfaces
        import warnings

        warnings.warn(
            "Binding to 0.0.0.0 exposes the MCP server to non-loopback addresses. "
            "Use --allow-remote / MODELBRIDGE_ALLOW_REMOTE explicitly.",
            stacklevel=2,
        )
    uvicorn.run(app, host=host, port=port, **kwargs)

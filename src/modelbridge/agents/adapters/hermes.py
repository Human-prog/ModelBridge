"""Hermes agent adapter.

Hermes is an independent AI agent runtime.  ModelBridge connects to it via
its HTTP API.  No Hermes-specific assumptions are baked into the core; this
adapter isolates Hermes-specific behaviour.
"""

from __future__ import annotations

from modelbridge.agents.adapters.generic_http import GenericHTTPAgentAdapter
from modelbridge.contracts.agent_v1 import AgentDescriptor as _AD
from modelbridge.contracts.agent_v1 import AgentFramework, ContextFormat


class HermesAgentAdapter(GenericHTTPAgentAdapter):
    """Adapter for a Hermes agent instance."""

    def __init__(
        self,
        agent_id: str,
        name: str,
        endpoint: str,
        *,
        model: str = "",
        capabilities: list[str] | None = None,
    ) -> None:
        super().__init__(
            agent_id=agent_id,
            name=name,
            endpoint=endpoint,
            model=model,
            capabilities=capabilities or ["chat", "context_transfer"],
            supported_formats=[ContextFormat.HERMES_TRANSFER, ContextFormat.CANONICAL],
            produced_formats=[ContextFormat.HERMES_TRANSFER, ContextFormat.CANONICAL],
        )

    def describe(self) -> _AD:
        desc = super().describe()
        # Override framework to HERMES
        return _AD(
            agent_id=desc.agent_id,
            name=desc.name,
            framework=AgentFramework.HERMES,
            version=desc.version,
            endpoint=desc.endpoint,
            runtime=desc.runtime,
            model=desc.model,
            capabilities=desc.capabilities,
            supported_context_formats=desc.supported_context_formats,
            produced_context_formats=desc.produced_context_formats,
            available_tools=desc.available_tools,
            permission_scope=desc.permission_scope,
        )

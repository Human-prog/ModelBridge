"""OpenCode agent adapter.

Wraps an OpenCode platform instance as an agent so it can participate in
context transfers and workflow orchestration.
"""

from __future__ import annotations

from typing import Any

from modelbridge.agents.base import AgentAdapter
from modelbridge.contracts.agent_v1 import (
    AgentCapability,
    AgentDescriptor,
    AgentFramework,
    AgentHealth,
    AgentHealthStatus,
    CapabilityState,
    ContextFormat,
)


class OpenCodeAgentAdapter(AgentAdapter):
    """Adapter for an OpenCode agent instance."""

    def __init__(
        self,
        agent_id: str,
        name: str,
        *,
        model: str = "",
        endpoint: str = "",
        capabilities: list[str] | None = None,
    ) -> None:
        self._agent_id = agent_id
        self._name = name
        self._model = model
        self._endpoint = endpoint
        self._capabilities = capabilities or ["chat", "code_generation"]

    @property
    def agent_id(self) -> str:
        return self._agent_id

    def describe(self) -> AgentDescriptor:
        return AgentDescriptor(
            agent_id=self._agent_id,
            name=self._name,
            framework=AgentFramework.OPENCODE,
            endpoint=self._endpoint,
            model=self._model,
            capabilities=[
                AgentCapability(name=c, state=CapabilityState.UNKNOWN) for c in self._capabilities
            ],
            supported_context_formats=[ContextFormat.OPENCODE_SESSION, ContextFormat.CANONICAL],
            produced_context_formats=[ContextFormat.OPENCODE_SESSION, ContextFormat.CANONICAL],
        )

    def health_check(self) -> AgentHealth:
        # OpenCode health is determined by platform detection; report unknown
        # until a live probe is wired in.
        return AgentHealth(
            agent_id=self._agent_id,
            status=AgentHealthStatus.UNKNOWN,
            error="live health probe not yet wired",
        )

    def supported_context_formats(self) -> list[ContextFormat]:
        return [ContextFormat.OPENCODE_SESSION, ContextFormat.CANONICAL]

    def produced_context_formats(self) -> list[ContextFormat]:
        return [ContextFormat.OPENCODE_SESSION, ContextFormat.CANONICAL]

    def receive_context(self, package: Any) -> bool:
        # Delivery to OpenCode is handled by the platform adapter in Phase 6.
        return False

"""Agent adapter protocol.

Framework-specific behaviour is isolated here; the core orchestrator only
talks to :class:`AgentAdapter`.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from modelbridge.contracts.agent_v1 import (
    AgentDescriptor,
    AgentHealth,
    AgentHealthStatus,
    ContextFormat,
)


@runtime_checkable
class AgentAdapter(Protocol):
    """Protocol implemented by every agent adapter."""

    @property
    def agent_id(self) -> str:
        """Opaque identifier for this agent instance."""
        ...

    def describe(self) -> AgentDescriptor:
        """Return the agent's static descriptor."""
        ...

    def health_check(self) -> AgentHealth:
        """Probe the agent and return its health status."""
        ...

    def supported_context_formats(self) -> list[ContextFormat]:
        """Context formats this agent can consume."""
        ...

    def produced_context_formats(self) -> list[ContextFormat]:
        """Context formats this agent can produce."""
        ...

    def receive_context(self, package: Any) -> bool:
        """Deliver a context package to the agent. Returns True on success."""
        ...


class AgentHealthResult:
    """Convenience wrapper around :class:`AgentHealth`."""

    def __init__(self, health: AgentHealth) -> None:
        self.health = health

    @property
    def is_healthy(self) -> bool:
        return self.health.status == AgentHealthStatus.HEALTHY

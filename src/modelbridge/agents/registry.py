"""Agent registry.

Phase 1 establishes the registry skeleton; full registration, discovery and
health-checking land in Phase 4.
"""

from __future__ import annotations

from modelbridge.agents.base import AgentAdapter


class AgentRegistry:
    """In-memory registry of registered agents."""

    def __init__(self) -> None:
        self._agents: dict[str, AgentAdapter] = {}

    def register(self, adapter: AgentAdapter) -> None:
        if adapter.agent_id in self._agents:
            raise ValueError(f"agent {adapter.agent_id!r} is already registered")
        self._agents[adapter.agent_id] = adapter

    def get(self, agent_id: str) -> AgentAdapter | None:
        return self._agents.get(agent_id)

    def list_ids(self) -> list[str]:
        return sorted(self._agents)

    def unregister(self, agent_id: str) -> bool:
        return self._agents.pop(agent_id, None) is not None

    def __len__(self) -> int:
        return len(self._agents)

    def __contains__(self, agent_id: str) -> bool:
        return agent_id in self._agents


def create_agent_registry() -> AgentRegistry:
    """Factory for an empty agent registry."""
    return AgentRegistry()

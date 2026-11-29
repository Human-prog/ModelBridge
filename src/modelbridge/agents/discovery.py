"""Agent discovery service.

Phase 4: manual registration, configuration-based registration, health
checking, capability discovery, connection testing, deregistration.

Discovery never scans external machines or services without explicit
configuration and authorization.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from modelbridge.agents.base import AgentAdapter
from modelbridge.agents.registry import AgentRegistry
from modelbridge.contracts.agent_v1 import AgentHealth, AgentHealthStatus

logger = logging.getLogger(__name__)


class AgentDiscoveryService:
    """Manages agent registration, health checks, and deregistration."""

    def __init__(self, registry: AgentRegistry | None = None) -> None:
        self.registry = registry or AgentRegistry()

    def register(self, adapter: AgentAdapter) -> None:
        """Register an agent adapter. Raises ValueError if already registered."""
        self.registry.register(adapter)
        logger.info("Agent registered: %s", adapter.agent_id)

    def deregister(self, agent_id: str) -> bool:
        """Deregister an agent. Returns True if it was registered."""
        removed = self.registry.unregister(agent_id)
        if removed:
            logger.info("Agent deregistered: %s", agent_id)
        return removed

    def health_check(self, agent_id: str) -> AgentHealth:
        """Probe a single agent and return its health status."""
        adapter = self.registry.get(agent_id)
        if adapter is None:
            return AgentHealth(
                agent_id=agent_id,
                status=AgentHealthStatus.NOT_CONFIGURED,
                error=f"agent {agent_id!r} is not registered",
                checked_at=datetime.now(UTC),
            )
        try:
            return adapter.health_check()
        except Exception as exc:  # broad: health probe must not crash the service
            logger.warning("Health check failed for %s: %s", agent_id, exc)
            return AgentHealth(
                agent_id=agent_id,
                status=AgentHealthStatus.OFFLINE,
                error=str(exc),
                checked_at=datetime.now(UTC),
            )

    def health_check_all(self) -> dict[str, AgentHealth]:
        """Probe all registered agents."""
        return {aid: self.health_check(aid) for aid in self.registry.list_ids()}

    def list_agents(self) -> list[str]:
        """Return sorted list of registered agent IDs."""
        return self.registry.list_ids()

    def get_agent(self, agent_id: str) -> AgentAdapter | None:
        return self.registry.get(agent_id)

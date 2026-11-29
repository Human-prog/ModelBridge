"""Context delivery.

Phase 5, Stage 7: send a transformed package to the destination agent using
the appropriate adapter.  Requires delivery confirmation where supported.
"""

from __future__ import annotations

import logging
from typing import Any

from modelbridge.agents.base import AgentAdapter

logger = logging.getLogger(__name__)


class DeliveryResult:
    """Result of a context delivery attempt."""

    def __init__(self, *, success: bool, agent_id: str, error: str | None = None) -> None:
        self.success = success
        self.agent_id = agent_id
        self.error = error


class ContextDeliveryService:
    """Delivers context packages to destination agents."""

    def deliver(self, package: Any, adapter: AgentAdapter) -> DeliveryResult:
        """Deliver a package to an agent adapter."""
        if not package.destination_agent:
            return DeliveryResult(
                success=False, agent_id="", error="no destination agent specified"
            )
        try:
            ok = adapter.receive_context(package.model_dump(mode="json"))
            if ok:
                logger.info(
                    "Context delivered to %s (package=%s)",
                    package.destination_agent,
                    package.package_id,
                )
                return DeliveryResult(success=True, agent_id=package.destination_agent)
            return DeliveryResult(
                success=False, agent_id=package.destination_agent, error="adapter rejected delivery"
            )
        except Exception as exc:  # broad: delivery must not crash the service
            logger.warning("Delivery failed for %s: %s", package.destination_agent, exc)
            return DeliveryResult(success=False, agent_id=package.destination_agent, error=str(exc))

"""ModelBridge agent infrastructure.

Phase 1 (Architecture Consolidation): establishes the agent contract surface
and adapter boundary.  Full registry, discovery, capability matching and
communication land in Phase 4.

Adapters live under ``agents/adapters/`` and implement
:class:`modelbridge.agents.base.AgentAdapter`.
"""

from __future__ import annotations

from modelbridge.agents.adapters import (
    GenericHTTPAgentAdapter,
    HermesAgentAdapter,
    OpenCodeAgentAdapter,
)
from modelbridge.agents.base import AgentAdapter, AgentHealthResult
from modelbridge.agents.capabilities import CapabilityMatcher
from modelbridge.agents.discovery import AgentDiscoveryService
from modelbridge.agents.registry import AgentRegistry, create_agent_registry

__all__ = [
    "AgentAdapter",
    "AgentDiscoveryService",
    "AgentHealthResult",
    "AgentRegistry",
    "CapabilityMatcher",
    "GenericHTTPAgentAdapter",
    "HermesAgentAdapter",
    "OpenCodeAgentAdapter",
    "create_agent_registry",
]

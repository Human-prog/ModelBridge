"""Agent capability matching.

Phase 4: capability registry and matching logic.  A user should be able to
identify which registered agents are suitable for a task, using actual
declared capabilities, with explanations.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from modelbridge.agents.discovery import AgentDiscoveryService
from modelbridge.contracts.agent_v1 import CapabilityState


@dataclass
class CapabilityMatch:
    """Result of matching an agent against a task's requirements."""

    agent_id: str
    suitable: bool
    matched_capabilities: list[str] = field(default_factory=list)
    missing_capabilities: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


class CapabilityMatcher:
    """Matches agents to task requirements based on declared capabilities."""

    def __init__(self, discovery: AgentDiscoveryService) -> None:
        self.discovery = discovery

    def match(
        self,
        required_capabilities: list[str],
        *,
        required_context_formats: list[str] | None = None,
    ) -> list[CapabilityMatch]:
        """Return capability matches for all registered agents."""
        results: list[CapabilityMatch] = []
        for agent_id in self.discovery.list_agents():
            adapter = self.discovery.get_agent(agent_id)
            if adapter is None:
                continue
            descriptor = adapter.describe()
            declared = {
                c.name for c in descriptor.capabilities if c.state != CapabilityState.UNSUPPORTED
            }
            matched = [cap for cap in required_capabilities if cap in declared]
            missing = [cap for cap in required_capabilities if cap not in declared]

            reasons: list[str] = []
            if missing:
                reasons.append(f"missing capabilities: {', '.join(missing)}")
            if required_context_formats:
                supported = {f.value for f in adapter.supported_context_formats()}
                fmt_missing = [f for f in required_context_formats if f not in supported]
                if fmt_missing:
                    missing.extend(fmt_missing)
                    reasons.append(f"unsupported context formats: {', '.join(fmt_missing)}")

            suitable = len(missing) == 0
            if suitable:
                reasons.append("all required capabilities and context formats are supported")

            results.append(
                CapabilityMatch(
                    agent_id=agent_id,
                    suitable=suitable,
                    matched_capabilities=matched,
                    missing_capabilities=missing,
                    reasons=reasons,
                )
            )
        return results

    def find_suitable(
        self,
        required_capabilities: list[str],
        *,
        required_context_formats: list[str] | None = None,
    ) -> list[str]:
        """Return agent IDs that are suitable for the given requirements."""
        matches = self.match(
            required_capabilities, required_context_formats=required_context_formats
        )
        return [m.agent_id for m in matches if m.suitable]

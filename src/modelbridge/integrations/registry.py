"""Integration registry.

Phase 8: extensible connector architecture.  Integrations declare identity,
version, capabilities, permissions, authentication requirements, supported
operations, and configuration schema.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class IntegrationDescriptor:
    """Static description of a registered integration."""

    integration_id: str
    name: str
    version: str = "1.0.0"
    integration_type: str = "custom"  # provider, agent, mcp, rest, productivity, data, monitoring
    capabilities: list[str] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)
    auth_scheme: str = "none"
    supported_operations: list[str] = field(default_factory=list)
    config_schema: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True


class IntegrationRegistry:
    """Registry of available integrations."""

    def __init__(self) -> None:
        self._integrations: dict[str, IntegrationDescriptor] = {}

    def register(self, descriptor: IntegrationDescriptor) -> None:
        if descriptor.integration_id in self._integrations:
            raise ValueError(f"integration {descriptor.integration_id!r} already registered")
        self._integrations[descriptor.integration_id] = descriptor
        logger.info("Integration registered: %s", descriptor.integration_id)

    def get(self, integration_id: str) -> IntegrationDescriptor | None:
        return self._integrations.get(integration_id)

    def list_all(self) -> list[IntegrationDescriptor]:
        return sorted(self._integrations.values(), key=lambda d: d.integration_id)

    def list_enabled(self) -> list[IntegrationDescriptor]:
        return [d for d in self.list_all() if d.enabled]

    def unregister(self, integration_id: str) -> bool:
        return self._integrations.pop(integration_id, None) is not None

    def __len__(self) -> int:
        return len(self._integrations)


def create_integration_registry() -> IntegrationRegistry:
    return IntegrationRegistry()

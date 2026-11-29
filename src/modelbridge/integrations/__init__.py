"""Integration ecosystem.

Phase 8: extensible connector architecture. Integrations declare identity,
version, capabilities, permissions, authentication requirements, supported
operations, and configuration schema.
"""

from __future__ import annotations

from modelbridge.integrations.registry import (
    IntegrationDescriptor,
    IntegrationRegistry,
    create_integration_registry,
)

__all__ = [
    "IntegrationDescriptor",
    "IntegrationRegistry",
    "create_integration_registry",
]

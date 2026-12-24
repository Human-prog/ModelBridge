"""Provider adapters registry package.

Phase 1 defines the contract only.  Concrete adapters ship in later phases:
Ollama (Phase 2), generic OpenAI-compatible (Phase 5), GitHub (Phase 11), hosted APIs (Phase 8+).

This module exports the provider configuration manager, routing utilities,
and workforce management entities.
"""

from __future__ import annotations

from modelbridge.providers.base import ProviderAdapter
from modelbridge.providers.configuration import (
    ProviderConfigStatus,
    ProviderConfiguration,
    ProviderConfigurationManager,
)
from modelbridge.providers.routing import (
    FallbackEvent,
    FallbackReason,
    ModelRoute,
    ModelRouter,
    RoutingRule,
    RoutingStrategy,
    create_default_router,
)
from modelbridge.workforce import (
    Delegation,
    TaskAssignment,
    Team,
    Workflow,
    WorkforceRegistry,
)

__all__ = [
    "Delegation",
    "FallbackEvent",
    "FallbackReason",
    "ModelRoute",
    # Routing
    "ModelRouter",
    "ProviderAdapter",
    "ProviderConfigStatus",
    # Configuration
    "ProviderConfiguration",
    "ProviderConfigurationManager",
    "RoutingRule",
    "RoutingStrategy",
    "TaskAssignment",
    "Team",
    "Workflow",
    # Workforce
    "WorkforceRegistry",
    "create_default_router",
]

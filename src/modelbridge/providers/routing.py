"""Provider routing and fallback defaults (M4.5).

Implements model-to-provider routing with fallback chains based on
priority, capability matching, and health status.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any
from uuid import uuid4

from modelbridge.contracts.provider_v1 import ModelCapability, ProviderType


class RoutingStrategy(Enum):
    """Strategy for selecting a provider for a model request."""

    PRIORITY = "priority"  # Use highest priority (lowest number) healthy provider
    ROUND_ROBIN = "round_robin"  # Distribute across healthy providers
    LOWEST_LATENCY = "lowest_latency"  # Prefer provider with lowest recent latency
    CAPABILITY_MATCH = "capability_match"  # Prefer providers supporting required capabilities
    MANUAL = "manual"  # Explicit model-to-provider mapping


class FallbackReason(Enum):
    """Reason for fallback activation."""

    UNHEALTHY = "unhealthy"
    MODEL_UNAVAILABLE = "model_unavailable"
    CAPABILITY_MISSING = "capability_missing"
    RATE_LIMITED = "rate_limited"
    AUTH_FAILED = "auth_failed"
    QUOTA_EXCEEDED = "quota_exceeded"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class ModelRoute:
    """Explicit model-to-provider route with fallback chain."""

    model_id: str
    primary_provider: str
    fallback_providers: tuple[str, ...] = ()
    required_capabilities: tuple[ModelCapability, ...] = ()
    routing_strategy: RoutingStrategy = RoutingStrategy.PRIORITY
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class FallbackEvent:
    """Record of a fallback activation."""

    event_id: str
    model_id: str
    from_provider: str
    to_provider: str
    reason: FallbackReason
    timestamp: datetime
    error_message: str | None = None


@dataclass(frozen=True, slots=True)
class RoutingRule:
    """Routing rule for automatic model-to-provider assignment."""

    rule_id: str
    name: str
    provider_types: tuple[ProviderType, ...] = ()
    model_patterns: tuple[str, ...] = ()  # glob patterns
    required_capabilities: tuple[ModelCapability, ...] = ()
    routing_strategy: RoutingStrategy = RoutingStrategy.PRIORITY
    min_priority: int = 0
    max_priority: int = 1000
    enabled: bool = True
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class ModelRouter:
    """Routes model requests to providers with fallback support.

    Uses explicit routes, routing rules, and provider health to select
    the best provider for a given model request.
    """

    def __init__(self) -> None:
        self._routes: dict[str, ModelRoute] = {}  # model_id -> route
        self._rules: list[RoutingRule] = []
        self._fallback_history: list[FallbackEvent] = []
        self._max_history: int = 1000

    # -- Explicit routes -----------------------------------------------------

    def add_route(self, route: ModelRoute) -> None:
        """Add or update an explicit model route."""
        self._routes[route.model_id] = route

    def remove_route(self, model_id: str) -> bool:
        """Remove an explicit route."""
        if model_id in self._routes:
            del self._routes[model_id]
            return True
        return False

    def get_route(self, model_id: str) -> ModelRoute | None:
        """Get explicit route for a model."""
        return self._routes.get(model_id)

    def list_routes(self) -> list[ModelRoute]:
        """List all explicit routes."""
        return list(self._routes.values())

    # -- Routing rules -------------------------------------------------------

    def add_rule(self, rule: RoutingRule) -> None:
        """Add a routing rule."""
        self._rules.append(rule)
        # Sort by priority (enabled first, then creation time)
        self._rules.sort(key=lambda r: (not r.enabled, r.created_at))

    def remove_rule(self, rule_id: str) -> bool:
        """Remove a routing rule by ID."""
        for i, rule in enumerate(self._rules):
            if rule.rule_id == rule_id:
                self._rules.pop(i)
                return True
        return False

    def list_rules(self) -> list[RoutingRule]:
        """List all routing rules."""
        return list(self._rules)

    # -- Provider selection --------------------------------------------------

    def select_provider(
        self,
        model_id: str,
        available_providers: dict[str, ProviderType],
        provider_health: dict[str, bool],
        provider_priorities: dict[str, int],
        provider_capabilities: dict[str, tuple[ModelCapability, ...]] | None = None,
    ) -> tuple[str, list[FallbackEvent]]:
        """Select the best provider for a model.

        Args:
            model_id: The model to route
            available_providers: provider_id -> ProviderType mapping
            provider_health: provider_id -> is_healthy mapping
            provider_priorities: provider_id -> priority mapping
            provider_capabilities: provider_id -> supported capabilities

        Returns:
            Tuple of (selected_provider_id, fallback_events)

        Raises:
            ValueError: If no suitable provider found
        """
        fallback_events: list[FallbackEvent] = []

        # 1. Check explicit route
        route = self._routes.get(model_id)
        if route:
            return self._select_from_route(
                route,
                available_providers,
                provider_health,
                provider_priorities,
                provider_capabilities or {},
                fallback_events,
            )

        # 2. Check routing rules
        for rule in self._rules:
            if not rule.enabled:
                continue
            if not self._rule_matches(rule, model_id, available_providers):
                continue

            matched = self._select_by_rule(
                rule,
                model_id,
                available_providers,
                provider_health,
                provider_priorities,
                provider_capabilities or {},
                fallback_events,
            )
            if matched:
                return matched, fallback_events

        # 3. Default: use highest priority healthy provider
        healthy_providers = [
            (pid, provider_priorities.get(pid, 100))
            for pid, healthy in provider_health.items()
            if healthy and pid in available_providers
        ]
        if not healthy_providers:
            raise ValueError(f"No healthy providers available for model {model_id}")

        healthy_providers.sort(key=lambda x: x[1])  # Lowest priority number first
        return healthy_providers[0][0], fallback_events

    def _rule_matches(
        self,
        rule: RoutingRule,
        model_id: str,
        available_providers: dict[str, ProviderType],
    ) -> bool:
        """Check if a routing rule matches the model."""
        # Check provider type filter
        if rule.provider_types:
            has_type = any(
                available_providers.get(pid) in rule.provider_types for pid in available_providers
            )
            if not has_type:
                return False

        # Check model pattern
        if rule.model_patterns:
            import fnmatch

            matched = any(fnmatch.fnmatch(model_id, pattern) for pattern in rule.model_patterns)
            if not matched:
                return False

        return True

    def _select_by_rule(
        self,
        rule: RoutingRule,
        model_id: str,
        available_providers: dict[str, ProviderType],
        provider_health: dict[str, bool],
        provider_priorities: dict[str, int],
        provider_capabilities: dict[str, tuple[ModelCapability, ...]],
        fallback_events: list[FallbackEvent],
    ) -> str | None:
        """Select provider using a routing rule."""
        candidates: list[tuple[str, int]] = []

        for pid, ptype in available_providers.items():
            if rule.provider_types and ptype not in rule.provider_types:
                continue

            # Check health
            if not provider_health.get(pid, False):
                continue

            # Check priority range
            priority = provider_priorities.get(pid, 100)
            if priority < rule.min_priority or priority > rule.max_priority:
                continue

            # Check required capabilities
            if rule.required_capabilities:
                caps = provider_capabilities.get(pid, ())
                if not all(c in caps for c in rule.required_capabilities):
                    continue

            candidates.append((pid, priority))

        if not candidates:
            return None

        # Apply strategy
        if rule.routing_strategy == RoutingStrategy.PRIORITY:
            candidates.sort(key=lambda x: x[1])
            return candidates[0][0]

        # For other strategies, return first healthy match
        return candidates[0][0]

    def _select_from_route(
        self,
        route: ModelRoute,
        available_providers: dict[str, ProviderType],
        provider_health: dict[str, bool],
        provider_priorities: dict[str, int],
        provider_capabilities: dict[str, tuple[ModelCapability, ...]],
        fallback_events: list[FallbackEvent],
    ) -> tuple[str, list[FallbackEvent]]:
        """Select provider from an explicit route with fallback chain."""
        # Check primary
        if (
            route.primary_provider in available_providers
            and provider_health.get(route.primary_provider, False)
            and self._capabilities_match(
                route.required_capabilities,
                provider_capabilities.get(route.primary_provider, ()),
            )
        ):
            return route.primary_provider, fallback_events

        # Try fallbacks
        for fallback_pid in route.fallback_providers:
            if fallback_pid not in available_providers:
                continue
            if not provider_health.get(fallback_pid, False):
                continue
            if self._capabilities_match(
                route.required_capabilities, provider_capabilities.get(fallback_pid, ())
            ):
                # Record fallback event
                event = FallbackEvent(
                    event_id=f"fb-{uuid4().hex[:12]}",
                    model_id=route.model_id,
                    from_provider=route.primary_provider,
                    to_provider=fallback_pid,
                    reason=FallbackReason.UNHEALTHY,
                    timestamp=datetime.now(UTC),
                )
                fallback_events.append(event)
                self._fallback_history.append(event)
                if len(self._fallback_history) > self._max_history:
                    self._fallback_history = self._fallback_history[-self._max_history :]
                return fallback_pid, fallback_events

        raise ValueError(
            f"No healthy provider in route for model {route.model_id}: "
            f"primary={route.primary_provider}, fallbacks={route.fallback_providers}"
        )

    def _capabilities_match(
        self,
        required: tuple[ModelCapability, ...],
        available: tuple[ModelCapability, ...],
    ) -> bool:
        """Check if available capabilities cover required ones."""
        return all(req in available for req in required)

    # -- Fallback history ----------------------------------------------------

    def get_fallback_history(
        self,
        model_id: str | None = None,
        limit: int = 100,
    ) -> list[FallbackEvent]:
        """Get fallback history, optionally filtered by model."""
        events = self._fallback_history
        if model_id:
            events = [e for e in events if e.model_id == model_id]
        return events[-limit:]

    def clear_fallback_history(self) -> int:
        """Clear fallback history and return count of removed events."""
        count = len(self._fallback_history)
        self._fallback_history.clear()
        return count


# -- Default routing rules ---------------------------------------------------

DEFAULT_ROUTING_RULES: list[RoutingRule] = [
    RoutingRule(
        rule_id="default-local-first",
        name="Prefer local providers for all models",
        provider_types=(ProviderType.LOCAL_SERVER,),
        routing_strategy=RoutingStrategy.PRIORITY,
        min_priority=0,
        max_priority=50,
    ),
    RoutingRule(
        rule_id="default-hosted-fallback",
        name="Hosted API fallback",
        provider_types=(ProviderType.HOSTED_API, ProviderType.OPENAI_COMPATIBLE),
        routing_strategy=RoutingStrategy.PRIORITY,
        min_priority=51,
        max_priority=1000,
    ),
    RoutingRule(
        rule_id="default-vision-capable",
        name="Vision models to vision-capable providers",
        required_capabilities=(ModelCapability.VISION,),
        routing_strategy=RoutingStrategy.CAPABILITY_MATCH,
    ),
    RoutingRule(
        rule_id="default-tool-calling",
        name="Tool calling models to tool-capable providers",
        required_capabilities=(ModelCapability.TOOL_CALLING,),
        routing_strategy=RoutingStrategy.CAPABILITY_MATCH,
    ),
]


def create_default_router() -> ModelRouter:
    """Create a router with default routing rules."""
    router = ModelRouter()
    for rule in DEFAULT_ROUTING_RULES:
        router.add_rule(rule)
    return router


__all__ = [
    "DEFAULT_ROUTING_RULES",
    "FallbackEvent",
    "FallbackReason",
    "ModelRoute",
    "ModelRouter",
    "RoutingRule",
    "RoutingStrategy",
    "create_default_router",
]

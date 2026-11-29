"""Event infrastructure.

Phase 9: event bus for system-wide event propagation and observability.
"""

from __future__ import annotations

from modelbridge.events.bus import Event, EventBus, create_event_bus

__all__ = ["Event", "EventBus", "create_event_bus"]

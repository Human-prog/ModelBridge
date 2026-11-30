"""Simple in-process event bus."""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class Event:
    """A system event."""

    event_type: str
    source: str
    payload: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))


class EventBus:
    """In-process publish/subscribe event bus."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[Callable[[Event], None]]] = defaultdict(list)
        self._history: list[Event] = []

    def subscribe(self, event_type: str, handler: Callable[[Event], None]) -> None:
        self._subscribers[event_type].append(handler)

    def unsubscribe(self, event_type: str, handler: Callable[[Event], None]) -> None:
        self._subscribers[event_type] = [
            h for h in self._subscribers[event_type] if h is not handler
        ]

    def publish(self, event: Event) -> None:
        self._history.append(event)
        for handler in self._subscribers.get(event.event_type, []):
            try:
                handler(event)
            except Exception as exc:  # broad: handler failure must not crash publisher
                logger.warning("Event handler failed for %s: %s", event.event_type, exc)
        # Wildcard subscribers
        for handler in self._subscribers.get("*", []):
            try:
                handler(event)
            except Exception as exc:
                logger.warning("Wildcard handler failed: %s", exc)

    def history(self, event_type: str | None = None, limit: int = 100) -> list[Event]:
        if event_type is None:
            return list(self._history[-limit:])
        return [e for e in self._history if e.event_type == event_type][-limit:]

    def clear(self) -> None:
        self._history.clear()


def create_event_bus() -> EventBus:
    return EventBus()

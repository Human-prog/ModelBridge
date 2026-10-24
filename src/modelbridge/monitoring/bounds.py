"""Concurrency and queue bounds for routing and resource awareness.

Phase 12: enforce bounded concurrency/queue limits and ensure resource pressure
affects routing only through explicit policy.  No kernel driver or privileged
helper is used.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Generic, TypeVar

T = TypeVar("T")


@dataclass
class QueueBounds(Generic[T]):
    """Bounded queue with a maximum capacity.

    Items are dropped or blocked when the queue is full, according to the
    configured ``strategy``.  This is used by the routing engine to prevent
    unbounded growth of in-flight requests.

    Strategy:
    - "block": new items are rejected (caller gets an exception / error)
    - "drop_oldest": oldest item is evicted to make room for the new one
    - "drop_newest": newest item (the one being added) is discarded if full
    """

    capacity: int
    strategy: str = "block"  # "block" | "drop_oldest" | "drop_newest"
    _items: list[T] = field(default_factory=list, repr=False, compare=False)

    def push(self, item: T) -> bool:
        """Attempt to push ``item`` into the queue.

        Returns ``True`` on success, ``False`` if the item was rejected
        (depends on ``strategy``).
        """
        if len(self._items) >= self.capacity:
            if self.strategy == "block":
                return False
            elif self.strategy == "drop_oldest":
                self._items.pop(0)
            elif self.strategy == "drop_newest":
                return False
            else:
                raise ValueError(f"Unknown strategy: {self.strategy}")

        self._items.append(item)
        return True

    def pop(self) -> T | None:
        """Pop and return the oldest item, or ``None`` if empty."""
        if not self._items:
            return None
        return self._items.pop(0)

    def current_size(self) -> int:
        """Return the current number of items in the queue."""
        return len(self._items)

    def is_full(self) -> bool:
        """Return ``True`` if the queue has reached capacity."""
        return len(self._items) >= self.capacity

    def is_empty(self) -> bool:
        """Return ``True`` if the queue is empty."""
        return len(self._items) == 0


@dataclass
class ResourcePolicy:
    """Policy that governs how resource pressure affects routing decisions.

    This is intentionally lightweight and explicit: resource constraints are
    expressed as bounds that the router checks before selecting a model or
    provider.  The policy does *not* auto-throttle I/O; it merely reports
    state so that callers can make informed decisions.
    """

    max_concurrent_requests: int = 5
    queue_strategy: str = "block"  # passed to QueueBounds
    backpressure_threshold: float = 80.0  # percent CPU/RAM at which backpressure is signaled

    def check_backpressure(self, metrics: dict[str, float]) -> bool:
        """Return ``True`` if resource pressure exceeds the threshold.

        ``metrics`` should contain keys like ``"cpu_percent`` and
        ``"memory_percent``.  Missing keys are treated as ``0.0``.
        """
        cpu = metrics.get("cpu_percent", 0.0)
        mem = metrics.get("memory_percent", 0.0)
        return max(cpu, mem) >= self.backpressure_threshold

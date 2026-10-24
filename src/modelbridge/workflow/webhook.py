"""Webhook handling for CI/CD integration.

Phase 19: Optional GitHub and Workflow automation.

Provides webhook endpoint handlers for GitHub webhooks (push, pull_request,
issues, etc.). All webhook handlers are read-only by default - they record
events but do not perform mutations. Callers can register callbacks for
specific event types.

No secrets are ever logged or serialized - only event metadata is recorded.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any


@dataclass
class WebhookEvent:
    """A received webhook event.

    Contains only metadata - never secrets, prompts, or completions.
    """

    event_id: str
    event_type: str  # push, pull_request, issues, etc.
    repository: str
    sender: str
    timestamp: str
    payload: dict[str, Any]
    signature: str | None = None
    verified: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type,
            "repository": self.repository,
            "sender": self.sender,
            "timestamp": self.timestamp,
            "verified": self.verified,
            # payload is intentionally excluded - may contain secrets
        }


class WebhookHandler:
    """Handles incoming webhook events from GitHub and other services.

    Verifies HMAC signatures when a secret is configured, dispatches events
    to registered handlers, and maintains an append-only event log.

    All handlers are synchronous - callers should run this in their own
    event loop or thread.
    """

    def __init__(self, webhook_secret: str | None = None) -> None:
        """Initialize the webhook handler.

        Args:
            webhook_secret: Optional GitHub webhook secret for signature
                verification. If None, signature verification is skipped
                and all events are marked as unverified.
        """
        self.webhook_secret = webhook_secret
        self._handlers: dict[str, list[Callable[[WebhookEvent], None]]] = {}
        self._events: list[WebhookEvent] = []

    def register_handler(self, event_type: str, handler: Callable[[WebhookEvent], None]) -> None:
        """Register a handler for a specific event type.

        Args:
            event_type: The GitHub event type (e.g., "push", "pull_request").
            handler: A callable that receives a WebhookEvent.
        """
        if event_type not in self._handlers:
            self._handlers[event_type] = []
        self._handlers[event_type].append(handler)

    def verify_signature(self, payload: bytes, signature: str | None) -> bool:
        """Verify a GitHub webhook HMAC signature.

        Args:
            payload: The raw request body bytes.
            signature: The X-Hub-Signature-256 header value.

        Returns:
            True if the signature is valid, False otherwise.
        """
        if not self.webhook_secret or not signature:
            return False

        try:
            expected = hmac.new(
                self.webhook_secret.encode("utf-8"),
                payload,
                hashlib.sha256,
            ).hexdigest()
            return hmac.compare_digest(f"sha256={expected}", signature or "")
        except Exception:
            return False

    def handle_event(
        self,
        event_type: str,
        payload: dict[str, Any],
        signature: str | None = None,
        raw_body: bytes | None = None,
    ) -> WebhookEvent:
        """Process an incoming webhook event.

        Args:
            event_type: The GitHub event type.
            payload: The parsed JSON payload.
            signature: Optional X-Hub-Signature-256 header value.
            raw_body: The raw request body for signature verification.

        Returns:
            A WebhookEvent record.
        """
        repo = payload.get("repository", {}).get("full_name", "unknown")
        sender = payload.get("sender", {}).get("login", "unknown")
        event_id = payload.get("installation", {}).get("id", payload.get("zen", "unknown"))

        verified = self.verify_signature(raw_body or b"", signature)

        event = WebhookEvent(
            event_id=str(event_id),
            event_type=event_type,
            repository=repo,
            sender=sender,
            timestamp=datetime.now(UTC).isoformat(),
            payload=payload,
            signature=signature,
            verified=verified,
        )

        self._events.append(event)

        # Dispatch to registered handlers
        handlers = self._handlers.get(event_type, [])
        for handler in handlers:
            with contextlib.suppress(Exception):
                handler(event)

        return event

    def get_events(self, event_type: str | None = None) -> list[WebhookEvent]:
        """Return recorded webhook events.

        Args:
            event_type: Optional filter by event type.

        Returns:
            List of WebhookEvent records, most recent first.
        """
        if event_type:
            return [e for e in reversed(self._events) if e.event_type == event_type]
        return list(reversed(self._events))

    def get_verified_events(self) -> list[WebhookEvent]:
        """Return only verified webhook events."""
        return [e for e in reversed(self._events) if e.verified]


def create_webhook_handler(
    webhook_secret: str | None = None,
) -> WebhookHandler:
    """Create a WebhookHandler instance.

    Args:
        webhook_secret: Optional GitHub webhook secret for signature
            verification.

    Returns:
        A configured WebhookHandler instance.
    """
    return WebhookHandler(webhook_secret=webhook_secret)

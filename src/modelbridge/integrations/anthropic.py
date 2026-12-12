"""Anthropic integration connector (Tier 1).

Connects ModelBridge to the Anthropic API (Claude models, messages).
Authentication is via ``credential_ref`` resolving to an Anthropic API key
through the credential vault -- raw keys are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or Anthropic.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib import request as _urlrequest
from urllib.error import URLError

from modelbridge.contracts.connector_v1 import (
    AuthScheme,
    ConnectorCallResult,
    ConnectorCapability,
    ConnectorDescriptor,
    ConnectorHealth,
    ConnectorType,
)
from modelbridge.core.errors import ModelBridgeError
from modelbridge.integration.connectors import ConnectorUnreachableError
from modelbridge.security.credentials import (
    CredentialManager,
    CredentialNotManagedError,
)
from modelbridge.security.redaction import contains_likely_secret


class AnthropicError(ModelBridgeError):
    """Base class for Anthropic connector errors."""


class AnthropicConnector:
    """Anthropic REST API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "anthropic-rest",
        base_url: str = "https://api.anthropic.com/v1",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Anthropic"
        self.connector_type = ConnectorType.REST
        self.base_url = base_url.rstrip("/")
        self.credential_ref = credential_ref
        self._credentials = credential_manager
        self._fetch = fetch or self._default_fetch
        self._key: str | None = None  # resolved lazily, never logged

    # -- ConnectorAdapter interface ----------------------------------------

    def discover(self) -> ConnectorDescriptor:
        return ConnectorDescriptor(
            id=self.connector_id,
            name=self.display_name,
            type=self.connector_type,
            version="1.0.0",
            capabilities=self.list_capabilities(),
            auth_scheme=AuthScheme.CREDENTIAL_REF,
            base_url=self.base_url,
            credential_ref=self.credential_ref,
        )

    def health_check(self) -> ConnectorHealth:
        try:
            status, _ = self._fetch(f"{self.base_url}/messages", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status in (200, 400),  # 400 = auth present but no body
                message="Anthropic API reachable" if status in (200, 400) else f"HTTP {status}",
            )
        except Exception as exc:
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=False,
                message=(contains_likely_secret(str(exc)) and "[REDACTED]") or str(exc),
            )

    def list_capabilities(self) -> list[ConnectorCapability]:
        return [
            ConnectorCapability.create(
                name="Create message",
                interface="anthropic.messages.create",
                description="Create a Claude message completion.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        key = self._resolve_key()
        headers = self._auth_headers(key)

        if capability_id == "anthropic.messages.create":
            return self._messages_create(headers, params)

        return ConnectorCallResult(
            capability_id=capability_id,
            ok=False,
            error=f"unknown capability {capability_id!r}",
        )

    def shutdown(self) -> None:
        self._key = None

    # -- internal ----------------------------------------------------------

    def _resolve_key(self) -> str | None:
        if not self.credential_ref:
            return None
        if self._key is not None:
            return self._key
        if self._credentials is None:
            return None
        try:
            self._key = self._credentials.get_credential(self.credential_ref)
        except CredentialNotManagedError:
            return None
        return self._key

    def _auth_headers(self, key: str | None = None) -> dict[str, str] | None:
        if key is None:
            key = self._resolve_key()
        if not key:
            return None
        return {
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }

    def _messages_create(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        model = params.get("model", "claude-3-haiku-20240307")
        max_tokens = params.get("max_tokens", 1024)
        messages = params.get("messages", [])
        body = json.dumps({"model": model, "max_tokens": max_tokens, "messages": messages}).encode(
            "utf-8"
        )
        headers = dict(headers or {})
        headers["Content-Type"] = "application/json"

        status, resp_body = self._fetch(
            f"{self.base_url}/messages",
            headers,
        )
        if status != 200:
            return ConnectorCallResult(
                capability_id="anthropic.messages.create",
                ok=False,
                error=f"HTTP {status}: {resp_body}",
            )
        try:
            data = json.loads(resp_body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="anthropic.messages.create",
            ok=True,
            result={
                "id": data.get("id"),
                "model": data.get("model"),
                "content": data.get("content", []),
                "stop_reason": data.get("stop_reason"),
            },
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"Anthropic API unreachable: {exc}") from exc


__all__ = ["AnthropicConnector", "AnthropicError"]

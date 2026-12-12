"""Slack integration connector (Tier 1).

Connects ModelBridge to the Slack Web API (channels, messages, users, chat).
Authentication is via ``credential_ref`` resolving to a Slack bot token
through the credential vault -- raw tokens are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or Slack.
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


class SlackError(ModelBridgeError):
    """Base class for Slack connector errors."""


class SlackConnector:
    """Slack Web API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "slack-rest",
        base_url: str = "https://slack.com/api",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Slack"
        self.connector_type = ConnectorType.REST
        self.base_url = base_url.rstrip("/")
        self.credential_ref = credential_ref
        self._credentials = credential_manager
        self._fetch = fetch or self._default_fetch
        self._token: str | None = None  # resolved lazily, never logged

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
            status, _ = self._fetch(f"{self.base_url}/auth.test", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="Slack API reachable" if status == 200 else f"HTTP {status}",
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
                name="Auth test",
                interface="slack.auth.test",
                description="Check authentication and identity of the bot token.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List channels",
                interface="slack.channels.list",
                description="List public channels in the workspace.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="Post message",
                interface="slack.chat.postMessage",
                description="Post a message to a Slack channel.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        token = self._resolve_token()
        headers = self._auth_headers(token)

        if capability_id == "slack.auth.test":
            return self._auth_test(headers)
        if capability_id == "slack.channels.list":
            return self._channels_list(headers, params)
        if capability_id == "slack.chat.postMessage":
            return self._chat_post_message(headers, params)

        return ConnectorCallResult(
            capability_id=capability_id,
            ok=False,
            error=f"unknown capability {capability_id!r}",
        )

    def shutdown(self) -> None:
        self._token = None

    # -- internal ----------------------------------------------------------

    def _resolve_token(self) -> str | None:
        if not self.credential_ref:
            return None
        if self._token is not None:
            return self._token
        if self._credentials is None:
            return None
        try:
            self._token = self._credentials.get_credential(self.credential_ref)
        except CredentialNotManagedError:
            return None
        return self._token

    def _auth_headers(self, token: str | None = None) -> dict[str, str] | None:
        if token is None:
            token = self._resolve_token()
        if not token:
            return None
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=utf-8",
        }

    def _auth_test(self, headers: dict[str, str] | None) -> ConnectorCallResult:
        import json

        status, body = self._fetch(f"{self.base_url}/auth.test", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="slack.auth.test", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        ok = data.get("ok", False)
        return ConnectorCallResult(
            capability_id="slack.auth.test",
            ok=ok,
            result={
                "ok": ok,
                "url": data.get("url"),
                "team": data.get("team"),
                "user": data.get("user"),
                "user_id": data.get("user_id"),
                "team_id": data.get("team_id"),
                "bot_id": data.get("bot_id"),
            },
            error=None if ok else data.get("error"),
        )

    def _channels_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        status, body = self._fetch(
            f"{self.base_url}/conversations.list?limit=50&types=public_channel",
            headers,
        )
        if status != 200:
            return ConnectorCallResult(
                capability_id="slack.channels.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        ok = data.get("ok", False)
        return ConnectorCallResult(
            capability_id="slack.channels.list",
            ok=ok,
            result=[
                {
                    "id": c.get("id"),
                    "name": c.get("name"),
                    "is_channel": c.get("is_channel"),
                    "is_member": c.get("is_member"),
                }
                for c in data.get("channels", [])
            ],
            error=None if ok else data.get("error"),
        )

    def _chat_post_message(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        channel = params.get("channel", "")
        text = params.get("text", "")
        if not channel or not text:
            return ConnectorCallResult(
                capability_id="slack.chat.postMessage",
                ok=False,
                error="channel and text are required",
            )
        body = json.dumps({"channel": channel, "text": text}).encode("utf-8")
        headers = dict(headers or {})
        headers["Content-Type"] = "application/json; charset=utf-8"

        status, resp_body = self._fetch(
            f"{self.base_url}/chat.postMessage",
            headers,
        )
        if status != 200:
            return ConnectorCallResult(
                capability_id="slack.chat.postMessage",
                ok=False,
                error=f"HTTP {status}: {resp_body}",
            )
        try:
            data = json.loads(resp_body)
        except Exception:
            data = {}
        ok = data.get("ok", False)
        return ConnectorCallResult(
            capability_id="slack.chat.postMessage",
            ok=ok,
            result={
                "channel": data.get("channel"),
                "ts": data.get("ts"),
                "message": data.get("message", {}),
            },
            error=None if ok else data.get("error"),
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"Slack API unreachable: {exc}") from exc


__all__ = ["SlackConnector", "SlackError"]

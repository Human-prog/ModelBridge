"""Trello integration connector (Tier 2).

Connects ModelBridge to the Trello API (boards, lists, cards).
Authentication is via ``credential_ref`` resolving to a Trello API key/token
pair through the credential vault -- raw secrets are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or Trello.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib import request as _urlrequest
from urllib.error import URLError
from urllib.parse import urlencode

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


class TrelloError(ModelBridgeError):
    """Base class for Trello connector errors."""


class TrelloConnector:
    """Trello REST API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "trello-rest",
        base_url: str = "https://api.trello.com/1",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Trello"
        self.connector_type = ConnectorType.REST
        self.base_url = base_url.rstrip("/")
        self.credential_ref = credential_ref
        self._credentials = credential_manager
        self._fetch = fetch or self._default_fetch
        self._key: str | None = None  # resolved lazily, never logged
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
            status, _ = self._fetch(f"{self.base_url}/members/me", self._auth_params())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="Trello API reachable" if status == 200 else f"HTTP {status}",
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
                name="Get member",
                interface="trello.members.get",
                description="Retrieve the authenticated Trello member.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List boards",
                interface="trello.boards.list",
                description="List boards for the authenticated member.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List cards on board",
                interface="trello.cards.list",
                description="List cards on a board by board ID.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        params_with_auth = dict(params)
        params_with_auth.update(self._auth_params() or {})

        if capability_id == "trello.members.get":
            return self._members_get(params_with_auth)
        if capability_id == "trello.boards.list":
            return self._boards_list(params_with_auth)
        if capability_id == "trello.cards.list":
            return self._cards_list(params_with_auth)

        return ConnectorCallResult(
            capability_id=capability_id,
            ok=False,
            error=f"unknown capability {capability_id!r}",
        )

    def shutdown(self) -> None:
        self._key = None
        self._token = None

    # -- internal ----------------------------------------------------------

    def _resolve(self) -> tuple[str | None, str | None]:
        if self._key is not None and self._token is not None:
            return self._key, self._token
        if not self.credential_ref or self._credentials is None:
            return None, None
        try:
            value = self._credentials.get_credential(self.credential_ref)
        except CredentialNotManagedError:
            return None, None
        if not value:
            return None, None
        parts = value.split(":", 1)
        if len(parts) == 2:
            self._key, self._token = parts[0], parts[1]
        else:
            self._key = parts[0]
        return self._key, self._token

    def _auth_params(self) -> dict[str, str] | None:
        key, token = self._resolve()
        if not key or not token:
            return None
        return {"key": key, "token": token}

    def _members_get(self, params: dict[str, Any]) -> ConnectorCallResult:
        import json

        query = urlencode({k: v for k, v in params.items() if k in ("key", "token")})
        status, body = self._fetch(f"{self.base_url}/members/me?{query}", None)
        if status != 200:
            return ConnectorCallResult(
                capability_id="trello.members.get", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="trello.members.get",
            ok=True,
            result={
                "id": data.get("id"),
                "username": data.get("username"),
                "full_name": data.get("fullName"),
                "email": data.get("email"),
            },
        )

    def _boards_list(self, params: dict[str, Any]) -> ConnectorCallResult:
        import json

        query = urlencode({k: v for k, v in params.items() if k in ("key", "token")})
        status, body = self._fetch(f"{self.base_url}/members/me/boards?{query}", None)
        if status != 200:
            return ConnectorCallResult(
                capability_id="trello.boards.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="trello.boards.list",
            ok=True,
            result=[
                {"id": b.get("id"), "name": b.get("name"), "closed": b.get("closed")} for b in data
            ],
        )

    def _cards_list(self, params: dict[str, Any]) -> ConnectorCallResult:
        import json

        board_id = params.get("board_id", "")
        if not board_id:
            return ConnectorCallResult(
                capability_id="trello.cards.list",
                ok=False,
                error="board_id is required",
            )
        query = urlencode({k: v for k, v in params.items() if k in ("key", "token")})
        status, body = self._fetch(f"{self.base_url}/boards/{board_id}/cards?{query}", None)
        if status != 200:
            return ConnectorCallResult(
                capability_id="trello.cards.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="trello.cards.list",
            ok=True,
            result=[
                {"id": c.get("id"), "name": c.get("name"), "list_id": c.get("idList")} for c in data
            ],
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"Trello API unreachable: {exc}") from exc


__all__ = ["TrelloConnector", "TrelloError"]

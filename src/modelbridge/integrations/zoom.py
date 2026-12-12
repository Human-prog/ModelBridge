"""Zoom integration connector (Tier 2).

Connects ModelBridge to the Zoom REST API (users, meetings, recordings).
Authentication is via ``credential_ref`` resolving to a JWT/app access token
through the credential vault -- raw secrets are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or Zoom.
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


class ZoomError(ModelBridgeError):
    """Base class for Zoom connector errors."""


class ZoomConnector:
    """Zoom REST API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "zoom-rest",
        base_url: str = "https://api.zoom.us/v2",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Zoom"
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
            status, _ = self._fetch(f"{self.base_url}/users/me", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="Zoom API reachable" if status == 200 else f"HTTP {status}",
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
                name="Get user",
                interface="zoom.users.get_me",
                description="Retrieve the authenticated Zoom user.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List meetings",
                interface="zoom.meetings.list",
                description="List meetings for the authenticated user.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List recordings",
                interface="zoom.recordings.list",
                description="List cloud recordings for the user.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        token = self._resolve_token()
        headers = self._auth_headers(token)

        if capability_id == "zoom.users.get_me":
            return self._get_me(headers)
        if capability_id == "zoom.meetings.list":
            return self._meetings_list(headers, params)
        if capability_id == "zoom.recordings.list":
            return self._recordings_list(headers, params)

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
        }

    def _get_me(self, headers: dict[str, str] | None) -> ConnectorCallResult:
        import json

        status, body = self._fetch(f"{self.base_url}/users/me", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="zoom.users.get_me", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="zoom.users.get_me",
            ok=True,
            result={
                "id": data.get("id"),
                "first_name": data.get("first_name"),
                "last_name": data.get("last_name"),
                "email": data.get("email"),
            },
        )

    def _meetings_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json
        from urllib.parse import urlencode

        user_id = params.get("user_id", "me")
        query = urlencode({"page_size": params.get("page_size", 30)})
        status, body = self._fetch(f"{self.base_url}/users/{user_id}/meetings?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="zoom.meetings.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="zoom.meetings.list",
            ok=True,
            result=[
                {
                    "id": m.get("id"),
                    "topic": m.get("topic"),
                    "start_time": m.get("start_time"),
                    "type": m.get("type"),
                }
                for m in data.get("meetings", [])
            ],
        )

    def _recordings_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json
        from urllib.parse import urlencode

        user_id = params.get("user_id", "me")
        query = urlencode({"page_size": params.get("page_size", 30)})
        status, body = self._fetch(f"{self.base_url}/users/{user_id}/recordings?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="zoom.recordings.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="zoom.recordings.list",
            ok=True,
            result=[
                {
                    "id": r.get("id"),
                    "topic": r.get("topic"),
                    "start_time": r.get("start_time"),
                    "recording_files": r.get("recording_files", []),
                }
                for r in data.get("meetings", [])
            ],
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"Zoom API unreachable: {exc}") from exc


__all__ = ["ZoomConnector", "ZoomError"]

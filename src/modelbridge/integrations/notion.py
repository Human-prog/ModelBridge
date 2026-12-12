"""Notion integration connector (Tier 1).

Connects ModelBridge to the Notion API (pages, databases, blocks, search).
Authentication is via ``credential_ref`` resolving to a Notion integration
token through the credential vault -- raw tokens are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or Notion.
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


class NotionError(ModelBridgeError):
    """Base class for Notion connector errors."""


class NotionConnector:
    """Notion REST API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "notion-rest",
        base_url: str = "https://api.notion.com/v1",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Notion"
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
                message="Notion API reachable" if status == 200 else f"HTTP {status}",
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
                name="Search pages",
                interface="notion.search",
                description="Search pages and databases the integration has access to.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="Get page",
                interface="notion.pages.get",
                description="Retrieve a single Notion page by ID.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List databases",
                interface="notion.databases.list",
                description="List databases shared with the integration.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        token = self._resolve_token()
        headers = self._auth_headers(token)

        if capability_id == "notion.search":
            return self._search(headers, params)
        if capability_id == "notion.pages.get":
            return self._pages_get(headers, params)
        if capability_id == "notion.databases.list":
            return self._databases_list(headers)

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
            "Notion-Version": "2022-06-28",
            "Content-Type": "application/json",
        }

    def _search(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        query = params.get("query", "")
        body = json.dumps({"query": query} if query else {}).encode("utf-8")
        headers = dict(headers or {})
        headers["Content-Type"] = "application/json"

        status, resp_body = self._fetch(
            f"{self.base_url}/search",
            headers,
        )
        if status != 200:
            return ConnectorCallResult(
                capability_id="notion.search", ok=False, error=f"HTTP {status}: {resp_body}"
            )
        try:
            data = json.loads(resp_body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="notion.search",
            ok=True,
            result=[
                {
                    "id": r.get("id"),
                    "object": r.get("object"),
                    "url": r.get("url"),
                }
                for r in data.get("results", [])
            ],
        )

    def _pages_get(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        page_id = params.get("page_id", "")
        if not page_id:
            return ConnectorCallResult(
                capability_id="notion.pages.get",
                ok=False,
                error="page_id is required",
            )
        status, body = self._fetch(f"{self.base_url}/pages/{page_id}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="notion.pages.get", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="notion.pages.get",
            ok=True,
            result={
                "id": data.get("id"),
                "url": data.get("url"),
                "title": data.get("properties", {}).get("title", {}),
            },
        )

    def _databases_list(self, headers: dict[str, str] | None) -> ConnectorCallResult:
        import json

        status, body = self._fetch(f"{self.base_url}/databases", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="notion.databases.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="notion.databases.list",
            ok=True,
            result=[
                {"id": d.get("id"), "title": d.get("title"), "url": d.get("url")}
                for d in data.get("results", [])
            ],
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"Notion API unreachable: {exc}") from exc


__all__ = ["NotionConnector", "NotionError"]

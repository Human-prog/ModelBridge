"""New Relic integration connector (Tier 4).

Connects ModelBridge to the New Relic NerdGraph and REST APIs (accounts,
entities). Authentication is via ``credential_ref`` resolving to a New Relic
user or license key through the credential vault -- raw secrets are never
stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or New Relic.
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


class NewRelicError(ModelBridgeError):
    """Base class for New Relic connector errors."""


class NewRelicConnector:
    """New Relic REST API v2 connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "newrelic-rest",
        base_url: str = "https://api.newrelic.com/v2",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "New Relic"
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
            status, _ = self._fetch(f"{self.base_url}/accounts.json", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="New Relic API reachable" if status == 200 else f"HTTP {status}",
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
                name="List accounts",
                interface="newrelic.accounts.list",
                description="List New Relic accounts.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List entities",
                interface="newrelic.entities.list",
                description="List monitored entities in an account.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        key = self._resolve_key()
        headers = self._auth_headers(key)

        if capability_id == "newrelic.accounts.list":
            return self._accounts_list(headers, params)
        if capability_id == "newrelic.entities.list":
            return self._entities_list(headers, params)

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
            "X-Api-Key": key,
        }

    def _accounts_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        status, body = self._fetch(f"{self.base_url}/accounts.json", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="newrelic.accounts.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="newrelic.accounts.list",
            ok=True,
            result=[
                {
                    "id": a.get("id"),
                    "name": a.get("name"),
                    "license_key": "[REDACTED]",
                }
                for a in data.get("accounts", [])
            ],
        )

    def _entities_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        query = urlencode({"filter.name": params.get("name", ""), "page": params.get("page", 1)})
        status, body = self._fetch(f"{self.base_url}/entities.json?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="newrelic.entities.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="newrelic.entities.list",
            ok=True,
            result=[
                {
                    "guid": e.get("guid"),
                    "name": e.get("name"),
                    "domain": e.get("domain"),
                    "account_id": e.get("account_id"),
                }
                for e in data.get("entities", [])
            ],
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"New Relic API unreachable: {exc}") from exc


__all__ = ["NewRelicConnector", "NewRelicError"]

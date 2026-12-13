"""Salesforce integration connector (Tier 4).

Connects ModelBridge to the Salesforce REST API (query, object describe).
Authentication is via ``credential_ref`` resolving to a Salesforce access
token through the credential vault -- raw secrets are never stored in this
module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or Salesforce.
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


class SalesforceError(ModelBridgeError):
    """Base class for Salesforce connector errors."""


class SalesforceConnector:
    """Salesforce REST API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "salesforce-rest",
        base_url: str = "https://login.salesforce.com/services/data/v58.0",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Salesforce"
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
            status, _ = self._fetch(f"{self.base_url}/limits", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="Salesforce API reachable" if status == 200 else f"HTTP {status}",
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
                name="Run SOQL query",
                interface="salesforce.query",
                description="Execute a SOQL query against Salesforce objects.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="Describe object",
                interface="salesforce.objects.describe",
                description="Describe metadata for a Salesforce object.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        token = self._resolve_token()
        headers = self._auth_headers(token)

        if capability_id == "salesforce.query":
            return self._query(headers, params)
        if capability_id == "salesforce.objects.describe":
            return self._describe_object(headers, params)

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

    def _query(self, headers: dict[str, str] | None, params: dict[str, Any]) -> ConnectorCallResult:
        import json

        soql = params.get("soql", "")
        query = urlencode({"q": soql})
        status, body = self._fetch(f"{self.base_url}/query?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="salesforce.query", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="salesforce.query",
            ok=True,
            result={
                "total_size": data.get("totalSize"),
                "done": data.get("done"),
                "records": data.get("records", []),
            },
        )

    def _describe_object(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        obj = params.get("object", "")
        status, body = self._fetch(f"{self.base_url}/sobjects/{obj}/describe", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="salesforce.objects.describe",
                ok=False,
                error=f"HTTP {status}: {body}",
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="salesforce.objects.describe",
            ok=True,
            result={
                "name": data.get("name"),
                "label": data.get("label"),
                "fields": data.get("fields", []),
            },
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"Salesforce API unreachable: {exc}") from exc


__all__ = ["SalesforceConnector", "SalesforceError"]

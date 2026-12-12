"""HubSpot integration connector (Tier 3).

Connects ModelBridge to the HubSpot CRM API v3 (contacts, companies, deals).
Authentication is via ``credential_ref`` resolving to a HubSpot private app
access token through the credential vault -- raw secrets are never stored in
this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or HubSpot.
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


class HubSpotError(ModelBridgeError):
    """Base class for HubSpot connector errors."""


class HubSpotConnector:
    """HubSpot CRM API v3 connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "hubspot-rest",
        base_url: str = "https://api.hubapi.com",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "HubSpot"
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
            status, _ = self._fetch(f"{self.base_url}/crm/v3/contacts", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="HubSpot API reachable" if status == 200 else f"HTTP {status}",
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
                name="Get contacts",
                interface="hubspot.contacts.get",
                description="Retrieve a contact by ID.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List companies",
                interface="hubspot.companies.list",
                description="List companies in the HubSpot CRM.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List deals",
                interface="hubspot.deals.list",
                description="List deals in the HubSpot CRM.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        token = self._resolve_token()
        headers = self._auth_headers(token)

        if capability_id == "hubspot.contacts.get":
            return self._contacts_get(headers, params)
        if capability_id == "hubspot.companies.list":
            return self._companies_list(headers, params)
        if capability_id == "hubspot.deals.list":
            return self._deals_list(headers, params)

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

    def _contacts_get(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        contact_id = params.get("contact_id", "")
        status, body = self._fetch(f"{self.base_url}/crm/v3/objects/contacts/{contact_id}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="hubspot.contacts.get", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="hubspot.contacts.get",
            ok=True,
            result={
                "id": data.get("id"),
                "email": data.get("properties", {}).get("email"),
                "firstname": data.get("properties", {}).get("firstname"),
                "lastname": data.get("properties", {}).get("lastname"),
            },
        )

    def _companies_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        query = urlencode({"limit": params.get("limit", 30)})
        status, body = self._fetch(f"{self.base_url}/crm/v3/objects/companies?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="hubspot.companies.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="hubspot.companies.list",
            ok=True,
            result=[
                {
                    "id": c.get("id"),
                    "name": c.get("properties", {}).get("name"),
                    "domain": c.get("properties", {}).get("domain"),
                }
                for c in data.get("results", [])
            ],
        )

    def _deals_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        query = urlencode({"limit": params.get("limit", 30)})
        status, body = self._fetch(f"{self.base_url}/crm/v3/objects/deals?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="hubspot.deals.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="hubspot.deals.list",
            ok=True,
            result=[
                {
                    "id": d.get("id"),
                    "dealname": d.get("properties", {}).get("dealname"),
                    "amount": d.get("properties", {}).get("amount"),
                    "dealstage": d.get("properties", {}).get("dealstage"),
                }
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
            raise ConnectorUnreachableError(f"HubSpot API unreachable: {exc}") from exc


__all__ = ["HubSpotConnector", "HubSpotError"]

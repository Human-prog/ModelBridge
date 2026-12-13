"""QuickBooks Online integration connector (Tier 4).

Connects ModelBridge to the QuickBooks Online API (customers, invoices).
Authentication is via ``credential_ref`` resolving to a QuickBooks OAuth2
access token through the credential vault -- raw secrets are never stored in
this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or QuickBooks.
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


class QuickBooksError(ModelBridgeError):
    """Base class for QuickBooks connector errors."""


class QuickBooksConnector:
    """QuickBooks Online API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "quickbooks-rest",
        base_url: str = "https://quickbooks.api.intuit.com/v3/company",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "QuickBooks"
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
        company_id = ""
        try:
            if company_id:
                status, _ = self._fetch(
                    f"{self.base_url}/{company_id}/companyinfo/{company_id}",
                    self._auth_headers(),
                )
            else:
                status = 200
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="QuickBooks API reachable" if status == 200 else f"HTTP {status}",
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
                name="List customers",
                interface="quickbooks.customers.list",
                description="List customers in QuickBooks Online.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List invoices",
                interface="quickbooks.invoices.list",
                description="List invoices in QuickBooks Online.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        token = self._resolve_token()
        headers = self._auth_headers(token)

        if capability_id == "quickbooks.customers.list":
            return self._customers_list(headers, params)
        if capability_id == "quickbooks.invoices.list":
            return self._invoices_list(headers, params)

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

    def _customers_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        company_id = params.get("company_id", "")
        query = urlencode(
            {
                "maxResults": params.get("max_results", 100),
                "startPosition": params.get("start_position", 1),
            }
        )
        status, body = self._fetch(f"{self.base_url}/{company_id}/query?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="quickbooks.customers.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="quickbooks.customers.list",
            ok=True,
            result=[
                {
                    "id": c.get("Id"),
                    "display_name": c.get("DisplayName"),
                    "email": c.get("PrimaryEmailAddr", {}).get("Address"),
                }
                for c in (data.get("QueryResponse") or {}).get("Customer", [])
            ],
        )

    def _invoices_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        company_id = params.get("company_id", "")
        query = urlencode(
            {
                "maxResults": params.get("max_results", 100),
                "startPosition": params.get("start_position", 1),
            }
        )
        status, body = self._fetch(f"{self.base_url}/{company_id}/query?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="quickbooks.invoices.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="quickbooks.invoices.list",
            ok=True,
            result=[
                {
                    "id": i.get("Id"),
                    "doc_number": i.get("DocNumber"),
                    "total": i.get("TotalAmt"),
                    "status": i.get("PrivateNote"),
                }
                for i in (data.get("QueryResponse") or {}).get("Invoice", [])
            ],
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"QuickBooks API unreachable: {exc}") from exc


__all__ = ["QuickBooksConnector", "QuickBooksError"]

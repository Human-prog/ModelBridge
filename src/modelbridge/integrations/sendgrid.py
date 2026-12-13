"""SendGrid integration connector (Tier 4).

Connects ModelBridge to the SendGrid v3 Marketing API (campaigns, contacts).
Authentication is via ``credential_ref`` resolving to a SendGrid API key
through the credential vault -- raw secrets are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or SendGrid.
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


class SendGridError(ModelBridgeError):
    """Base class for SendGrid connector errors."""


class SendGridConnector:
    """SendGrid v3 API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "sendgrid-rest",
        base_url: str = "https://api.sendgrid.com/v3",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "SendGrid"
        self.connector_type = ConnectorType.REST
        self.base_url = base_url.rstrip("/")
        self.credential_ref = credential_ref
        self._credentials = credential_manager
        self._fetch = fetch or self._default_fetch
        self._api_key: str | None = None  # resolved lazily, never logged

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
            status, _ = self._fetch(f"{self.base_url}/api_keys", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status in (200, 401),
                message="SendGrid API reachable" if status == 200 else f"HTTP {status}",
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
                name="List campaigns",
                interface="sendgrid.campaigns.list",
                description="List SendGrid marketing campaigns.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List contacts",
                interface="sendgrid.marketing.contacts.list",
                description="List marketing contacts in SendGrid.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        key = self._resolve_key()
        headers = self._auth_headers(key)

        if capability_id == "sendgrid.campaigns.list":
            return self._campaigns_list(headers, params)
        if capability_id == "sendgrid.marketing.contacts.list":
            return self._contacts_list(headers, params)

        return ConnectorCallResult(
            capability_id=capability_id,
            ok=False,
            error=f"unknown capability {capability_id!r}",
        )

    def shutdown(self) -> None:
        self._api_key = None

    # -- internal ----------------------------------------------------------

    def _resolve_key(self) -> str | None:
        if not self.credential_ref:
            return None
        if self._api_key is not None:
            return self._api_key
        if self._credentials is None:
            return None
        try:
            self._api_key = self._credentials.get_credential(self.credential_ref)
        except CredentialNotManagedError:
            return None
        return self._api_key

    def _auth_headers(self, key: str | None = None) -> dict[str, str] | None:
        if key is None:
            key = self._resolve_key()
        if not key:
            return None
        return {
            "Authorization": f"Bearer {key}",
        }

    def _campaigns_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        query = urlencode({"limit": params.get("limit", 30), "offset": params.get("offset", 0)})
        status, body = self._fetch(f"{self.base_url}/marketing/campaigns?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="sendgrid.campaigns.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="sendgrid.campaigns.list",
            ok=True,
            result=[
                {
                    "id": c.get("id"),
                    "name": c.get("name"),
                    "subject": c.get("subject"),
                    "status": c.get("status"),
                }
                for c in data.get("campaigns", [])
            ],
        )

    def _contacts_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        query = urlencode(
            {"page_size": params.get("page_size", 100), "page": params.get("page", 1)}
        )
        status, body = self._fetch(f"{self.base_url}/marketing/contacts?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="sendgrid.marketing.contacts.list",
                ok=False,
                error=f"HTTP {status}: {body}",
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="sendgrid.marketing.contacts.list",
            ok=True,
            result=[
                {
                    "id": c.get("id"),
                    "email": c.get("email"),
                    "first_name": c.get("first_name"),
                    "last_name": c.get("last_name"),
                }
                for c in data.get("result", [])
            ],
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"SendGrid API unreachable: {exc}") from exc


__all__ = ["SendGridConnector", "SendGridError"]

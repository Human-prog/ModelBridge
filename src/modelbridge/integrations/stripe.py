"""Stripe integration connector (Tier 1).

Connects ModelBridge to the Stripe API (customers, charges, invoices, products).
Authentication is via ``credential_ref`` resolving to a Stripe secret key
through the credential vault -- raw keys are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or Stripe.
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


class StripeError(ModelBridgeError):
    """Base class for Stripe connector errors."""


class StripeConnector:
    """Stripe REST API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "stripe-rest",
        base_url: str = "https://api.stripe.com/v1",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Stripe"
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
            status, _ = self._fetch(f"{self.base_url}/account", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="Stripe API reachable" if status == 200 else f"HTTP {status}",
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
                interface="stripe.customers.list",
                description="List Stripe customers.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="Get customer",
                interface="stripe.customers.get",
                description="Retrieve a single Stripe customer by ID.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="Create customer",
                interface="stripe.customers.create",
                description="Create a new Stripe customer.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        key = self._resolve_key()
        headers = self._auth_headers(key)

        if capability_id == "stripe.customers.list":
            return self._customers_list(headers)
        if capability_id == "stripe.customers.get":
            return self._customers_get(headers, params)
        if capability_id == "stripe.customers.create":
            return self._customers_create(headers, params)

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
        import base64

        encoded = base64.b64encode(key.encode("utf-8")).decode("ascii")
        return {
            "Authorization": f"Basic {encoded}",
            "Content-Type": "application/x-www-form-urlencoded",
        }

    def _customers_list(self, headers: dict[str, str] | None) -> ConnectorCallResult:
        import json

        status, body = self._fetch(f"{self.base_url}/customers?limit=10", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="stripe.customers.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="stripe.customers.list",
            ok=True,
            result=[
                {
                    "id": c.get("id"),
                    "email": c.get("email"),
                    "name": c.get("name"),
                    "created": c.get("created"),
                }
                for c in data.get("data", [])
            ],
        )

    def _customers_get(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        customer_id = params.get("customer_id", "")
        if not customer_id:
            return ConnectorCallResult(
                capability_id="stripe.customers.get",
                ok=False,
                error="customer_id is required",
            )
        status, body = self._fetch(f"{self.base_url}/customers/{customer_id}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="stripe.customers.get", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="stripe.customers.get",
            ok=True,
            result={
                "id": data.get("id"),
                "email": data.get("email"),
                "name": data.get("name"),
                "created": data.get("created"),
            },
        )

    def _customers_create(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json
        from urllib.parse import urlencode

        email = params.get("email", "")
        name = params.get("name", "")
        if not email:
            return ConnectorCallResult(
                capability_id="stripe.customers.create",
                ok=False,
                error="email is required",
            )
        body = urlencode({"email": email, "name": name}).encode("utf-8")
        headers = dict(headers or {})
        headers["Content-Type"] = "application/x-www-form-urlencoded"

        status, resp_body = self._fetch(
            f"{self.base_url}/customers",
            headers,
        )
        if status != 200:
            return ConnectorCallResult(
                capability_id="stripe.customers.create",
                ok=False,
                error=f"HTTP {status}: {resp_body}",
            )
        try:
            data = json.loads(resp_body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="stripe.customers.create",
            ok=True,
            result={
                "id": data.get("id"),
                "email": data.get("email"),
                "name": data.get("name"),
            },
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"Stripe API unreachable: {exc}") from exc


__all__ = ["StripeConnector", "StripeError"]

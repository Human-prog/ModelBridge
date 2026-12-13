"""Shopify integration connector (Tier 2).

Connects ModelBridge to the Shopify Admin REST API (products, orders, customers).
Authentication is via ``credential_ref`` resolving to a Shopify access token
through the credential vault -- raw tokens are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or Shopify.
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


class ShopifyError(ModelBridgeError):
    """Base class for Shopify connector errors."""


class ShopifyConnector:
    """Shopify Admin REST API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "shopify-rest",
        shop_domain: str | None = None,
        api_version: str = "2024-01",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Shopify"
        self.connector_type = ConnectorType.REST
        self.shop_domain = shop_domain or ""
        self.api_version = api_version
        self.base_url = f"https://{shop_domain}/admin/api/{api_version}" if shop_domain else ""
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
        if not self.base_url:
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=False,
                message="shop_domain is required",
            )
        try:
            status, _ = self._fetch(f"{self.base_url}/shop.json", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="Shopify API reachable" if status == 200 else f"HTTP {status}",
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
                name="Get shop",
                interface="shopify.shop.get",
                description="Retrieve shop information.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List products",
                interface="shopify.products.list",
                description="List products in the shop.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List orders",
                interface="shopify.orders.list",
                description="List orders in the shop.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        token = self._resolve_token()
        headers = self._auth_headers(token)

        if capability_id == "shopify.shop.get":
            return self._shop_get(headers)
        if capability_id == "shopify.products.list":
            return self._products_list(headers, params)
        if capability_id == "shopify.orders.list":
            return self._orders_list(headers, params)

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
            "X-Shopify-Access-Token": token,
        }

    def _shop_get(self, headers: dict[str, str] | None) -> ConnectorCallResult:
        import json

        status, body = self._fetch(f"{self.base_url}/shop.json", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="shopify.shop.get", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        shop = data.get("shop", {})
        return ConnectorCallResult(
            capability_id="shopify.shop.get",
            ok=True,
            result={
                "name": shop.get("name"),
                "domain": shop.get("domain"),
                "email": shop.get("email"),
                "currency": shop.get("currency"),
            },
        )

    def _products_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json
        from urllib.parse import urlencode

        query = urlencode({"limit": params.get("limit", 50)})
        status, body = self._fetch(f"{self.base_url}/products.json?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="shopify.products.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="shopify.products.list",
            ok=True,
            result=[
                {
                    "id": p.get("id"),
                    "title": p.get("title"),
                    "status": p.get("status"),
                    "vendor": p.get("vendor"),
                }
                for p in data.get("products", [])
            ],
        )

    def _orders_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json
        from urllib.parse import urlencode

        query = urlencode({"limit": params.get("limit", 50)})
        status, body = self._fetch(f"{self.base_url}/orders.json?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="shopify.orders.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="shopify.orders.list",
            ok=True,
            result=[
                {
                    "id": o.get("id"),
                    "order_number": o.get("order_number"),
                    "financial_status": o.get("financial_status"),
                    "total_price": o.get("total_price"),
                }
                for o in data.get("orders", [])
            ],
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"Shopify API unreachable: {exc}") from exc


__all__ = ["ShopifyConnector", "ShopifyError"]

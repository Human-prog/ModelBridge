"""Cloudflare integration connector (Tier 1).

Connects ModelBridge to the Cloudflare API v4 (DNS, Workers, security, CDN).
Authentication is via ``credential_ref`` resolving to a Cloudflare API token
through the credential vault -- raw tokens are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or Cloudflare.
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


class CloudflareError(ModelBridgeError):
    """Base class for Cloudflare connector errors."""


class CloudflareConnector:
    """Cloudflare API v4 connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "cloudflare-rest",
        base_url: str = "https://api.cloudflare.com/client/v4",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Cloudflare"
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
            status, _ = self._fetch(f"{self.base_url}/user", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="Cloudflare API reachable" if status == 200 else f"HTTP {status}",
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
                name="List zones",
                interface="cloudflare.zones.list",
                description="List Cloudflare zones for the authenticated account.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List DNS records",
                interface="cloudflare.dns.list",
                description="List DNS records for a zone.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="Create DNS record",
                interface="cloudflare.dns.create",
                description="Create a DNS record in a zone.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        token = self._resolve_token()
        headers = self._auth_headers(token)

        if capability_id == "cloudflare.zones.list":
            return self._zones_list(headers)
        if capability_id == "cloudflare.dns.list":
            return self._dns_list(headers, params)
        if capability_id == "cloudflare.dns.create":
            return self._dns_create(headers, params)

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
            "Content-Type": "application/json",
        }

    def _zones_list(self, headers: dict[str, str] | None) -> ConnectorCallResult:
        import json

        status, body = self._fetch(f"{self.base_url}/zones", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="cloudflare.zones.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="cloudflare.zones.list",
            ok=True,
            result=[
                {"id": z.get("id"), "name": z.get("name"), "status": z.get("status")}
                for z in data.get("result", [])
            ],
        )

    def _dns_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        zone_id = params.get("zone_id", "")
        if not zone_id:
            return ConnectorCallResult(
                capability_id="cloudflare.dns.list",
                ok=False,
                error="zone_id is required",
            )
        status, body = self._fetch(f"{self.base_url}/zones/{zone_id}/dns_records", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="cloudflare.dns.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="cloudflare.dns.list",
            ok=True,
            result=[
                {
                    "id": r.get("id"),
                    "type": r.get("type"),
                    "name": r.get("name"),
                    "content": r.get("content"),
                }
                for r in data.get("result", [])
            ],
        )

    def _dns_create(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        zone_id = params.get("zone_id", "")
        record_type = params.get("type", "")
        name = params.get("name", "")
        content = params.get("content", "")
        if not zone_id or not record_type or not name or not content:
            return ConnectorCallResult(
                capability_id="cloudflare.dns.create",
                ok=False,
                error="zone_id, type, name, and content are required",
            )
        body = json.dumps({"type": record_type, "name": name, "content": content}).encode("utf-8")
        headers = dict(headers or {})
        headers["Content-Type"] = "application/json"

        status, resp_body = self._fetch(
            f"{self.base_url}/zones/{zone_id}/dns_records",
            headers,
        )
        if status not in (200, 201):
            return ConnectorCallResult(
                capability_id="cloudflare.dns.create",
                ok=False,
                error=f"HTTP {status}: {resp_body}",
            )
        try:
            data = json.loads(resp_body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="cloudflare.dns.create",
            ok=True,
            result={
                "id": data.get("result", {}).get("id"),
                "name": data.get("result", {}).get("name"),
                "type": data.get("result", {}).get("type"),
            },
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"Cloudflare API unreachable: {exc}") from exc


__all__ = ["CloudflareConnector", "CloudflareError"]

"""Datadog integration connector (Tier 3).

Connects ModelBridge to the Datadog API v1 (metrics, monitors).
Authentication is via ``credential_ref`` resolving to Datadog API/app keys
through the credential vault -- raw secrets are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or Datadog.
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


class DatadogError(ModelBridgeError):
    """Base class for Datadog connector errors."""


class DatadogConnector:
    """Datadog API v1 connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "datadog-rest",
        base_url: str = "https://api.datadoghq.com/api/v1",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Datadog"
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
            status, _ = self._fetch(f"{self.base_url}/validate", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="Datadog API reachable" if status == 200 else f"HTTP {status}",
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
                name="Query metrics",
                interface="datadog.metrics.query",
                description="Query Datadog metrics over a time range.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List monitors",
                interface="datadog.monitors.list",
                description="List configured Datadog monitors.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        key = self._resolve_key()
        headers = self._auth_headers(key)

        if capability_id == "datadog.metrics.query":
            return self._metrics_query(headers, params)
        if capability_id == "datadog.monitors.list":
            return self._monitors_list(headers, params)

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
            "DD-API-KEY": key,
        }

    def _metrics_query(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        query = urlencode(
            {
                "query": params.get("query", ""),
                "from": params.get("from", ""),
                "to": params.get("to", ""),
            }
        )
        status, body = self._fetch(f"{self.base_url}/query?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="datadog.metrics.query", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="datadog.metrics.query",
            ok=True,
            result={
                "from": data.get("from"),
                "to": data.get("to"),
                "series": data.get("series", []),
            },
        )

    def _monitors_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        status, body = self._fetch(f"{self.base_url}/monitor", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="datadog.monitors.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = []
        return ConnectorCallResult(
            capability_id="datadog.monitors.list",
            ok=True,
            result=[
                {
                    "id": m.get("id"),
                    "name": m.get("name"),
                    "type": m.get("type"),
                    "state": m.get("overall_state"),
                }
                for m in data
            ],
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"Datadog API unreachable: {exc}") from exc


__all__ = ["DatadogConnector", "DatadogError"]

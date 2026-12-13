"""Mixpanel integration connector (Tier 4).

Connects ModelBridge to the Mixpanel Data Export API (events, funnels,
insights). Authentication is via ``credential_ref`` resolving to a Mixpanel
service account token through the credential vault -- raw secrets are never
stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or Mixpanel.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any
from urllib import parse as _urlparse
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

_LOGGER = logging.getLogger(__name__)


class MixpanelError(ModelBridgeError):
    """Base class for Mixpanel connector errors."""


class MixpanelConnector:
    """Mixpanel Data Export API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "mixpanel-rest",
        base_url: str = "https://data.mixpanel.com/api/2.0",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Mixpanel"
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
            status, _ = self._fetch(f"{self.base_url}/export/", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status in (200, 401),
                message="Mixpanel API reachable" if status == 200 else f"HTTP {status}",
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
                name="Export events",
                interface="mixpanel.events.export",
                description="Export raw events from Mixpanel.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="Run funnel",
                interface="mixpanel.funnels.query",
                description="Run a Mixpanel funnel query.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        token = self._resolve_token()
        headers = self._auth_headers(token)

        if capability_id == "mixpanel.events.export":
            return self._events_export(headers, params)
        if capability_id == "mixpanel.funnels.query":
            return self._funnels_query(headers, params)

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
            "Authorization": f"Basic {token}",
        }

    def _events_export(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        query = _urlparse.urlencode(
            {
                "from_date": params.get("from_date", ""),
                "to_date": params.get("to_date", ""),
            }
        )
        status, body = self._fetch(f"{self.base_url}/export/?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="mixpanel.events.export", ok=False, error=f"HTTP {status}: {body}"
            )
        events = []
        for line in body.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except Exception:
                _LOGGER.warning("Skipping malformed event line", exc_info=True)
                continue
        return ConnectorCallResult(
            capability_id="mixpanel.events.export",
            ok=True,
            result={"events": events, "count": len(events)},
        )

    def _funnels_query(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        funnel_id = params.get("funnel_id", "")
        query = _urlparse.urlencode(
            {
                "funnel_id": funnel_id,
                "from_date": params.get("from_date", ""),
                "to_date": params.get("to_date", ""),
            }
        )
        status, body = self._fetch(f"{self.base_url}/funnels?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="mixpanel.funnels.query", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="mixpanel.funnels.query",
            ok=True,
            result=data,
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"Mixpanel API unreachable: {exc}") from exc


__all__ = ["MixpanelConnector", "MixpanelError"]

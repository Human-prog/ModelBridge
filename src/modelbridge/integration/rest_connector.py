"""REST connector (Phase 3).

Connects ModelBridge to REST/JSON APIs using only the standard library
(``urllib.request``).  Type: ``ConnectorType.REST``.

Capabilities are declared at construction time; each declared endpoint
becomes a ``ConnectorCapability`` with interface ``rest.<method>.<path>``
(for example ``rest.GET./users``).  The connector never stores raw secrets:
credentials are referenced by ``credential_ref`` and resolved by the caller.

Invoke supports:
  * ``method``/``path`` (from the capability metadata, overridable via params)
  * ``body`` or ``json`` for request payloads
  * extra query parameters passed as top-level params (except reserved keys
    ``body``, ``json``, ``headers``, ``method``, ``path``)
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from modelbridge.contracts.connector_v1 import (
    AuthScheme,
    CapabilityState,
    ConnectorCallResult,
    ConnectorCapability,
    ConnectorDescriptor,
    ConnectorHealth,
    ConnectorType,
)
from modelbridge.core.errors import ConnectorError
from modelbridge.integration.connectors import ConnectorAdapter


class RESTConnectorError(ConnectorError):
    """REST connector-specific errors."""


class RESTConnectorUnreachableError(ConnectorError):
    """The REST endpoint could not be reached."""


class RESTConnector(ConnectorAdapter):
    """Connector adapter for REST/JSON APIs.

    Spawns no subprocess.  All I/O goes through ``urllib.request`` with
    configurable timeouts.  Health checks perform a GET against the base URL
    and report reachability as contract data.
    """

    connector_type: ConnectorType = ConnectorType.REST
    _RESERVED_PARAMS = frozenset({"body", "json", "headers", "method", "path"})

    def __init__(
        self,
        connector_id: str,
        base_url: str,
        *,
        display_name: str | None = None,
        auth_scheme: AuthScheme = AuthScheme.NONE,
        credential_ref: str | None = None,
        capabilities: list[ConnectorCapability] | None = None,
        timeout: float = 10.0,
        headers: dict[str, str] | None = None,
    ) -> None:
        self._connector_id = connector_id
        self._base_url = base_url.rstrip("/")
        parsed = urllib.parse.urlparse(self._base_url)
        if parsed.scheme not in ("http", "https"):
            raise ValueError(
                f"REST connector base_url must use http or https scheme, got: {parsed.scheme!r}"
            )
        if not parsed.netloc:
            raise ValueError(
                f"REST connector base_url must include a host, got: {base_url!r}"
            )
        self._display_name = display_name or connector_id
        self._auth_scheme = auth_scheme
        self._credential_ref = credential_ref
        self._capabilities = list(capabilities or [])
        self._timeout = timeout
        self._headers = dict(headers or {})
        self._descriptor: ConnectorDescriptor | None = None

    @property
    def connector_id(self) -> str:
        return self._connector_id

    @property
    def display_name(self) -> str:
        return self._display_name

    def discover(self) -> ConnectorDescriptor:
        if self._descriptor is None:
            self._descriptor = ConnectorDescriptor(
                id=self._connector_id,
                name=self._display_name,
                type=self.connector_type,
                version="1.0.0",
                state=CapabilityState.UNKNOWN,
                capabilities=list(self._capabilities),
                auth_scheme=self._auth_scheme,
                base_url=self._base_url,
                credential_ref=self._credential_ref,
                metadata={"timeout": self._timeout},
            )
        return self._descriptor

    def health_check(self) -> ConnectorHealth:
        import time

        start = time.perf_counter()
        try:
            req = urllib.request.Request(
                self._base_url, method="GET", headers=self._headers
            )
            with urllib.request.urlopen(req, timeout=min(self._timeout, 5.0)) as resp:  # nosec: base_url scheme validated as http/https at construction
                latency_ms = (time.perf_counter() - start) * 1000
                return ConnectorHealth(
                    connector_id=self._connector_id,
                    reachable=True,
                    latency_ms=latency_ms,
                    message=f"REST endpoint reachable (HTTP {resp.status})",
                )
        except Exception as exc:  # noqa: BLE001
            latency_ms = (time.perf_counter() - start) * 1000
            return ConnectorHealth(
                connector_id=self._connector_id,
                reachable=False,
                latency_ms=latency_ms,
                message=f"REST endpoint unreachable: {exc}",
            )

    def list_capabilities(self) -> list[ConnectorCapability]:
        return list(self._capabilities)

    def invoke(self, capability_id: str, params: dict[str, object]) -> ConnectorCallResult:
        import time
        from urllib.parse import urlencode

        start = time.perf_counter()
        cap = self._find_capability(capability_id)
        if cap is None:
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=f"Unknown capability: {capability_id}",
            )

        method = str(params.get("method", cap.metadata.get("method", "GET")))
        path = str(params.get("path", cap.metadata.get("path", "/")))
        url = self._base_url + path

        query_params = {
            k: v for k, v in params.items() if k not in self._RESERVED_PARAMS
        }
        if query_params:
            url += "?" + urlencode(query_params)

        body = None
        if "body" in params:
            body = json.dumps(params["body"]).encode("utf-8")
        elif "json" in params:
            body = json.dumps(params["json"]).encode("utf-8")

        req_headers = dict(self._headers)
        if body is not None:
            req_headers["Content-Type"] = "application/json"

        try:
            req = urllib.request.Request(
                url, data=body, method=method, headers=req_headers
            )
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:  # nosec: base_url scheme validated as http/https at construction
                raw = resp.read()
                latency_ms = (time.perf_counter() - start) * 1000
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                except Exception:
                    parsed = raw.decode("utf-8", errors="replace")
                return ConnectorCallResult(
                    capability_id=capability_id,
                    ok=True,
                    result={"status": resp.status, "body": parsed},
                    latency_ms=latency_ms,
                )
        except urllib.error.HTTPError as exc:
            latency_ms = (time.perf_counter() - start) * 1000
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=f"HTTP {exc.code}: {exc.reason}",
                latency_ms=latency_ms,
            )
        except Exception as exc:  # noqa: BLE001
            latency_ms = (time.perf_counter() - start) * 1000
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=str(exc),
                latency_ms=latency_ms,
            )

    def shutdown(self) -> None:
        """REST connector holds no persistent resources."""

    def _find_capability(self, capability_id: str) -> ConnectorCapability | None:
        for cap in self._capabilities:
            if cap.id == capability_id:
                return cap
        return None

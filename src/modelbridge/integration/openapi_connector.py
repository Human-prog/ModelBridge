"""OpenAPI connector (Phase 4).

Connects ModelBridge to services described by an OpenAPI (Swagger) spec using
only the standard library (``urllib.request``).  Type:
``ConnectorType.OPENAPI``.

Each operation in the spec becomes a ``ConnectorCapability`` with interface
``openapi.<method>.<path>`` (for example ``openapi.GET./pets``).  The
connector never stores raw secrets: credentials are referenced by
``credential_ref`` and resolved by the caller.

Invoke supports:
  * ``operationId`` — select an operation by its OpenAPI operationId
  * ``method``/``path`` — select an operation by HTTP method + path
  * ``query`` (dict) — query parameters
  * ``body`` / ``json`` — request payload
  * ``headers`` (dict) — extra request headers
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, cast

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

_MAX_RESPONSE_BYTES = 10 * 1024 * 1024


def _read_bounded(response: Any) -> bytes:
    """Read a response without allowing an endpoint to exhaust memory."""
    raw = response.read(_MAX_RESPONSE_BYTES + 1)
    if len(raw) > _MAX_RESPONSE_BYTES:
        raise OpenAPIConnectorError("OpenAPI response exceeds the 10 MiB limit")
    return cast(bytes, raw)


class OpenAPIConnectorError(ConnectorError):
    """OpenAPI connector-specific errors."""


class OpenAPIConnectorUnreachableError(ConnectorError):
    """The OpenAPI endpoint could not be reached."""


class OpenAPIConnector(ConnectorAdapter):
    """Connector adapter for OpenAPI-spec-driven services.

    Parses an OpenAPI spec (dict or JSON file path) and advertises each
    operation as a capability.  All I/O goes through ``urllib.request`` with
    configurable timeouts.  Health checks GET the base URL (or the first
    server URL from the spec) and report reachability as contract data.
    """

    connector_type: ConnectorType = ConnectorType.OPENAPI

    def __init__(
        self,
        connector_id: str,
        spec: dict[str, Any] | str,
        *,
        base_url: str | None = None,
        credential_ref: str | None = None,
        auth_scheme: AuthScheme = AuthScheme.NONE,
        timeout: float = 10.0,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = f"OpenAPI Connector ({connector_id})"
        self._spec = self._load_spec(spec)
        self._base_url = base_url or self._spec_base_url()
        self._credential_ref = credential_ref
        self._auth_scheme = auth_scheme
        self._timeout = timeout
        self._capabilities: list[ConnectorCapability] = []
        self._descriptor: ConnectorDescriptor | None = None

    # -- ConnectorAdapter --------------------------------------------------

    def discover(self) -> ConnectorDescriptor:
        """Return the OpenAPI connector identity card."""
        capabilities = self._build_capabilities()
        self._capabilities = capabilities
        self._descriptor = ConnectorDescriptor(
            id=self.connector_id,
            name=self.display_name,
            type=self.connector_type,
            auth_scheme=self._auth_scheme,
            base_url=self._base_url,
            credential_ref=self._credential_ref,
            capabilities=capabilities,
            state=CapabilityState.SUPPORTED if capabilities else CapabilityState.PARTIAL,
            metadata={
                "spec_title": self._spec.get("info", {}).get("title", ""),
                "spec_version": self._spec.get("info", {}).get("version", ""),
                "operation_count": len(capabilities),
            },
        )
        return self._descriptor

    def health_check(self) -> ConnectorHealth:
        """Probe OpenAPI service reachability via base URL or spec server."""
        import time

        start = time.perf_counter()
        try:
            self._request("GET", self._base_url or "/", {}, None, {})
            latency_ms = (time.perf_counter() - start) * 1000
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=True,
                latency_ms=latency_ms,
                message="OpenAPI service is reachable",
            )
        except Exception as exc:
            latency_ms = (time.perf_counter() - start) * 1000
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=False,
                latency_ms=latency_ms,
                message=f"OpenAPI service unreachable: {exc}",
            )

    def list_capabilities(self) -> list[ConnectorCapability]:
        """Return advertised OpenAPI operation capabilities."""
        return list(self._capabilities)

    def invoke(
        self,
        capability_id: str,
        params: dict[str, object],
    ) -> ConnectorCallResult:
        """Invoke an OpenAPI operation.

        ``capability_id`` must match ``openapi.<method>.<path>`` (e.g.
        ``openapi.GET./pets``).  ``params`` accepts ``operationId``,
        ``method``, ``path``, ``query`` (dict), ``body``/``json``, and
        ``headers`` (dict).
        """
        import time

        method, path = self._resolve_operation(capability_id, params)
        if method is None:
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=f"Unknown capability interface: {capability_id}",
            )
        if path is None:
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=f"Unknown capability interface: {capability_id}",
            )

        query: dict[str, object] = params.get("query") or {}  # type: ignore[assignment]
        body = params.get("body") or params.get("json")
        headers: dict[str, object] = params.get("headers") or {}  # type: ignore[assignment]

        start = time.perf_counter()
        try:
            result = self._request(method, path, query, body, dict(headers))
            latency_ms = (time.perf_counter() - start) * 1000
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=True,
                result=result,
                latency_ms=latency_ms,
            )
        except Exception as exc:
            latency_ms = (time.perf_counter() - start) * 1000
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=str(exc),
                latency_ms=latency_ms,
            )

    def shutdown(self) -> None:
        """Release any resources held by the connector."""
        self._capabilities = []
        self._descriptor = None

    # -- internal ----------------------------------------------------------

    @staticmethod
    def _load_spec(spec: dict[str, Any] | str) -> dict[str, Any]:
        if isinstance(spec, dict):
            return spec
        # Treat as a JSON file path.

        with open(spec, encoding="utf-8") as handle:
            return cast(dict[str, Any], json.load(handle))

    def _spec_base_url(self) -> str | None:
        servers = self._spec.get("servers", [])
        if servers:
            return cast(str | None, servers[0].get("url"))
        return None

    def _build_capabilities(self) -> list[ConnectorCapability]:
        paths = self._spec.get("paths", {}) or {}
        capabilities: list[ConnectorCapability] = []
        for path, item in paths.items():
            if not isinstance(item, dict):
                continue
            for http_method in (
                "get",
                "put",
                "post",
                "delete",
                "options",
                "head",
                "patch",
                "trace",
            ):
                operation = item.get(http_method)
                if not isinstance(operation, dict):
                    continue
                op_id = operation.get("operationId") or f"{http_method.upper()}{path}"
                capabilities.append(
                    ConnectorCapability.create(
                        name=operation.get("summary") or op_id,
                        interface=f"openapi.{http_method.upper()}.{path}",
                        description=operation.get("description") or "",
                        input_schema={
                            "type": "object",
                            "properties": {
                                "operationId": {"type": "string"},
                                "method": {"type": "string"},
                                "path": {"type": "string"},
                                "query": {"type": "object"},
                                "body": {},
                                "json": {},
                                "headers": {"type": "object"},
                            },
                            "additionalProperties": False,
                        },
                        state=CapabilityState.SUPPORTED,
                        metadata={
                            "operationId": op_id,
                            "method": http_method.upper(),
                            "path": path,
                        },
                    )
                )
        return capabilities

    def _resolve_operation(
        self,
        capability_id: str,
        params: dict[str, object],
    ) -> tuple[str | None, str | None]:
        # Prefer explicit operationId if provided.
        op_id = params.get("operationId")
        if op_id and isinstance(op_id, str):
            method, path = self._find_by_operation_id(op_id)
            if method is not None:
                return method, path

        # Match by interface name: openapi.<METHOD>.<path>
        prefix = "openapi."
        if capability_id.startswith(prefix):
            remainder = capability_id[len(prefix) :]
            # Split off the method (everything before the last leading slash segment).
            # Paths can contain slashes, so method is the first segment.
            segments = remainder.split("/", 1)
            if len(segments) == 2:
                method, path = segments
                return method.upper(), path

        return None, None

    def _find_by_operation_id(self, op_id: str) -> tuple[str | None, str | None]:
        paths = self._spec.get("paths", {}) or {}
        for path, item in paths.items():
            if not isinstance(item, dict):
                continue
            for http_method in (
                "get",
                "put",
                "post",
                "delete",
                "options",
                "head",
                "patch",
                "trace",
            ):
                operation = item.get(http_method)
                if isinstance(operation, dict) and operation.get("operationId") == op_id:
                    return http_method.upper(), path
        return None, None

    def _request(
        self,
        method: str,
        path: str,
        query: dict[str, object],
        body: Any,
        headers: dict[str, object],
    ) -> Any:
        base = self._base_url or ""
        url_path = path if path.startswith("/") else "/" + path
        url = base.rstrip("/") + url_path
        if query:
            url += "?" + urllib.parse.urlencode({str(k): str(v) for k, v in query.items()})

        data: bytes | None = None
        if body is not None:
            if isinstance(body, str | bytes):
                data = body.encode("utf-8") if isinstance(body, str) else body
            else:
                data = json.dumps(body).encode("utf-8")

        _validate_url_scheme(url)
        request = urllib.request.Request(
            url,
            data=data,
            headers={
                "Accept": "application/json",
                **{str(k): str(v) for k, v in headers.items()},
            },
            method=method,
        )
        try:
            with urllib.request.urlopen(  # nosec
                request, timeout=self._timeout
            ) as response:
                raw = _read_bounded(response)
        except urllib.error.HTTPError as exc:
            raise OpenAPIConnectorError(
                f"OpenAPI endpoint returned HTTP {exc.code}: {exc.reason}"
            ) from exc
        except urllib.error.URLError as exc:
            raise OpenAPIConnectorUnreachableError(f"OpenAPI endpoint unreachable: {exc}") from exc
        try:
            return json.loads(raw.decode("utf-8")) if raw else None
        except json.JSONDecodeError:
            return raw.decode("utf-8", errors="replace")


def _validate_url_scheme(url: str) -> None:
    """Reject URLs with non-http(s) schemes to prevent SSRF."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme: {parsed.scheme!r}")


__all__ = [
    "OpenAPIConnector",
    "OpenAPIConnectorError",
    "OpenAPIConnectorUnreachableError",
]

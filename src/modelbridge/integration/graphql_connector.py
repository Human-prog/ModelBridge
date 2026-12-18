"""GraphQL connector (Phase 4).

Connects ModelBridge to GraphQL endpoints using only the standard library
(``urllib.request``).  Type: ``ConnectorType.GRAPHQL``.

The connector advertises a single ``graphql.query`` capability that accepts a
GraphQL document and optional variables.  It never stores raw secrets:
credentials are referenced by ``credential_ref`` and resolved by the caller.

Invoke supports:
  * ``query`` (GraphQL document string) — required
  * ``variables`` (dict) — optional GraphQL variable values
  * ``operation_name`` (str) — optional named operation to execute
  * ``headers`` (dict) — extra request headers
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, cast
from urllib.parse import urlsplit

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
        raise GraphQLConnectorError("GraphQL response exceeds the 10 MiB limit")
    return cast(bytes, raw)


_INTROSPECTION_QUERY = """
query IntrospectionQuery {
  __schema {
    queryType { name }
    mutationType { name }
    subscriptionType { name }
    types { name kind }
  }
}
"""


class GraphQLConnectorError(ConnectorError):
    """GraphQL connector-specific errors."""


class GraphQLConnectorUnreachableError(ConnectorError):
    """The GraphQL endpoint could not be reached."""


class GraphQLConnector(ConnectorAdapter):
    """Connector adapter for GraphQL endpoints.

    All I/O goes through ``urllib.request`` with configurable timeouts.
    Health checks run an introspection query and report reachability as
    contract data.
    """

    connector_type: ConnectorType = ConnectorType.GRAPHQL

    def __init__(
        self,
        connector_id: str,
        endpoint_url: str,
        *,
        credential_ref: str | None = None,
        auth_scheme: AuthScheme = AuthScheme.NONE,
        timeout: float = 10.0,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = f"GraphQL Connector ({connector_id})"
        self._endpoint_url = endpoint_url
        self._credential_ref = credential_ref
        self._auth_scheme = auth_scheme
        self._timeout = timeout
        self._capabilities: list[ConnectorCapability] = []
        self._descriptor: ConnectorDescriptor | None = None

    # -- ConnectorAdapter --------------------------------------------------

    def discover(self) -> ConnectorDescriptor:
        """Return the GraphQL connector identity card."""
        capabilities = [
            ConnectorCapability.create(
                name="GraphQL Query",
                interface="graphql.query",
                description="Execute a GraphQL query/mutation against the endpoint.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "GraphQL document"},
                        "variables": {
                            "type": "object",
                            "description": "GraphQL variable values",
                        },
                        "operation_name": {
                            "type": "string",
                            "description": "Named operation to execute",
                        },
                        "headers": {
                            "type": "object",
                            "description": "Extra HTTP request headers",
                        },
                    },
                    "required": ["query"],
                    "additionalProperties": False,
                },
                state=CapabilityState.SUPPORTED,
                credential_ref=self._credential_ref,
                metadata={"endpoint": self._endpoint_url},
            )
        ]
        self._capabilities = capabilities
        self._descriptor = ConnectorDescriptor(
            id=self.connector_id,
            name=self.display_name,
            type=self.connector_type,
            auth_scheme=self._auth_scheme,
            base_url=self._endpoint_url,
            credential_ref=self._credential_ref,
            capabilities=capabilities,
            state=CapabilityState.SUPPORTED,
            metadata={"endpoint": self._endpoint_url, "capability_count": 1},
        )
        return self._descriptor

    def health_check(self) -> ConnectorHealth:
        """Probe GraphQL endpoint reachability via introspection query."""
        import time

        start = time.perf_counter()
        try:
            self._post({"query": _INTROSPECTION_QUERY}, {})
            latency_ms = (time.perf_counter() - start) * 1000
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=True,
                latency_ms=latency_ms,
                message="GraphQL endpoint is reachable",
            )
        except Exception as exc:
            latency_ms = (time.perf_counter() - start) * 1000
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=False,
                latency_ms=latency_ms,
                message=f"GraphQL endpoint unreachable: {exc}",
            )

    def list_capabilities(self) -> list[ConnectorCapability]:
        """Return advertised GraphQL capabilities."""
        return list(self._capabilities)

    def invoke(
        self,
        capability_id: str,
        params: dict[str, object],
    ) -> ConnectorCallResult:
        """Execute a GraphQL query/mutation.

        ``capability_id`` must be ``graphql.query``.  ``params`` accepts
        ``query`` (required), ``variables``, ``operation_name``, and
        ``headers``.
        """
        import time

        if capability_id != "graphql.query":
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=f"Unknown capability interface: {capability_id}",
            )

        query = params.get("query")
        if not query or not isinstance(query, str):
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error="Missing required parameter: query (GraphQL document string)",
            )

        variables = params.get("variables") or {}
        operation_name = params.get("operation_name") or None
        headers: dict[str, object] = params.get("headers") or {}  # type: ignore[assignment]

        body: dict[str, object] = {"query": query}
        if variables:
            body["variables"] = variables
        if operation_name:
            body["operationName"] = operation_name

        start = time.perf_counter()
        try:
            result = self._post(body, dict(headers))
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

    def _post(self, body: dict[str, object], extra_headers: dict[str, object]) -> Any:
        payload = json.dumps(body).encode("utf-8")
        _validate_url_scheme(self._endpoint_url)
        request = urllib.request.Request(
            self._endpoint_url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                **{str(k): str(v) for k, v in extra_headers.items()},
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(  # nosec
                request, timeout=self._timeout
            ) as response:
                raw = _read_bounded(response)
        except urllib.error.HTTPError as exc:
            raise GraphQLConnectorError(
                f"GraphQL endpoint returned HTTP {exc.code}: {exc.reason}"
            ) from exc
        except urllib.error.URLError as exc:
            raise GraphQLConnectorUnreachableError(f"GraphQL endpoint unreachable: {exc}") from exc
        try:
            return json.loads(raw.decode("utf-8")) if raw else None
        except json.JSONDecodeError as exc:
            raise GraphQLConnectorError(f"GraphQL endpoint returned invalid JSON: {exc}") from exc


def _validate_url_scheme(url: str) -> None:
    """Reject URLs with non-http(s) schemes to prevent SSRF."""
    parsed = urlsplit(url)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme: {parsed.scheme!r}")


__all__ = ["GraphQLConnector", "GraphQLConnectorError", "GraphQLConnectorUnreachableError"]

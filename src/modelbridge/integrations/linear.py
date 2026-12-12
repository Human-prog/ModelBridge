"""Linear integration connector (Tier 2).

Connects ModelBridge to the Linear GraphQL API (teams, issues, projects).
Authentication is via ``credential_ref`` resolving to a Linear API key
through the credential vault -- raw secrets are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or Linear.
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


class LinearError(ModelBridgeError):
    """Base class for Linear connector errors."""


class LinearConnector:
    """Linear GraphQL API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "linear-graphql",
        base_url: str = "https://api.linear.app/v8/graphql",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Linear"
        self.connector_type = ConnectorType.GRAPHQL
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
            status, _ = self._fetch(
                self.base_url,
                self._auth_headers(),
                body='{"query":"{ viewer { id } }"}',
            )
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="Linear API reachable" if status == 200 else f"HTTP {status}",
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
                name="Get viewer",
                interface="linear.viewer.get",
                description="Retrieve the authenticated Linear user.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List teams",
                interface="linear.teams.list",
                description="List Linear teams the viewer belongs to.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List issues",
                interface="linear.issues.list",
                description="List Linear issues with optional filter.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        token = self._resolve_token()
        headers = self._auth_headers(token)

        if capability_id == "linear.viewer.get":
            return self._viewer(headers)
        if capability_id == "linear.teams.list":
            return self._teams_list(headers)
        if capability_id == "linear.issues.list":
            return self._issues_list(headers, params)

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
            "Authorization": token,
            "Content-Type": "application/json",
        }

    def _post_graphql(self, headers: dict[str, str] | None, query: str) -> ConnectorCallResult:
        import json

        body = json.dumps({"query": query}).encode("utf-8")
        headers = dict(headers or {})
        headers["Content-Type"] = "application/json"
        status, resp_body = self._fetch(self.base_url, headers, body)
        if status != 200:
            return ConnectorCallResult(
                capability_id="linear.graphql", ok=False, error=f"HTTP {status}: {resp_body}"
            )
        try:
            data = json.loads(resp_body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="linear.graphql",
            ok="errors" not in data,
            result=data.get("data"),
            error=data.get("errors"),
        )

    def _viewer(self, headers: dict[str, str] | None) -> ConnectorCallResult:
        return self._post_graphql(
            headers, "{ viewer { id name emailUrl url createdAt updatedAt } }"
        )

    def _teams_list(self, headers: dict[str, str] | None) -> ConnectorCallResult:
        return self._post_graphql(
            headers,
            "{ teams { nodes { id name key createdAt updatedAt } } }",
        )

    def _issues_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        team_id = params.get("team_id", "")
        where = f' team: {{ id: {{ eq: "{team_id}" }} }}' if team_id else ""
        return self._post_graphql(
            headers,
            f"{{ issues(filter: {{{where}}}) {{ nodes {{ id title identifier state {{ name }} url createdAt updatedAt }} }} }}",
        )

    @staticmethod
    def _default_fetch(
        url: str,
        headers: dict[str, str] | None,
        body: bytes | None = None,
    ) -> tuple[int, str]:
        req = _urlrequest.Request(
            url,
            data=body,
            headers=headers or {},
            method="POST",
        )  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"Linear API unreachable: {exc}") from exc


__all__ = ["LinearConnector", "LinearError"]

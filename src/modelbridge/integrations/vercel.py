"""Vercel integration connector (Tier 1).

Connects ModelBridge to the Vercel API (projects, deployments, domains).
Authentication is via ``credential_ref`` resolving to a Vercel API token
through the credential vault -- raw tokens are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or Vercel.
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


class VercelError(ModelBridgeError):
    """Base class for Vercel connector errors."""


class VercelConnector:
    """Vercel REST API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "vercel-rest",
        base_url: str = "https://api.vercel.com",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Vercel"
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
            status, _ = self._fetch(f"{self.base_url}/v1/users/me", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="Vercel API reachable" if status == 200 else f"HTTP {status}",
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
                name="List projects",
                interface="vercel.projects.list",
                description="List Vercel projects for the authenticated user/team.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List deployments",
                interface="vercel.deployments.list",
                description="List deployments for a project.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="Get project",
                interface="vercel.projects.get",
                description="Retrieve a single Vercel project by ID.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        token = self._resolve_token()
        headers = self._auth_headers(token)

        if capability_id == "vercel.projects.list":
            return self._projects_list(headers)
        if capability_id == "vercel.deployments.list":
            return self._deployments_list(headers, params)
        if capability_id == "vercel.projects.get":
            return self._projects_get(headers, params)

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
        }

    def _projects_list(self, headers: dict[str, str] | None) -> ConnectorCallResult:
        import json

        status, body = self._fetch(f"{self.base_url}/v1/projects", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="vercel.projects.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="vercel.projects.list",
            ok=True,
            result=[
                {"id": p.get("id"), "name": p.get("name"), "framework": p.get("framework")}
                for p in data.get("projects", [])
            ],
        )

    def _deployments_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        project_id = params.get("project_id", "")
        if not project_id:
            return ConnectorCallResult(
                capability_id="vercel.deployments.list",
                ok=False,
                error="project_id is required",
            )
        status, body = self._fetch(
            f"{self.base_url}/v1/deployments?projectId={project_id}", headers
        )
        if status != 200:
            return ConnectorCallResult(
                capability_id="vercel.deployments.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="vercel.deployments.list",
            ok=True,
            result=[
                {
                    "id": d.get("id"),
                    "url": d.get("url"),
                    "state": d.get("state"),
                    "created_at": d.get("createdAt"),
                }
                for d in data.get("deployments", [])
            ],
        )

    def _projects_get(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        project_id = params.get("project_id", "")
        if not project_id:
            return ConnectorCallResult(
                capability_id="vercel.projects.get",
                ok=False,
                error="project_id is required",
            )
        status, body = self._fetch(f"{self.base_url}/v1/projects/{project_id}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="vercel.projects.get", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="vercel.projects.get",
            ok=True,
            result={
                "id": data.get("id"),
                "name": data.get("name"),
                "framework": data.get("framework"),
                "production_domain": data.get("productionDomain"),
            },
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"Vercel API unreachable: {exc}") from exc


__all__ = ["VercelConnector", "VercelError"]

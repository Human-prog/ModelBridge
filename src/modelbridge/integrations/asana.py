"""Asana integration connector (Tier 2).

Connects ModelBridge to the Asana REST API (tasks, projects, users).
Authentication is via ``credential_ref`` resolving to an Asana personal access
token through the credential vault -- raw secrets are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or Asana.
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


class AsanaError(ModelBridgeError):
    """Base class for Asana connector errors."""


class AsanaConnector:
    """Asana REST API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "asana-rest",
        base_url: str = "https://app.asana.com/api/1.0",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Asana"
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
            status, _ = self._fetch(f"{self.base_url}/users/me", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="Asana API reachable" if status == 200 else f"HTTP {status}",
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
                name="Get user",
                interface="asana.users.get_me",
                description="Retrieve the authenticated Asana user.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List projects",
                interface="asana.projects.list",
                description="List projects in the workspace.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List tasks",
                interface="asana.tasks.list",
                description="List tasks in a project.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        token = self._resolve_token()
        headers = self._auth_headers(token)

        if capability_id == "asana.users.get_me":
            return self._get_me(headers)
        if capability_id == "asana.projects.list":
            return self._projects_list(headers, params)
        if capability_id == "asana.tasks.list":
            return self._tasks_list(headers, params)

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

    def _get_me(self, headers: dict[str, str] | None) -> ConnectorCallResult:
        import json

        status, body = self._fetch(f"{self.base_url}/users/me", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="asana.users.get_me", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        user = data.get("data", {})
        return ConnectorCallResult(
            capability_id="asana.users.get_me",
            ok=True,
            result={
                "gid": user.get("gid"),
                "name": user.get("name"),
                "email": user.get("email"),
            },
        )

    def _projects_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json
        from urllib.parse import urlencode

        workspace = params.get("workspace", "")
        query_params = {"workspace": workspace} if workspace else {}
        query = urlencode(query_params)
        url = f"{self.base_url}/projects?{query}" if query else f"{self.base_url}/projects"
        status, body = self._fetch(url, headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="asana.projects.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="asana.projects.list",
            ok=True,
            result=[{"gid": p.get("gid"), "name": p.get("name")} for p in data.get("data", [])],
        )

    def _tasks_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json
        from urllib.parse import urlencode

        project = params.get("project", "")
        if not project:
            return ConnectorCallResult(
                capability_id="asana.tasks.list",
                ok=False,
                error="project is required",
            )
        query = urlencode({"project": project, "limit": 50})
        status, body = self._fetch(f"{self.base_url}/tasks?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="asana.tasks.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="asana.tasks.list",
            ok=True,
            result=[
                {"gid": t.get("gid"), "name": t.get("name"), "completed": t.get("completed")}
                for t in data.get("data", [])
            ],
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"Asana API unreachable: {exc}") from exc


__all__ = ["AsanaConnector", "AsanaError"]

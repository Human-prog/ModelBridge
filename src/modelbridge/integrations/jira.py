"""Jira integration connector (Tier 2).

Connects ModelBridge to the Jira Cloud REST API (projects, issues, boards).
Authentication is via ``credential_ref`` resolving to an API token/email pair
through the credential vault -- raw secrets are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or Jira.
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


class JiraError(ModelBridgeError):
    """Base class for Jira connector errors."""


class JiraConnector:
    """Jira Cloud REST API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "jira-rest",
        base_url: str = "https://api.atlassian.com/ex/jira",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Jira"
        self.connector_type = ConnectorType.REST
        self.base_url = base_url.rstrip("/")
        self.credential_ref = credential_ref
        self._credentials = credential_manager
        self._fetch = fetch or self._default_fetch
        self._email: str | None = None  # resolved lazily, never logged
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
            status, _ = self._fetch(f"{self.base_url}/rest/api/3/myself", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="Jira API reachable" if status == 200 else f"HTTP {status}",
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
                name="Get myself",
                interface="jira.myself.get",
                description="Retrieve the authenticated Jira user.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List projects",
                interface="jira.projects.list",
                description="List Jira projects accessible to the user.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="Search issues",
                interface="jira.issues.search",
                description="Search Jira issues using JQL.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        headers = self._auth_headers()

        if capability_id == "jira.myself.get":
            return self._myself(headers)
        if capability_id == "jira.projects.list":
            return self._projects_list(headers)
        if capability_id == "jira.issues.search":
            return self._issues_search(headers, params)

        return ConnectorCallResult(
            capability_id=capability_id,
            ok=False,
            error=f"unknown capability {capability_id!r}",
        )

    def shutdown(self) -> None:
        self._email = None
        self._token = None

    # -- internal ----------------------------------------------------------

    def _resolve(self) -> tuple[str | None, str | None]:
        if self._email is not None and self._token is not None:
            return self._email, self._token
        if not self.credential_ref or self._credentials is None:
            return None, None
        try:
            value = self._credentials.get_credential(self.credential_ref)
        except CredentialNotManagedError:
            return None, None
        if not value:
            return None, None
        parts = value.split(":", 1)
        if len(parts) == 2:
            self._email, self._token = parts[0], parts[1]
        else:
            self._email = parts[0]
        return self._email, self._token

    def _auth_headers(self) -> dict[str, str] | None:
        email, token = self._resolve()
        if not email or not token:
            return None
        import base64

        encoded = base64.b64encode(f"{email}:{token}".encode("utf-8")).decode("ascii")
        return {
            "Authorization": f"Basic {encoded}",
            "Accept": "application/json",
        }

    def _myself(self, headers: dict[str, str] | None) -> ConnectorCallResult:
        import json

        status, body = self._fetch(f"{self.base_url}/rest/api/3/myself", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="jira.myself.get", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="jira.myself.get",
            ok=True,
            result={
                "account_id": data.get("accountId"),
                "display_name": data.get("displayName"),
                "email_address": data.get("emailAddress"),
            },
        )

    def _projects_list(self, headers: dict[str, str] | None) -> ConnectorCallResult:
        import json

        status, body = self._fetch(
            f"{self.base_url}/rest/api/3/project/search?maxResults=50", headers
        )
        if status != 200:
            return ConnectorCallResult(
                capability_id="jira.projects.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="jira.projects.list",
            ok=True,
            result=[
                {
                    "id": p.get("id"),
                    "key": p.get("key"),
                    "name": p.get("name"),
                    "project_type": p.get("projectTypeKey"),
                }
                for p in data.get("values", [])
            ],
        )

    def _issues_search(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        jql = params.get("jql", "")
        if not jql:
            return ConnectorCallResult(
                capability_id="jira.issues.search", ok=False, error="jql is required"
            )
        query = urlencode({"jql": jql, "maxResults": 50})
        status, body = self._fetch(f"{self.base_url}/rest/api/3/search?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="jira.issues.search", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="jira.issues.search",
            ok=True,
            result=[
                {
                    "key": i.get("key"),
                    "summary": i.get("fields", {}).get("summary"),
                    "status": i.get("fields", {}).get("status", {}).get("name"),
                }
                for i in data.get("issues", [])
            ],
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"Jira API unreachable: {exc}") from exc


__all__ = ["JiraConnector", "JiraError"]

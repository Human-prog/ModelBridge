"""Read-only GitHub integration connector (M4.4).

A :class:`ConnectorAdapter` that connects ModelBridge to the GitHub REST API
(read-only operations only). Authentication is via a ``credential_ref`` that
resolves to a GitHub personal access token through the credential vault --
raw tokens are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or GitHub.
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


class GitHubError(ModelBridgeError):
    """Base class for GitHub connector errors."""


class GitHubConnector:
    """Read-only GitHub REST API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "github-rest",
        base_url: str = "https://api.github.com",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "GitHub REST (read-only)"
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
            status, _ = self._fetch(f"{self.base_url}/rate_limit", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="rate_limit endpoint reachable" if status == 200 else f"HTTP {status}",
            )
        except Exception as exc:  # noqa: BLE001 - health never raises
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=False,
                message=contains_likely_secret(str(exc)) and "[REDACTED]" or str(exc),
            )

    def list_capabilities(self) -> list[ConnectorCapability]:
        return [
            ConnectorCapability.create(
                name="List repositories",
                interface="github.repos.list",
                description="List repositories for the authenticated user (read-only).",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="Get repository",
                interface="github.repos.get",
                description="Get a single repository by owner and name (read-only).",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List issues",
                interface="github.issues.list",
                description="List issues for a repository (read-only).",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        token = self._resolve_token()
        headers = self._auth_headers(token)

        if capability_id == "github.repos.list":
            return self._repos_list(headers, params)
        if capability_id == "github.repos.get":
            return self._repos_get(headers, params)
        if capability_id == "github.issues.list":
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
            return None
        token = self._resolve_token() if token is None else token
        if not token:
            return None
        return {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "ModelBridge",
        }

    def _repos_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        status, body = self._fetch(f"{self.base_url}/user/repos", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="github.repos.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            import json

            repos = json.loads(body)
        except Exception:  # noqa: BLE001 - degrade gracefully
            repos = []
        return ConnectorCallResult(
            capability_id="github.repos.list",
            ok=True,
            result=[{"name": r.get("name"), "full_name": r.get("full_name")} for r in repos],
        )

    def _repos_get(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        owner = params.get("owner", "")
        repo = params.get("repo", "")
        if not owner or not repo:
            return ConnectorCallResult(
                capability_id="github.repos.get",
                ok=False,
                error="owner and repo are required",
            )
        status, body = self._fetch(
            f"{self.base_url}/repos/{owner}/{repo}", headers
        )
        if status != 200:
            return ConnectorCallResult(
                capability_id="github.repos.get", ok=False, error=f"HTTP {status}: {body}"
            )
        import json

        data = json.loads(body)
        return ConnectorCallResult(
            capability_id="github.repos.get",
            ok=True,
            result={
                "name": data.get("name"),
                "full_name": data.get("full_name"),
                "private": data.get("private"),
            },
        )

    def _issues_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        owner = params.get("owner", "")
        repo = params.get("repo", "")
        if not owner or not repo:
            return ConnectorCallResult(
                capability_id="github.issues.list",
                ok=False,
                error="owner and repo are required",
            )
        status, body = self._fetch(
            f"{self.base_url}/repos/{owner}/{repo}/issues", headers
        )
        if status != 200:
            return ConnectorCallResult(
                capability_id="github.issues.list", ok=False, error=f"HTTP {status}: {body}"
            )
        import json

        issues = json.loads(body)
        return ConnectorCallResult(
            capability_id="github.issues.list",
            ok=True,
            result=[
                {
                    "number": i.get("number"),
                    "title": i.get("title"),
                    "state": i.get("state"),
                }
                for i in issues
            ],
        )

    @staticmethod
    def _default_fetch(
        url: str, headers: dict[str, str] | None
    ) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 - GitHub API
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"GitHub API unreachable: {exc}") from exc


__all__ = ["GitHubConnector", "GitHubError"]

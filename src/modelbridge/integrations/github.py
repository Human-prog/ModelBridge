"""GitHub integration connector (M4.4).

A :class:`ConnectorAdapter` that connects ModelBridge to the GitHub REST API.
Authentication is via a ``credential_ref`` that resolves to a GitHub personal
access token through the credential vault -- raw tokens are never stored in
this module.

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
from modelbridge.permissions import Scope
from modelbridge.security.credentials import (
    CredentialManager,
    CredentialNotManagedError,
)
from modelbridge.security.redaction import contains_likely_secret


class GitHubError(ModelBridgeError):
    """Base class for GitHub connector errors."""


class GitHubConnector:
    """GitHub REST API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "github-rest",
        base_url: str = "https://api.github.com",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[
            [str, dict[str, str] | None, str | None, bytes | None],
            tuple[int, str],
        ]
        | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "GitHub REST"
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
            status, _ = self._fetch(
                f"{self.base_url}/rate_limit", self._auth_headers(), "GET", None
            )
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="rate_limit endpoint reachable" if status == 200 else f"HTTP {status}",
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
                name="List repositories",
                interface="github.repos.list",
                description="List repositories for the authenticated user.",
                credential_ref=self.credential_ref,
                scopes={Scope.READ},
            ),
            ConnectorCapability.create(
                name="Get repository",
                interface="github.repos.get",
                description="Get a single repository by owner and name.",
                credential_ref=self.credential_ref,
                scopes={Scope.READ},
            ),
            ConnectorCapability.create(
                name="List issues",
                interface="github.issues.list",
                description="List issues for a repository.",
                credential_ref=self.credential_ref,
                scopes={Scope.READ},
            ),
            ConnectorCapability.create(
                name="List pull requests",
                interface="github.pulls.list",
                description="List pull requests for a repository.",
                credential_ref=self.credential_ref,
                scopes={Scope.READ},
            ),
            ConnectorCapability.create(
                name="Create issue",
                interface="github.issues.create",
                description="Create a new issue in a repository.",
                credential_ref=self.credential_ref,
                scopes={Scope.WRITE},
            ),
            ConnectorCapability.create(
                name="Create pull request",
                interface="github.pulls.create",
                description="Create a new pull request in a repository.",
                credential_ref=self.credential_ref,
                scopes={Scope.WRITE},
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        token = self._resolve_token()
        headers = self._auth_headers(token)

        try:
            if capability_id == "github.repos.list":
                return self._repos_list(headers, params)
            if capability_id == "github.repos.get":
                return self._repos_get(headers, params)
            if capability_id == "github.issues.list":
                return self._issues_list(headers, params)
            if capability_id == "github.pulls.list":
                return self._pulls_list(headers, params)
            if capability_id == "github.issues.create":
                return self._issues_create(headers, params)
            if capability_id == "github.pulls.create":
                return self._pulls_create(headers, params)

            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=f"unknown capability {capability_id!r}",
            )
        except ConnectorUnreachableError as exc:
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=f"unreachable: {exc}",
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
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "ModelBridge",
        }

    def _repos_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        status, body = self._fetch(f"{self.base_url}/user/repos", headers, "GET", None)
        if status != 200:
            return ConnectorCallResult(
                capability_id="github.repos.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            import json

            repos = json.loads(body)
        except Exception:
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
        status, body = self._fetch(f"{self.base_url}/repos/{owner}/{repo}", headers, "GET", None)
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
            f"{self.base_url}/repos/{owner}/{repo}/issues", headers, "GET", None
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

    def _pulls_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        owner = params.get("owner", "")
        repo = params.get("repo", "")
        if not owner or not repo:
            return ConnectorCallResult(
                capability_id="github.pulls.list",
                ok=False,
                error="owner and repo are required",
            )
        state = params.get("state")
        url = f"{self.base_url}/repos/{owner}/{repo}/pulls"
        if state:
            url += f"?state={state}"
        status, body = self._fetch(url, headers, "GET", None)
        if status != 200:
            return ConnectorCallResult(
                capability_id="github.pulls.list", ok=False, error=f"HTTP {status}: {body}"
            )
        import json

        pulls = json.loads(body)
        return ConnectorCallResult(
            capability_id="github.pulls.list",
            ok=True,
            result=[
                {
                    "number": p.get("number"),
                    "title": p.get("title"),
                    "state": p.get("state"),
                    "head": p.get("head", {}).get("ref"),
                    "base": p.get("base", {}).get("ref"),
                }
                for p in pulls
            ],
        )

    def _issues_create(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        owner = params.get("owner", "")
        repo = params.get("repo", "")
        title = params.get("title", "")
        if not owner or not repo or not title:
            return ConnectorCallResult(
                capability_id="github.issues.create",
                ok=False,
                error="owner, repo, and title are required",
            )
        import json

        body_data = {
            "title": title,
        }
        if "body" in params:
            body_data["body"] = params["body"]
        if "labels" in params:
            body_data["labels"] = params["labels"]
        if "assignees" in params:
            body_data["assignees"] = params["assignees"]

        body_bytes = json.dumps(body_data).encode("utf-8")
        post_headers = dict(headers) if headers else {}
        post_headers["Content-Type"] = "application/json"

        status, body = self._fetch(
            f"{self.base_url}/repos/{owner}/{repo}/issues",
            post_headers,
            "POST",
            body_bytes,
        )
        if status != 201:
            return ConnectorCallResult(
                capability_id="github.issues.create", ok=False, error=f"HTTP {status}: {body}"
            )
        data = json.loads(body)
        return ConnectorCallResult(
            capability_id="github.issues.create",
            ok=True,
            result={
                "number": data.get("number"),
                "title": data.get("title"),
                "state": data.get("state"),
                "url": data.get("html_url"),
            },
        )

    def _pulls_create(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        owner = params.get("owner", "")
        repo = params.get("repo", "")
        title = params.get("title", "")
        head = params.get("head", "")
        base = params.get("base", "")
        if not owner or not repo or not title or not head or not base:
            return ConnectorCallResult(
                capability_id="github.pulls.create",
                ok=False,
                error="owner, repo, title, head, and base are required",
            )
        import json

        body_data = {
            "title": title,
            "head": head,
            "base": base,
        }
        if "body" in params:
            body_data["body"] = params["body"]

        body_bytes = json.dumps(body_data).encode("utf-8")
        post_headers = dict(headers) if headers else {}
        post_headers["Content-Type"] = "application/json"

        status, body = self._fetch(
            f"{self.base_url}/repos/{owner}/{repo}/pulls",
            post_headers,
            "POST",
            body_bytes,
        )
        if status != 201:
            return ConnectorCallResult(
                capability_id="github.pulls.create", ok=False, error=f"HTTP {status}: {body}"
            )
        data = json.loads(body)
        return ConnectorCallResult(
            capability_id="github.pulls.create",
            ok=True,
            result={
                "number": data.get("number"),
                "title": data.get("title"),
                "state": data.get("state"),
                "url": data.get("html_url"),
            },
        )

    @staticmethod
    def _default_fetch(
        url: str,
        headers: dict[str, str] | None,
        method: str | None = "GET",
        body: bytes | None = None,
    ) -> tuple[int, str]:
        # urlopen only used for GitHub API (https://api.github.com) - trusted endpoint
        req = _urlrequest.Request(  # noqa: S310
            url, headers=headers or {}, method=method or "GET", data=body
        )
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec B310
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"GitHub API unreachable: {exc}") from exc


__all__ = ["GitHubConnector", "GitHubError"]

"""GitHub connector (Phase 2: first application-specific connector).

Connects ModelBridge to the GitHub REST API using only the standard library
(``urllib.request``).  Type: ``ConnectorType.REST``.

The connector never stores raw secrets: credentials (GitHub personal access
tokens or OAuth tokens) are referenced by ``credential_ref`` and resolved
through a :class:`CredentialManager` at invoke time.  The token is never
logged and never surfaces in error messages or audit records.

Capabilities declare the least-privilege ModelBridge scope they require:

* read capabilities (repositories, issues, pull requests) ->
  ``Scope.READ``  (administrators map this to GitHub ``github:read``)
* write capabilities (create issue) ->
  ``Scope.WRITE`` (administrators map this to GitHub ``github:write``)

Invoke is permission-aware: an optional ``scopes`` param is checked against
each capability's required scopes and refused fail-closed when insufficient.
Enforcement also happens server-side at the capability gateway; the connector
check is defense in depth, not a replacement for it.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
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
from modelbridge.permissions import Scope
from modelbridge.security.credentials import (
    CredentialManager,
    CredentialNotManagedError,
)
from modelbridge.security.redaction import redact_text

Fetch = Callable[[str, str, dict[str, str], bytes | None], tuple[int, dict[str, str], bytes]]


class GitHubConnectorError(ConnectorError):
    """GitHub connector-specific errors."""


class GitHubConnector(ConnectorAdapter):
    """Connector adapter for the GitHub REST API.

    All I/O goes through ``urllib.request`` with configurable timeouts.
    Health checks perform a GET against ``/rate_limit`` and report
    reachability as contract data -- they never raise.
    """

    connector_id: str = "github"
    display_name: str = "GitHub"
    connector_type: ConnectorType = ConnectorType.REST

    GITHUB_API = "https://api.github.com"

    # Reserved params that are never forwarded as query parameters.
    _RESERVED_PARAMS = frozenset(
        {
            "body",
            "json",
            "headers",
            "method",
            "path",
            "scopes",
            "paginate",
            "max_pages",
        }
    )

    def __init__(
        self,
        *,
        credential_manager: CredentialManager | None = None,
        credential_ref: str | None = "vault:github",
        base_url: str = GITHUB_API,
        timeout: float = 30.0,
        fetch: Fetch | None = None,
    ) -> None:
        parsed = urllib.parse.urlparse(base_url)
        if parsed.scheme not in ("http", "https"):
            raise ValueError(
                f"GitHub connector base_url must use http or https scheme, got: {parsed.scheme!r}"
            )
        if not parsed.netloc:
            raise ValueError(f"GitHub connector base_url must include a host, got: {base_url!r}")
        self._base_url = base_url.rstrip("/")
        self._credential_manager = credential_manager
        self._credential_ref = credential_ref
        self._timeout = timeout
        self._fetch = fetch or self._default_fetch
        self._capabilities = self._build_capabilities()
        self._descriptor: ConnectorDescriptor | None = None

    # -- construction -------------------------------------------------------

    def _build_capabilities(self) -> list[ConnectorCapability]:
        return [
            ConnectorCapability.create(
                name="List repositories",
                interface="github.repos.list",
                description="List repositories for the authenticated user (or an owner when ``owner`` is given).",
                scopes={Scope.READ},
                credential_ref="github-token",
                state=CapabilityState.SUPPORTED,
                input_schema={
                    "type": "object",
                    "properties": {
                        "owner": {
                            "type": "string",
                            "description": "GitHub owner/login; defaults to the authenticated user.",
                        },
                        "per_page": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 100,
                            "default": 30,
                        },
                        "page": {"type": "integer", "minimum": 1, "default": 1},
                        "sort": {
                            "type": "string",
                            "enum": ["created", "updated", "pushed", "full_name"],
                        },
                        "direction": {"type": "string", "enum": ["asc", "desc"]},
                        "paginate": {"type": "boolean", "default": False},
                        "max_pages": {"type": "integer", "minimum": 1, "default": 5},
                    },
                },
                output_schema={
                    "type": "object",
                    "properties": {"status": {"type": "integer"}, "body": {}},
                },
                metadata={"method": "GET", "path": "/user/repos", "category": "repositories"},
            ),
            ConnectorCapability.create(
                name="Get repository",
                interface="github.repos.get",
                description="Get a single repository by owner and name.",
                scopes={Scope.READ},
                credential_ref="github-token",
                state=CapabilityState.SUPPORTED,
                input_schema={
                    "type": "object",
                    "properties": {
                        "owner": {"type": "string"},
                        "repo": {"type": "string"},
                    },
                    "required": ["owner", "repo"],
                },
                output_schema={
                    "type": "object",
                    "properties": {"status": {"type": "integer"}, "body": {}},
                },
                metadata={
                    "method": "GET",
                    "path": "/repos/{owner}/{repo}",
                    "category": "repositories",
                },
            ),
            ConnectorCapability.create(
                name="List issues",
                interface="github.issues.list",
                description="List issues for a repository.",
                scopes={Scope.READ},
                credential_ref="github-token",
                state=CapabilityState.SUPPORTED,
                input_schema={
                    "type": "object",
                    "properties": {
                        "owner": {"type": "string"},
                        "repo": {"type": "string"},
                        "state": {
                            "type": "string",
                            "enum": ["open", "closed", "all"],
                            "default": "open",
                        },
                        "sort": {"type": "string", "enum": ["created", "updated", "comments"]},
                        "direction": {"type": "string", "enum": ["asc", "desc"]},
                        "paginate": {"type": "boolean", "default": False},
                        "max_pages": {"type": "integer", "minimum": 1, "default": 5},
                    },
                    "required": ["owner", "repo"],
                },
                output_schema={
                    "type": "object",
                    "properties": {"status": {"type": "integer"}, "body": {}},
                },
                metadata={
                    "method": "GET",
                    "path": "/repos/{owner}/{repo}/issues",
                    "category": "issues",
                },
            ),
            ConnectorCapability.create(
                name="List pull requests",
                interface="github.prs.list",
                description="List pull requests for a repository.",
                scopes={Scope.READ},
                credential_ref="github-token",
                state=CapabilityState.SUPPORTED,
                input_schema={
                    "type": "object",
                    "properties": {
                        "owner": {"type": "string"},
                        "repo": {"type": "string"},
                        "state": {
                            "type": "string",
                            "enum": ["open", "closed", "all"],
                            "default": "open",
                        },
                        "head": {"type": "string"},
                        "base": {"type": "string"},
                        "sort": {
                            "type": "string",
                            "enum": ["created", "updated", "popularity", "long-running"],
                        },
                        "direction": {"type": "string", "enum": ["asc", "desc"]},
                        "paginate": {"type": "boolean", "default": False},
                        "max_pages": {"type": "integer", "minimum": 1, "default": 5},
                    },
                    "required": ["owner", "repo"],
                },
                output_schema={
                    "type": "object",
                    "properties": {"status": {"type": "integer"}, "body": {}},
                },
                metadata={
                    "method": "GET",
                    "path": "/repos/{owner}/{repo}/pulls",
                    "category": "pull-requests",
                },
            ),
            ConnectorCapability.create(
                name="Create issue",
                interface="github.issues.create",
                description="Create an issue in a repository (write operation).",
                scopes={Scope.WRITE},
                credential_ref="github-token",
                state=CapabilityState.SUPPORTED,
                input_schema={
                    "type": "object",
                    "properties": {
                        "owner": {"type": "string"},
                        "repo": {"type": "string"},
                        "title": {"type": "string"},
                        "body": {"type": "string"},
                    },
                    "required": ["owner", "repo", "title"],
                },
                output_schema={
                    "type": "object",
                    "properties": {"status": {"type": "integer"}, "body": {}},
                },
                metadata={
                    "method": "POST",
                    "path": "/repos/{owner}/{repo}/issues",
                    "category": "issues",
                },
            ),
        ]

    # -- ConnectorAdapter ---------------------------------------------------

    def discover(self) -> ConnectorDescriptor:
        if self._descriptor is None:
            self._descriptor = ConnectorDescriptor(
                id=self.connector_id,
                name=self.display_name,
                type=self.connector_type,
                version="1.0.0",
                state=CapabilityState.SUPPORTED,
                capabilities=list(self._capabilities),
                auth_scheme=AuthScheme.API_KEY,  # bearer token via credential_ref
                base_url=self._base_url,
                credential_ref=self._credential_ref,
                metadata={"timeout": self._timeout},
            )
        return self._descriptor

    def health_check(self) -> ConnectorHealth:
        import time as _time

        start = _time.perf_counter()
        latency_ms = (_time.perf_counter() - start) * 1000
        try:
            token = self._resolve_token()
        except Exception:
            token = None
        try:
            status, _headers, _body = self._request("GET", "/rate_limit", token)
        except Exception:
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=False,
                latency_ms=(_time.perf_counter() - start) * 1000,
                message="GitHub API unreachable (network error)",
            )
        if 200 <= status < 300:
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=True,
                latency_ms=latency_ms,
                message=f"GitHub API reachable (HTTP {status})",
            )
        return ConnectorHealth(
            connector_id=self.connector_id,
            reachable=False,
            latency_ms=latency_ms,
            message=f"GitHub API unreachable (HTTP {status})",
        )

    def list_capabilities(self) -> list[ConnectorCapability]:
        return list(self._capabilities)

    def invoke(self, capability_id: str, params: dict[str, object]) -> ConnectorCallResult:
        import time

        start = time.perf_counter()
        cap = self._find_capability(capability_id)
        if cap is None:
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=f"Unknown capability: {capability_id}",
            )

        # Defense in depth: fail-closed when the caller supplies scopes that
        # do not cover the capability's required scopes.
        requested = params.get("scopes")
        if requested is not None:
            try:
                provided: set[Scope] = set()
                if isinstance(requested, list | set | tuple):
                    for s in requested:
                        if isinstance(s, Scope):
                            provided.add(s)
                        else:
                            provided.add(Scope(str(s)))
                else:
                    s = requested
                    if isinstance(s, Scope):
                        provided.add(s)
                    else:
                        provided.add(Scope(str(s)))
            except (ValueError, TypeError):
                provided = set()
            missing = cap.scopes - provided
            if missing:
                latency_ms = (time.perf_counter() - start) * 1000
                return ConnectorCallResult(
                    capability_id=capability_id,
                    ok=False,
                    error=redact_text(
                        "Insufficient permissions: "
                        + ", ".join(sorted(m.value for m in missing))
                        + f" required for {capability_id}"
                    ),
                    redacted=True,
                    latency_ms=latency_ms,
                )

        method = str(cap.metadata.get("method", "GET"))
        path = str(cap.metadata.get("path", "/"))

        # Path placeholders ({owner}, {repo}) are filled from params.
        for key in ("owner", "repo"):
            value = params.get(key)
            if value is not None:
                path = path.replace("{" + key + "}", str(value))
        if "{" in path or "}" in path:
            latency_ms = (time.perf_counter() - start) * 1000
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=f"Missing path parameters for {capability_id}",
                latency_ms=latency_ms,
            )

        url = self._base_url + path

        query_params = {
            k: v
            for k, v in params.items()
            if k not in self._RESERVED_PARAMS and k not in ("owner", "repo") and v is not None
        }
        if query_params:
            url += "?" + urllib.parse.urlencode(query_params)

        body = None
        if method in ("POST", "PUT", "PATCH"):
            if "json" in params:
                body = json.dumps(params["json"]).encode("utf-8")
            elif "body" in params and isinstance(params["body"], dict):
                body = json.dumps(params["body"]).encode("utf-8")

        token = self._resolve_token()
        if token is None:
            latency_ms = (time.perf_counter() - start) * 1000
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error="No GitHub credential configured (set credential_ref or credential_manager)",
                latency_ms=latency_ms,
            )

        try:
            status, headers, raw = self._request(method, url, token, body=body)
        except Exception as exc:
            latency_ms = (time.perf_counter() - start) * 1000
            return self._error_result(capability_id, exc, latency_ms)

        if status == 401 or (status == 403 and headers.get("X-RateLimit-Remaining") == "0"):
            latency_ms = (time.perf_counter() - start) * 1000
            if status == 401:
                return ConnectorCallResult(
                    capability_id=capability_id,
                    ok=False,
                    error=redact_text("GitHub authentication failed: invalid or revoked token"),
                    redacted=True,
                    latency_ms=latency_ms,
                )
            retry_after = headers.get("Retry-After", headers.get("X-RateLimit-Reset", ""))
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=redact_text(
                    "GitHub rate limit exceeded; retry after " + str(retry_after) + " seconds"
                ),
                redacted=True,
                latency_ms=latency_ms,
            )
        if status == 429:
            latency_ms = (time.perf_counter() - start) * 1000
            retry_after = headers.get("Retry-After", "")
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=redact_text(
                    "GitHub rate limited (HTTP 429); retry after " + str(retry_after) + " seconds"
                ),
                redacted=True,
                latency_ms=latency_ms,
            )
        if 400 <= status < 500:
            latency_ms = (time.perf_counter() - start) * 1000
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=redact_text(f"GitHub API request failed (HTTP {status})"),
                redacted=True,
                latency_ms=latency_ms,
            )
        if status >= 500:
            latency_ms = (time.perf_counter() - start) * 1000
            return ConnectorCallResult(
                capability_id=capability_id,
                ok=False,
                error=redact_text(f"GitHub API server error (HTTP {status})"),
                redacted=True,
                latency_ms=latency_ms,
            )

        try:
            parsed: Any = json.loads(raw.decode("utf-8")) if raw else None
        except Exception:
            parsed = raw.decode("utf-8", errors="replace")
        latency_ms = (time.perf_counter() - start) * 1000
        return ConnectorCallResult(
            capability_id=capability_id,
            ok=True,
            result={"status": status, "body": parsed},
            latency_ms=latency_ms,
        )

    def shutdown(self) -> None:
        """GitHub connector holds no persistent resources."""

    # -- internals ----------------------------------------------------------

    def _resolve_token(self) -> str | None:
        if self._credential_manager is None:
            # No credential manager; use credential_ref directly as the token
            return self._credential_ref
        if not self._credential_ref:
            return None
        try:
            return self._credential_manager.get_credential(self._credential_ref)
        except CredentialNotManagedError:
            return None

    def _request(
        self,
        method: str,
        path_or_url: str,
        token: str | None,
        body: bytes | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        url = path_or_url if path_or_url.startswith("http") else self._base_url + path_or_url
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "ModelBridge-GitHub-Connector/1.0",
        }
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        if body is not None:
            headers["Content-Type"] = "application/json"

        return self._fetch(method, url, headers, body)

    def _error_result(
        self,
        capability_id: str,
        exc: BaseException,
        latency_ms: float,
    ) -> ConnectorCallResult:
        message = redact_text(str(exc))
        if isinstance(exc, urllib.error.URLError | TimeoutError | OSError):
            kind = "unreachable"
        else:
            kind = "connector"
        return ConnectorCallResult(
            capability_id=capability_id,
            ok=False,
            error=f"GitHub connector error ({kind}): {message}",
            redacted=True,
            latency_ms=latency_ms,
        )

    def _find_capability(self, capability_id: str) -> ConnectorCapability | None:
        for cap in self._capabilities:
            if cap.interface == capability_id:
                return cap
        return None

    def _default_fetch(
        self, method: str, url: str, headers: dict[str, str], body: bytes | None = None
    ) -> tuple[int, dict[str, str], bytes]:
        """Stdlib fallback; used when no injectable fetch is supplied."""
        try:
            req = urllib.request.Request(url, data=body, method=method, headers=headers)  # noqa: S310
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:  # noqa: S310 # nosec
                raw = resp.read()
                return resp.status, dict(resp.headers), raw
        except urllib.error.HTTPError as exc:
            raw = exc.read() or b""
            return exc.code, dict(exc.headers), raw

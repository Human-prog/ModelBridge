"""GitHub provider adapter.

Phase 11: GitHub API integration for model repository discovery.
Provides access to GitHub repositories through the GitHub REST API v3.
Following the same structural pattern as Ollama (Phase 2) and OpenAI-compatible (Phase 5) adapters.

GitHub API documentation: https://docs.github.com/en/rest
"""

from __future__ import annotations

import contextlib
import logging
import os
from datetime import datetime
from typing import Any, ClassVar

import httpx

from modelbridge.contracts.provider_v1 import (
    EndpointConfig,
    HealthStatus,
    ModelCapabilities,
    ModelDescriptor,
    ProviderDescriptor,
    ProviderHealth,
    ProviderType,
)
from modelbridge.core.errors import ModelBridgeError, UnknownModelError
from modelbridge.security.redaction import redact_text

LOGGER = logging.getLogger(__name__)

GITHUB_API_BASE = "https://api.github.com"
"""GitHub REST API v3 base URL."""

DEFAULT_TIMEOUT = 30.0
"""Default timeout in seconds for GitHub API requests."""

_REDACTED_PATH_PARTS = frozenset({"path", "sha", "message", "error", "errors"})


def _redact_github_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Redact sensitive fields from GitHub API responses."""
    redacted: dict[str, Any] = {}
    for key, value in payload.items():
        key_lower = key.lower()
        if key_lower in _REDACTED_PATH_PARTS:
            redacted[key] = "[REDACTED]"
        elif isinstance(value, str) and key_lower in {"message", "error"}:
            redacted[key] = redact_text(value)
        elif isinstance(value, dict):
            redacted[key] = _redact_github_payload(value)
        elif isinstance(value, list):
            redacted[key] = [
                _redact_github_payload(item) if isinstance(item, dict) else item for item in value
            ]
        else:
            redacted[key] = value
    return redacted


def _parse_github_model_id(repo_full_name: str) -> str:
    """Parse a GitHub model identifier from a full repository name.

    GitHub repository names are in the format ``owner/repo``.
    ModelBridge stores these as-is for the user to interpret.
    """
    if not repo_full_name or "/" not in repo_full_name:
        raise ValueError(f"Invalid GitHub repository name: {repo_full_name!r}")
    return repo_full_name


def _github_user_agent() -> str:
    """Return the User-Agent string for GitHub API requests."""
    version = "modelbridge/0.6.0"  # will be updated at runtime
    return f"modelbridge/{version} (+https://modelbridge.example.com)"


class GitHubProviderAdapter:
    """Provider adapter for GitHub API v3.

    Features:
    - List repositories accessible to the authenticated user
    - Health check against GitHub API
    - Model/repo metadata retrieval
    - Configurable endpoint and timeout

    Credentials:
    - Personal Access Token (PAT) with ``repo`` scope recommended
    - Token can be provided via ``--endpoint`` URL with userinfo,
      or via GITHUB_TOKEN environment variable
    - Loopback endpoints (github.com from 127.0.0.1) require no auth
    """

    provider_id: ClassVar[str] = "github"
    display_name: ClassVar[str] = "GitHub"
    provider_type: ClassVar[ProviderType] = ProviderType.HOSTED_API

    def __init__(
        self,
        *,
        endpoint: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        token: str | None = None,
    ) -> None:
        self._timeout = timeout
        # Resolve endpoint and authentication
        if endpoint is not None:
            # Parse endpoint for base URL and optional token
            from urllib.parse import urlsplit

            parsed = urlsplit(endpoint)
            if parsed.username:
                self._token = parsed.username
            elif token is not None:
                self._token = token
            else:
                self._token = os.environ.get("GITHUB_TOKEN", "")
            self._base_url = parsed.path.rstrip("/") or GITHUB_API_BASE
            # Reconstruct base URL without auth
            self._base_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path.rstrip('/') or '/'}"
        else:
            self._base_url = GITHUB_API_BASE
            self._token = token or os.environ.get("GITHUB_TOKEN", "") or ""

        self._http_client = httpx.Client(
            base_url=self._base_url,
            timeout=self._timeout,
            headers={
                "User-Agent": _github_user_agent(),
                "Accept": "application/vnd.github+json",
            },
        )

    def _get_headers(self) -> dict[str, str]:
        """Return request headers, including auth if configured."""
        headers = {"User-Agent": _github_user_agent(), "Accept": "application/vnd.github+json"}
        if self._token:
            headers["Authorization"] = f"token {self._token}"
        return headers

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        """Make an HTTP request to the GitHub API."""
        url = f"{self._base_url}{path}"
        resp = httpx.request(
            method=method,
            url=url,
            headers=self._get_headers(),
            timeout=self._timeout,
            **kwargs,
        )
        return resp

    def discover(self) -> ProviderDescriptor:
        """Return the adapter's identity card under its current endpoint."""
        # Quick health check
        with contextlib.suppress(Exception):
            self._request("GET", "/")
        return ProviderDescriptor(
            provider_id=self.provider_id,
            display_name=self.display_name,
            provider_type=self.provider_type,
            endpoint=EndpointConfig(base_url=self._base_url),
            credential_required=self._token is None,  # token optional but recommended
            limitations=(
                "GitHub API rate limits apply (60 unauthenticated/hour for API v3). "
                "Authenticated requests get 5000/hour. "
                "No per-model capability data from GitHub API; capabilities reported as UNKNOWN.",
            ),
        )

    def health_check(self) -> ProviderHealth:
        """Probe endpoint reachability and report the outcome as data."""
        try:
            resp = self._request("GET", "/rate_limit")
            # GitHub rate limit endpoint always returns 200 with rate limit info
            remaining = resp.json().get("rate", {}).get("limit", 0)
            return ProviderHealth(
                status=HealthStatus.REACHABLE,
                checked_at=datetime.now(),
                message=f"GitHub API reachable (rate limit: {remaining} remaining)",
                latency_ms=resp.elapsed.total_seconds() * 1000 if resp.elapsed else None,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 403:
                return ProviderHealth(
                    status=HealthStatus.AUTH_FAILED,
                    checked_at=datetime.now(),
                    message="GitHub API: authentication failed or rate limit exceeded",
                )
            return ProviderHealth(
                status=HealthStatus.MISCONFIGURED,
                checked_at=datetime.now(),
                message=f"GitHub API error: {redact_text(exc.response.text[:200])}",
            )
        except Exception as exc:
            return ProviderHealth(
                status=HealthStatus.UNREACHABLE,
                checked_at=datetime.now(),
                message=f"GitHub API unreachable: {redact_text(str(exc)[:200])}",
            )

    def list_models(self) -> list[ModelDescriptor]:
        """Return installed/available models (GitHub repositories) exactly as the provider reports them."""
        models: list[ModelDescriptor] = []
        try:
            # List repositories for the authenticated user
            resp = self._request("GET", "/user/repos?per_page=100")
            repos = resp.json()
            if not isinstance(repos, list):
                return models
            for repo in repos:
                if not isinstance(repo, dict):
                    continue
                repo_name = repo.get("full_name", "")
                if not repo_name:
                    continue
                # Get optional description
                description = repo.get("description") or ""
                # Get size
                size_bytes = repo.get("size") or 0
                # Get language
                language = repo.get("language") or ""
                # Get fork status
                is_fork = repo.get("fork", False)
                # Get private status
                is_private = repo.get("private", False)
                # Get updated at
                repo.get("updated_at")
                html_url = repo.get("html_url") or ""
                # Get default branch
                default_branch = repo.get("default_branch", "main")
                # Get owner login
                owner_login = repo.get("owner", {}).get("login", "") if repo.get("owner") else ""
                # Get repository ID
                repo_id = repo.get("id") or 0
                # Get stars
                stars = repo.get("stargazers_count", 0)
                # Get forks
                forks = repo.get("forks_count", 0)
                # Get open issues
                open_issues = repo.get("open_issues_count", 0)
                # Get watchers
                watchers = repo.get("watchers_count", 0)
                # Get license
                license_info = repo.get("license", {})
                license_name = license_info.get("key") if isinstance(license_info, dict) else None
                # Get topics
                topics = repo.get("topics", []) or []
                # Get boolean features
                has_wiki = repo.get("has_wiki", False)
                has_pages = repo.get("has_pages", False)
                has_downloads = repo.get("has_downloads", False)
                has_issues = repo.get("has_issues", True)  # default True
                has_projects = repo.get("has_projects", True)  # default True
                has_ops_issues = repo.get("has_issues", True)  # default True
                # Model descriptor
                model_id = _parse_github_model_id(repo_name)
                models.append(
                    ModelDescriptor(
                        model_id=model_id,
                        provider_id=self.provider_id,
                        display_name=repo_name,
                        attributes={
                            "description": description,
                            "size_bytes": str(size_bytes),
                            "language": language,
                            "is_fork": is_fork,
                            "is_private": is_private,
                            "default_branch": default_branch,
                            "html_url": html_url,
                            "owner_login": owner_login,
                            "repo_id": str(repo_id),
                            "stars": stars,
                            "forks": forks,
                            "open_issues": open_issues,
                            "watchers": watchers,
                            "license": str(license_name or ""),
                            "topics": ", ".join(topics) if topics else "",
                            "has_wiki": has_wiki,
                            "has_pages": has_pages,
                            "has_downloads": has_downloads,
                            "has_issues": has_issues,
                            "has_projects": has_projects,
                            "has_ops_issues": has_ops_issues,
                        },
                    )
                )
        except Exception as exc:  # broad; list may fail for auth/rate limit reasons
            LOGGER.exception("GitHub list_models failed")
            raise ModelBridgeError(f"GitHub list_models failed: {redact_text(str(exc))}") from exc
        return models

    def describe_model(self, model_id: str) -> ModelDescriptor:
        """Return one model by its verbatim identifier.

        Raises:
            UnknownModelError: if the provider does not offer ``model_id``.
        """
        # GitHub model IDs are in the format ``owner/repo``
        # We'll search through listed models or make a API call
        from urllib.parse import quote

        # Try to fetch the repository directly
        encoded_name = quote(model_id, safe="")
        try:
            resp = self._request("GET", f"/repos/{encoded_name}")
            repo = resp.json()
            if not isinstance(repo, dict):
                raise UnknownModelError(
                    f"GitHub repository {model_id!r} not found or not accessible",
                    model_id,
                )
            description = repo.get("description") or ""
            size_bytes = repo.get("size") or 0
            language = repo.get("language") or ""
            html_url = repo.get("html_url") or ""
            repo.get("updated_at")
            stargazers_count = repo.get("stargazers_count", 0)
            fork_count = repo.get("forks_count", 0)
            open_issues_count = repo.get("open_issues_count", 0)
            watchers_count = repo.get("watchers_count", 0)
            owner_login = repo.get("owner", {}).get("login", "") if repo.get("owner") else ""
            default_branch = repo.get("default_branch", "main")

            return ModelDescriptor(
                model_id=model_id,
                provider_id=self.provider_id,
                display_name=repo.get("full_name", model_id),
                capabilities=ModelCapabilities(
                    capabilities={}
                ),  # GitHub API does not report protocol capabilities
                attributes={
                    "description": description,
                    "size_bytes": str(size_bytes),
                    "language": language,
                    "html_url": html_url,
                    "default_branch": default_branch,
                    "owner_login": owner_login,
                    "stargazers_count": stargazers_count,
                    "forks_count": fork_count,
                    "open_issues_count": open_issues_count,
                    "watchers_count": watchers_count,
                },
            )
        except UnknownModelError:
            raise
        except Exception as exc:
            raise UnknownModelError(
                f"GitHub describe_model failed for {model_id!r}: {redact_text(str(exc))}",
                model_id,
            ) from exc

    def __del__(self) -> None:
        """Clean up HTTP client."""
        if self._http_client is not None:
            with contextlib.suppress(Exception):
                self._http_client.close()

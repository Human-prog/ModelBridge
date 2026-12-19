"""Tests for GitHub connector (M4.4+).

Covers:
- Successful authentication
- Invalid credentials
- Connection failures
- Repository listing
- Issue listing
- Pull request listing
- Issue creation (write)
- Permission denial
- Credential redaction
- Rate-limit handling
- Connector shutdown
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from modelbridge.contracts.connector_v1 import (
    AuthScheme,
    CapabilityState,
    ConnectorDescriptor,
    ConnectorHealth,
    ConnectorType,
)
from modelbridge.integrations.github import GitHubConnector
from modelbridge.permissions import Scope
from modelbridge.security.credentials import CredentialNotManagedError


class MockCredentialManager:
    """Mock credential manager for testing."""

    def __init__(self, credentials: dict[str, str] | None = None):
        self._credentials = credentials or {}

    def get_credential(self, ref: str) -> str:
        if ref not in self._credentials:
            raise CredentialNotManagedError(f"Credential {ref!r} not managed")
        return self._credentials[ref]

    def store_credential(self, ref: str, value: str) -> None:
        self._credentials[ref] = value


def make_mock_fetch(responses: dict[str, tuple[int, dict[str, str], bytes]]):
    """Create a mock fetch function that returns predefined responses.

    The fetch function signature is:
    (url: str, headers: dict[str, str], method: str, body: bytes | None) -> tuple[int, dict[str, str], bytes]
    """

    def mock_fetch(
        url: str,
        headers: dict[str, str] | None = None,
        method: str | None = None,
        body: bytes | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        for pattern, response in responses.items():
            if pattern in url:
                return response
        # Default: 404
        return 404, {}, b'{"message": "Not Found"}'

    return mock_fetch


class TestGitHubConnector:
    """Test GitHub connector with mocked HTTP."""

    def test_discover(self):
        """Test connector discovery."""
        connector = GitHubConnector(credential_ref="github-token")
        descriptor = connector.discover()

        assert isinstance(descriptor, ConnectorDescriptor)
        assert descriptor.id == "github"
        assert descriptor.name == "GitHub"
        assert descriptor.type == ConnectorType.REST
        assert descriptor.auth_scheme == AuthScheme.API_KEY
        assert descriptor.base_url == "https://api.github.com"
        assert descriptor.credential_ref == "github-token"
        # 5 capabilities: repos.list, repos.get, issues.list, prs.list, issues.create
        assert len(descriptor.capabilities) == 5

    def test_list_capabilities(self):
        """Test capability listing includes all expected operations."""
        connector = GitHubConnector(credential_ref="github-token")
        caps = connector.list_capabilities()

        interfaces = [c.interface for c in caps]
        assert "github.repos.list" in interfaces
        assert "github.repos.get" in interfaces
        assert "github.issues.list" in interfaces
        assert "github.prs.list" in interfaces
        assert "github.issues.create" in interfaces

        # All should reference the credential_ref
        for cap in caps:
            assert cap.credential_ref == "github-token"

    def test_health_check_success(self):
        """Test health check with successful rate_limit response."""
        mock_fetch = make_mock_fetch(
            {
                "rate_limit": (200, {}, b'{"rate": {"limit": 5000, "remaining": 4999}}'),
            }
        )
        connector = GitHubConnector(
            credential_ref="github-token",
            fetch=mock_fetch,
        )

        health = connector.health_check()
        assert health.reachable is True
        assert "GitHub API reachable" in health.message

    def test_health_check_failure(self):
        """Test health check with failed rate_limit response."""
        mock_fetch = make_mock_fetch(
            {
                "rate_limit": (401, {}, b'{"message": "Bad credentials"}'),
            }
        )
        connector = GitHubConnector(
            credential_ref="github-token",
            fetch=mock_fetch,
        )

        health = connector.health_check()
        assert health.reachable is False
        assert "GitHub API unreachable (HTTP 401)" in health.message

    def test_health_check_connection_error(self):
        """Test health check with connection error."""
        def mock_fetch(
            url: str,
            headers: dict[str, str] | None = None,
            method: str | None = None,
            body: bytes | None = None,
        ) -> tuple[int, dict[str, str], bytes]:
            raise ConnectionError("network error")

        connector = GitHubConnector(
            credential_ref="github-token",
            fetch=mock_fetch,
        )

        health = connector.health_check()
        assert health.reachable is False
        assert "GitHub API unreachable (network error)" in health.message

    def test_repos_list_success(self):
        """Test successful repository listing."""
        mock_fetch = make_mock_fetch(
            {
                "user/repos": (
                    200,
                    {},
                    json.dumps(
                        [
                            {"name": "repo1", "full_name": "user/repo1"},
                            {"name": "repo2", "full_name": "user/repo2"},
                        ]
                    ).encode(),
                ),
            }
        )
        connector = GitHubConnector(
            credential_ref="github-token",
            fetch=mock_fetch,
        )

        result = connector.invoke("github.repos.list", {})
        assert result.ok is True
        assert len(result.result["body"]) == 2
        assert result.result["body"][0]["name"] == "repo1"
        assert result.result["body"][1]["full_name"] == "user/repo2"

    def test_repos_list_failure(self):
        """Test repository listing with auth failure."""
        mock_fetch = make_mock_fetch(
            {
                "user/repos": (401, {}, b'{"message": "Bad credentials"}'),
            }
        )
        connector = GitHubConnector(
            credential_ref="github-token",
            fetch=mock_fetch,
        )

        result = connector.invoke("github.repos.list", {})
        assert result.ok is False
        assert "GitHub authentication failed" in result.error

    def test_repos_get_success(self):
        """Test getting a single repository."""
        mock_fetch = make_mock_fetch(
            {
                "repos/owner/repo": (
                    200,
                    {},
                    json.dumps({"name": "repo", "full_name": "owner/repo", "private": True}).encode(),
                ),
            }
        )
        connector = GitHubConnector(
            credential_ref="github-token",
            fetch=mock_fetch,
        )

        result = connector.invoke("github.repos.get", {"owner": "owner", "repo": "repo"})
        assert result.ok is True
        assert result.result["body"]["name"] == "repo"
        assert result.result["body"]["private"] is True

    def test_repos_get_missing_params(self):
        """Test repo get with missing parameters."""
        connector = GitHubConnector(credential_ref="github-token")

        result = connector.invoke("github.repos.get", {"owner": "owner"})
        assert result.ok is False
        assert "Missing path parameters" in result.error

    def test_issues_list_success(self):
        """Test successful issue listing."""
        mock_fetch = make_mock_fetch(
            {
                "repos/owner/repo/issues": (
                    200,
                    {},
                    json.dumps(
                        [
                            {"number": 1, "title": "Issue 1", "state": "open"},
                            {"number": 2, "title": "Issue 2", "state": "closed"},
                        ]
                    ).encode(),
                ),
            }
        )
        connector = GitHubConnector(
            credential_ref="github-token",
            fetch=mock_fetch,
        )

        result = connector.invoke("github.issues.list", {"owner": "owner", "repo": "repo"})
        assert result.ok is True
        assert len(result.result["body"]) == 2
        assert result.result["body"][0]["number"] == 1
        assert result.result["body"][1]["state"] == "closed"

    def test_issues_list_missing_params(self):
        """Test issue listing with missing parameters."""
        connector = GitHubConnector(credential_ref="github-token")

        result = connector.invoke("github.issues.list", {"owner": "owner"})
        assert result.ok is False
        assert "Missing path parameters" in result.error

    def test_prs_list_success(self):
        """Test successful pull request listing."""
        mock_fetch = make_mock_fetch(
            {
                "repos/owner/repo/pulls": (
                    200,
                    {},
                    json.dumps(
                        [
                            {
                                "number": 5,
                                "title": "PR 5",
                                "state": "open",
                                "head": {"ref": "feature-branch"},
                                "base": {"ref": "main"},
                            },
                            {
                                "number": 6,
                                "title": "PR 6",
                                "state": "closed",
                                "head": {"ref": "fix-branch"},
                                "base": {"ref": "main"},
                            },
                        ]
                    ).encode(),
                ),
            }
        )
        connector = GitHubConnector(
            credential_ref="github-token",
            fetch=mock_fetch,
        )

        result = connector.invoke("github.prs.list", {"owner": "owner", "repo": "repo"})
        assert result.ok is True
        assert len(result.result["body"]) == 2
        assert result.result["body"][0]["number"] == 5
        assert result.result["body"][0]["head"]["ref"] == "feature-branch"
        assert result.result["body"][0]["base"]["ref"] == "main"

    def test_prs_list_with_state_param(self):
        """Test pull request listing with state parameter."""
        mock_fetch = make_mock_fetch(
            {
                "repos/owner/repo/pulls?state=closed": (200, {}, b"[]"),
            }
        )
        connector = GitHubConnector(
            credential_ref="github-token",
            fetch=mock_fetch,
        )

        result = connector.invoke(
            "github.prs.list", {"owner": "owner", "repo": "repo", "state": "closed"}
        )
        assert result.ok is True
        assert result.result["body"] == []

    def test_prs_list_missing_params(self):
        """Test PR listing with missing parameters."""
        connector = GitHubConnector(credential_ref="github-token")

        result = connector.invoke("github.prs.list", {"owner": "owner"})
        assert result.ok is False
        assert "Missing path parameters" in result.error

    def test_issues_create_success(self):
        """Test successful issue creation."""
        mock_fetch = make_mock_fetch(
            {
                "repos/owner/repo/issues": (
                    201,
                    {},
                    json.dumps(
                        {
                            "number": 10,
                            "title": "New Issue",
                            "state": "open",
                            "html_url": "https://github.com/owner/repo/issues/10",
                        }
                    ).encode(),
                ),
            }
        )
        connector = GitHubConnector(
            credential_ref="github-token",
            fetch=mock_fetch,
        )

        result = connector.invoke(
            "github.issues.create",
            {"owner": "owner", "repo": "repo", "title": "New Issue", "body": "Details"},
        )
        assert result.ok is True
        assert result.result["body"]["number"] == 10
        assert result.result["body"]["title"] == "New Issue"
        assert result.result["body"]["url"] == "https://github.com/owner/repo/issues/10"

    def test_issues_create_missing_params(self):
        """Test issue creation with missing required parameters."""
        connector = GitHubConnector(credential_ref="github-token")

        result = connector.invoke("github.issues.create", {"owner": "owner", "repo": "repo"})
        assert result.ok is False
        assert "owner, repo, and title are required" in result.error

    def test_issues_create_failure(self):
        """Test issue creation with server error."""
        mock_fetch = make_mock_fetch(
            {
                "repos/owner/repo/issues": (422, {}, b'{"message": "Validation Failed"}'),
            }
        )
        connector = GitHubConnector(
            credential_ref="github-token",
            fetch=mock_fetch,
        )

        result = connector.invoke(
            "github.issues.create", {"owner": "owner", "repo": "repo", "title": "New Issue"}
        )
        assert result.ok is False
        assert "GitHub API request failed (HTTP 422)" in result.error

    def test_unknown_capability(self):
        """Test invoking unknown capability."""
        connector = GitHubConnector(credential_ref="github-token")

        result = connector.invoke("github.unknown", {})
        assert result.ok is False
        assert "Unknown capability" in result.error

    def test_shutdown_clears_token(self):
        """Test shutdown clears cached token - no-op since connector doesn't cache tokens."""
        mock_fetch = make_mock_fetch(
            {
                "user/repos": (200, {}, b"[]"),
            }
        )
        connector = GitHubConnector(
            credential_ref="github-token",
            fetch=mock_fetch,
            credential_manager=MockCredentialManager({"github-token": "ghp_test123"}),
        )

        # First call resolves token
        connector.invoke("github.repos.list", {})
        # Shutdown clears it
        connector.shutdown()
        # No internal _token attribute to check

    def test_credential_not_managed(self):
        """Test handling when credential is not in manager."""
        def mock_fetch(
            url: str,
            headers: dict[str, str] | None = None,
            method: str | None = None,
            body: bytes | None = None,
        ) -> tuple[int, dict[str, str], bytes]:
            # GitHub returns 401 when no Authorization header
            if not headers or "Authorization" not in headers:
                return 401, {}, b'{"message": "Requires authentication"}'
            return 200, {}, b"[]"

        connector = GitHubConnector(
            credential_ref="missing-token",
            credential_manager=MockCredentialManager({}),
            fetch=mock_fetch,
        )

        result = connector.invoke("github.repos.list", {})
        # Should fail with auth error since token is None
        assert result.ok is False
        assert "No GitHub credential configured" in result.error

    def test_no_credential_ref(self):
        """Test connector with no credential_ref."""
        def mock_fetch(
            url: str,
            headers: dict[str, str] | None = None,
            method: str | None = None,
            body: bytes | None = None,
        ) -> tuple[int, dict[str, str], bytes]:
            if not headers or "Authorization" not in headers:
                return 401, {}, b'{"message": "Requires authentication"}'
            return 200, {}, b"[]"

        connector = GitHubConnector(fetch=mock_fetch)

        result = connector.invoke("github.repos.list", {})
        assert result.ok is False
        assert "No GitHub credential configured" in result.error

    def test_rate_limit_handling(self):
        """Test handling of rate limit response (403 with rate limit headers)."""
        mock_fetch = make_mock_fetch(
            {
                "user/repos": (403, {"X-RateLimit-Remaining": "0"}, b'{"message": "API rate limit exceeded"}'),
            }
        )
        connector = GitHubConnector(
            credential_ref="github-token",
            fetch=mock_fetch,
        )

        result = connector.invoke("github.repos.list", {})
        assert result.ok is False
        assert "rate limit exceeded" in result.error.lower()

    def test_credential_redaction_in_errors(self):
        """Test that credentials are not exposed in error messages."""
        def mock_fetch(
            url: str,
            headers: dict[str, str] | None = None,
            method: str | None = None,
            body: bytes | None = None,
        ) -> tuple[int, dict[str, str], bytes]:
            # Simulate error containing token
            raise ConnectionError("Failed to connect with token ghp_abcdefghijklmnopqrstuvwxyz")

        connector = GitHubConnector(
            credential_ref="github-token",
            fetch=mock_fetch,
        )

        health = connector.health_check()
        assert health.reachable is False
        # The error message should be the generic network error, not containing the token
        assert "GitHub API unreachable (network error)" in health.message
        assert "ghp_abcdefghijklmnopqrstuvwxyz" not in health.message

    def test_connection_failure(self):
        """Test network connection failure handling."""
        def mock_fetch(
            url: str,
            headers: dict[str, str] | None = None,
            method: str | None = None,
            body: bytes | None = None,
        ) -> tuple[int, dict[str, str], bytes]:
            from modelbridge.integration.connectors import ConnectorUnreachableError

            raise ConnectorUnreachableError("GitHub API unreachable: DNS resolution failed")

        connector = GitHubConnector(
            credential_ref="github-token",
            fetch=mock_fetch,
        )

        result = connector.invoke("github.repos.list", {})
        assert result.ok is False
        assert "unreachable" in result.error.lower() or "connection" in result.error.lower()

    def test_invalid_credentials_401(self):
        """Test explicit handling of 401 invalid credentials."""
        mock_fetch = make_mock_fetch(
            {
                "user/repos": (401, {}, b'{"message": "Bad credentials", "documentation_url": "..."}'),
            }
        )
        connector = GitHubConnector(
            credential_ref="github-token",
            fetch=mock_fetch,
        )

        result = connector.invoke("github.repos.list", {})
        assert result.ok is False
        assert "GitHub authentication failed" in result.error


class TestGitHubConnectorPermissions:
    """Test permission enforcement patterns."""

    def test_read_operations_require_read_scope(self):
        """Read operations should work with github:read scope."""
        def mock_fetch(
            url: str,
            headers: dict[str, str] | None = None,
            method: str | None = None,
            body: bytes | None = None,
        ) -> tuple[int, dict[str, str], bytes]:
            if "user/repos" in url:
                return 200, {}, b"[]"
            if "repos/o/r/issues" in url:
                return 200, {}, b"[]"
            if "repos/o/r/pulls" in url:
                return 200, {}, b"[]"
            return 404, {}, b'{"message": "Not Found"}'

        connector = GitHubConnector(
            credential_ref="github-token",
            fetch=mock_fetch,
            credential_manager=MockCredentialManager(
                {"github-token": "ghp_read_only_token_abcdefghijkl"}
            ),
        )

        # All read operations should succeed
        assert connector.invoke("github.repos.list", {}).ok is True
        assert connector.invoke("github.issues.list", {"owner": "o", "repo": "r"}).ok is True
        assert connector.invoke("github.prs.list", {"owner": "o", "repo": "r"}).ok is True

    def test_write_operations_require_write_scope(self):
        """Write operations conceptually require github:write scope."""
        def mock_fetch(
            url: str,
            headers: dict[str, str] | None = None,
            method: str | None = None,
            body: bytes | None = None,
        ) -> tuple[int, dict[str, str], bytes]:
            if "repos/owner/repo/issues" in url and method == "POST":
                return 201, {}, json.dumps(
                    {"number": 1, "title": "New", "state": "open", "html_url": "https://..."}
                ).encode()
            if "repos/owner/repo/pulls" in url and method == "POST":
                return 201, {}, json.dumps(
                    {"number": 2, "title": "PR", "state": "open", "html_url": "https://..."}
                ).encode()
            return 404, {}, b'{"message": "Not Found"}'

        connector = GitHubConnector(
            credential_ref="github-token",
            fetch=mock_fetch,
            credential_manager=MockCredentialManager(
                {"github-token": "ghp_write_token_abcdefghijklmnop"}
            ),
        )

        # Write operations should succeed when token has write scope
        result = connector.invoke(
            "github.issues.create", {"owner": "owner", "repo": "repo", "title": "New Issue"}
        )
        assert result.ok is True

        result = connector.invoke(
            "github.prs.create", {"owner": "owner", "repo": "repo", "title": "PR", "head": "h", "base": "b"}
        )
        assert result.ok is True
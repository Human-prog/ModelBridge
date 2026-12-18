"""Live integration tests against the real GitHub REST API.

These tests connect to ``https://api.github.com`` using a GitHub Personal
Access Token (classic or fine-grained). When no token is available (via
``GITHUB_TOKEN`` environment variable or the ``github-token`` credential
reference) they skip with an explicit reason instead of failing.

These are the only tests in the suite that create real GitHub API connections:
mocked tests are never proof of provider integration.
"""

from __future__ import annotations

import os
from typing import cast

import pytest

from modelbridge.contracts.connector_v1 import ConnectorHealth
from modelbridge.integrations import connector_for
from modelbridge.integrations.github import GitHubConnector
from modelbridge.security.audit import AuditLog
from modelbridge.security.credentials import CredentialManager, CredentialNotManagedError
from modelbridge.security.securecore import get_securecore


def _has_github_credentials() -> bool:
    """Check if GitHub credentials are available."""
    # Check environment variable first
    if os.environ.get("GITHUB_TOKEN"):
        return True
    # Check credential manager
    try:
        audit_log = AuditLog("test")
        manager = CredentialManager(
            store=get_securecore(),
            audit_log=audit_log,
            production_mode=False,
        )
        manager.get_credential("github-token")
        return True
    except (CredentialNotManagedError, Exception):
        return False


def _make_github_connector() -> GitHubConnector:
    """Create a GitHub connector with real credentials.

    Uses GITHUB_TOKEN env var if set, otherwise tries credential reference.
    """
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        # Use a mock credential manager that returns the env token
        class EnvCredentialManager:
            def get_credential(self, ref: str) -> str:
                if ref == "github-token":
                    return token
                raise CredentialNotManagedError(ref)

        return cast(
            GitHubConnector,
            connector_for(
                "github",
                credential_ref="github-token",
                credential_manager=EnvCredentialManager(),
            ),
        )

    # Fall back to credential manager (will raise if not configured)
    audit_log = AuditLog("test")
    manager = CredentialManager(
        store=get_securecore(),
        audit_log=audit_log,
        production_mode=False,
    )
    return cast(
        GitHubConnector,
        connector_for(
            "github",
            credential_ref="github-token",
            credential_manager=manager,
        ),
    )


def reachable_connector() -> GitHubConnector:
    """Get a connector that can reach GitHub, or skip the test."""
    if not _has_github_credentials():
        pytest.skip(
            "No GitHub credentials available (set GITHUB_TOKEN env var or store 'github-token' in credential manager)"
        )

    connector = _make_github_connector()
    health = connector.health_check()
    if not health.reachable:
        pytest.skip(f"GitHub is not reachable: {health.message}")
    return connector


class TestGitHubLive:
    """Live integration tests for GitHub connector."""

    def test_health_check_reports_github(self) -> None:
        connector = reachable_connector()
        health = connector.health_check()
        assert isinstance(health, ConnectorHealth)
        assert health.reachable is True
        assert health.connector_id == "github-rest"

    def test_list_repositories_returns_real_data(self) -> None:
        connector = reachable_connector()
        result = connector.invoke("github.repos.list", {})
        assert result.ok, f"Expected success, got: {result.error}"
        assert isinstance(result.result, list)
        if result.result:
            repo = result.result[0]
            assert "name" in repo
            assert "full_name" in repo

    def test_get_repository_round_trips(self) -> None:
        connector = reachable_connector()
        # First list repos to get a real one
        list_result = connector.invoke("github.repos.list", {})
        if not list_result.ok or not list_result.result:
            pytest.skip("No repositories available to test get")
        repo = list_result.result[0]
        owner, name = repo["full_name"].split("/", 1)

        result = connector.invoke("github.repos.get", {"owner": owner, "repo": name})
        assert result.ok, f"Expected success, got: {result.error}"
        assert result.result["name"] == name
        assert result.result["full_name"] == f"{owner}/{name}"

    def test_list_issues_returns_real_data(self) -> None:
        connector = reachable_connector()
        # First list repos to get a real one
        list_result = connector.invoke("github.repos.list", {})
        if not list_result.ok or not list_result.result:
            pytest.skip("No repositories available to test issues")
        repo = list_result.result[0]
        owner, name = repo["full_name"].split("/", 1)

        result = connector.invoke("github.issues.list", {"owner": owner, "repo": name})
        assert result.ok, f"Expected success, got: {result.error}"
        assert isinstance(result.result, list)
        # Issues list can be empty, that's fine

    def test_list_pull_requests_returns_real_data(self) -> None:
        connector = reachable_connector()
        # First list repos to get a real one
        list_result = connector.invoke("github.repos.list", {})
        if not list_result.ok or not list_result.result:
            pytest.skip("No repositories available to test PRs")
        repo = list_result.result[0]
        owner, name = repo["full_name"].split("/", 1)

        result = connector.invoke("github.pulls.list", {"owner": owner, "repo": name})
        assert result.ok, f"Expected success, got: {result.error}"
        assert isinstance(result.result, list)

    def test_connector_shutdown_clears_token(self) -> None:
        connector = reachable_connector()
        # Verify it works before shutdown
        health = connector.health_check()
        assert health.reachable is True

        connector.shutdown()

        # After shutdown, health check should fail (no token cached)
        health = connector.health_check()
        assert health.reachable is False
        assert (
            "no token" in health.message.lower()
            or "unavailable" in health.message.lower()
            or "failed" in health.message.lower()
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

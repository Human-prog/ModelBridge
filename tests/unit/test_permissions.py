"""Unit tests for permissions module (Phase 15)."""

from __future__ import annotations

from pathlib import Path

import pytest

from modelbridge.permissions import (
    AuthorizationEngine,
    AuthorizationRequest,
    Permission,
    PostureCheck,
    Scope,
    check_filesystem_readonly,
    check_network_access,
    check_os_interface,
    posture_diagnostics,
)


class TestAuthorizationEngine:
    def test_default_policy_allows_read(self) -> None:
        engine = AuthorizationEngine()
        request = AuthorizationRequest(
            action="models.list",
            scopes={Scope.READ},
            caller="cli",
        )
        record = engine.authorize(request)
        assert record.decision == Permission.ALLOW
        assert record.approved_by == "policy"

    def test_default_policy_asks_for_write(self) -> None:
        engine = AuthorizationEngine()
        request = AuthorizationRequest(
            action="profile.switch",
            scopes={Scope.WRITE},
            caller="cli",
        )
        with pytest.raises(PermissionError):
            engine.authorize(request)

    def test_default_policy_denies_without_scopes(self) -> None:
        engine = AuthorizationEngine()
        request = AuthorizationRequest(
            action="secret.rotate",
            scopes={Scope.CREDENTIAL},
            caller="api",
        )
        with pytest.raises(PermissionError):
            engine.authorize(request)

    def test_registered_policy_allow(self) -> None:
        engine = AuthorizationEngine()
        engine.register_policy("custom.action", Permission.ALLOW, {Scope.READ})
        request = AuthorizationRequest(
            action="custom.action",
            scopes={Scope.READ},
            caller="cli",
        )
        record = engine.authorize(request)
        assert record.decision == Permission.ALLOW

    def test_registered_policy_deny(self) -> None:
        engine = AuthorizationEngine()
        engine.register_policy("dangerous.action", Permission.DENY)
        request = AuthorizationRequest(
            action="dangerous.action",
            scopes={Scope.ADMIN},
            caller="api",
        )
        with pytest.raises(PermissionError):
            engine.authorize(request)

    def test_scope_mismatch_denies(self) -> None:
        engine = AuthorizationEngine()
        engine.register_policy("scoped.action", Permission.ALLOW, {Scope.ADMIN})
        request = AuthorizationRequest(
            action="scoped.action",
            scopes={Scope.READ},  # Missing ADMIN scope
            caller="cli",
        )
        with pytest.raises(PermissionError):
            engine.authorize(request)

    def test_ask_requires_approval(self) -> None:
        engine = AuthorizationEngine()
        engine.register_policy("ask.action", Permission.ASK, {Scope.READ})
        request = AuthorizationRequest(
            action="ask.action",
            scopes={Scope.READ},
            caller="cli",
        )
        with pytest.raises(PermissionError):
            engine.authorize(request)
        # Approve the pending request
        record = engine.approve_request("ask.action", approved_by="user")
        assert record is not None
        assert record.decision == Permission.ALLOW
        assert record.approved_by == "user"

    def test_revoke_approval(self) -> None:
        engine = AuthorizationEngine()
        engine.register_policy("revoke.action", Permission.ALLOW, {Scope.READ})
        request = AuthorizationRequest(
            action="revoke.action",
            scopes={Scope.READ},
            caller="cli",
        )
        engine.authorize(request)
        assert engine.revoke_approval("revoke.action") is True
        assert engine.revoke_approval("revoke.action") is False  # Already revoked

    def test_check_authorization_returns_decision(self) -> None:
        engine = AuthorizationEngine()
        request = AuthorizationRequest(
            action="test.action",
            scopes={Scope.READ},
            caller="cli",
        )
        decision = engine.check_authorization(request)
        assert decision == Permission.ALLOW

    def test_get_approvals_returns_all(self) -> None:
        engine = AuthorizationEngine()
        request = AuthorizationRequest(
            action="list.action",
            scopes={Scope.READ},
            caller="cli",
        )
        engine.authorize(request)
        approvals = engine.get_approvals()
        assert len(approvals) == 1
        assert approvals[0].request.action == "list.action"

    def test_persistence_round_trip(self, tmp_path: Path) -> None:
        approvals_path = tmp_path / "approvals.json"
        engine1 = AuthorizationEngine(approvals_path=approvals_path)
        engine1.register_policy("persist.action", Permission.ALLOW, {Scope.READ})
        request = AuthorizationRequest(
            action="persist.action",
            scopes={Scope.READ},
            caller="cli",
        )
        engine1.authorize(request)
        assert len(engine1.get_approvals()) == 1

        # Create a new engine from the same file
        engine2 = AuthorizationEngine(approvals_path=approvals_path)
        approvals = engine2.get_approvals()
        assert len(approvals) == 1
        assert approvals[0].request.action == "persist.action"


class TestPostureCheck:
    def test_check_filesystem_readonly(self, tmp_path: Path) -> None:
        check = check_filesystem_readonly(tmp_path)
        assert isinstance(check, PostureCheck)
        assert check.check_name == "filesystem_readonly"
        assert isinstance(check.passed, bool)
        assert check.cannot_see != ""

    def test_posture_diagnostics_structure(self) -> None:
        result = posture_diagnostics()
        assert "platform" in result
        assert "python_version" in result
        assert "checks" in result
        assert "all_passed" in result
        assert result["no_kernel_driver"] is True
        assert result["no_malware_guarantee"] is True
        assert result["read_only"] is True
        for check in result["checks"]:
            assert "check_name" in check
            assert "passed" in check
            assert "details" in check
            assert "cannot_see" in check

    def test_check_network_access(self) -> None:
        check = check_network_access("127.0.0.1", 11434, timeout=0.1)
        assert isinstance(check, PostureCheck)
        assert check.check_name == "network_access"
        assert isinstance(check.passed, bool)

    def test_check_os_interface(self) -> None:
        check = check_os_interface("kernel")
        assert isinstance(check, PostureCheck)
        assert check.check_name == "os_interface:kernel"
        assert isinstance(check.passed, bool)
        assert check.cannot_see != ""

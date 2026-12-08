"""CLI tests for ``modelbridge serve``.

The command is tested with injected server doubles: starting the real servers is
covered by ``test_api.py`` and ``test_dashboard.py``.  The blocking wait is
replaced with a ``KeyboardInterrupt`` so the command returns and its cleanup
(``stop`` in reverse order) can be asserted.
"""

from __future__ import annotations

import os
import threading
from typing import Any

import pytest

from modelbridge.cli import app
from modelbridge.dashboard import DASHBOARD_HOST
from modelbridge.security.tls import MTLSConfig
from tests.fixtures.cli_harness import plain, runner


class _InterruptEvent:
    def wait(self) -> None:
        raise KeyboardInterrupt


def _patch_waiter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(threading, "Event", lambda: _InterruptEvent())


def _install_servers(
    monkeypatch: pytest.MonkeyPatch, calls: list[tuple[str, str, dict[str, Any]]]
) -> None:
    class FakeAPI:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs
            self.port = 12345
            calls.append(("api", "init", kwargs))

        def start(self) -> None:
            calls.append(("api", "start", {}))

        def stop(self) -> None:
            calls.append(("api", "stop", {}))

    class FakeDashboard:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs
            self.port = 12346
            calls.append(("dashboard", "init", kwargs))

        def start(self) -> None:
            calls.append(("dashboard", "start", {}))

        def stop(self) -> None:
            calls.append(("dashboard", "stop", {}))

    monkeypatch.setattr("modelbridge.cli.LocalAPIServer", FakeAPI)
    monkeypatch.setattr("modelbridge.cli.LocalDashboard", FakeDashboard)


def test_serve_starts_both_servers_and_stops_them_in_reverse_order(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    calls: list[tuple[str, str, dict[str, Any]]] = []
    _install_servers(monkeypatch, calls)
    _patch_waiter(monkeypatch)
    _set_config_dir(monkeypatch, tmp_path)

    result = runner.invoke(app, ["serve"])

    assert result.exit_code == 0, result.output
    assert [name for name, action, _ in calls if action in ("start", "stop")] == [
        "api",
        "dashboard",
        "dashboard",
        "api",
    ]
    output = plain(result.output)
    assert "API: http://127.0.0.1:12345" in output
    assert "Dashboard: http://127.0.0.1:12346" in output


def test_serve_no_dashboard_skips_the_dashboard(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    calls: list[tuple[str, str, dict[str, Any]]] = []
    _install_servers(monkeypatch, calls)
    _patch_waiter(monkeypatch)
    _set_config_dir(monkeypatch, tmp_path)

    result = runner.invoke(app, ["serve", "--no-dashboard"])

    assert result.exit_code == 0, result.output
    assert all(name != "dashboard" for name, _action, _kwargs in calls)
    assert "Dashboard:" not in plain(result.output)


def test_serve_keeps_dashboard_loopback_when_api_is_remote(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    calls: list[tuple[str, str, dict[str, Any]]] = []
    _install_servers(monkeypatch, calls)
    _patch_waiter(monkeypatch)
    _set_config_dir(monkeypatch, tmp_path)

    result = runner.invoke(
        app,
        [
            "serve",
            "--host",
            "0.0.0.0",  # noqa: S104 - exercising explicit opt-in
            "--port",
            "9000",
            "--dashboard-port",
            "9001",
            "--allow-remote",
        ],
    )

    assert result.exit_code == 0, result.output
    api_init = next(kwargs for name, action, kwargs in calls if name == "api" and action == "init")
    dashboard_init = next(
        kwargs for name, action, kwargs in calls if name == "dashboard" and action == "init"
    )
    mtls_config = api_init.pop("mtls_config")
    totp_enabled = api_init.pop("totp_enabled")
    totp_secrets = api_init.pop("totp_secrets")
    assert isinstance(mtls_config, MTLSConfig)
    assert mtls_config.enabled is False
    assert totp_enabled is False
    assert totp_secrets == {}
    assert api_init == {
        "host": "0.0.0.0",  # noqa: S104
        "port": 9000,
        "allow_remote": True,
        "production_mode": True,
        "audit_retention_days": 90,
        "token_rotation_interval_seconds": 86400,
        "token_grace_period_seconds": 3600,
        "require_request_signing": False,
        "signing_secret": None,
    }
    assert dashboard_init["host"] == DASHBOARD_HOST
    assert dashboard_init["port"] == 9001
    assert "allow_remote" not in dashboard_init
    assert f"Dashboard: http://{DASHBOARD_HOST}:12346" in plain(result.output)


def test_dashboard_command_does_not_offer_remote_bind_option() -> None:
    result = runner.invoke(app, ["dashboard", "--help"])

    assert result.exit_code == 0, result.output
    assert "--allow-remote" not in plain(result.output)


def test_serve_start_failure_is_reported_without_stopping_unstarted_servers(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    calls: list[tuple[str, str, dict[str, Any]]] = []

    class FailingAPI:
        def __init__(self, **kwargs: Any) -> None:
            self.port = 1
            calls.append(("api", "init", kwargs))

        def start(self) -> None:
            raise OSError("address already in use")

        def stop(self) -> None:
            calls.append(("api", "stop", {}))

    monkeypatch.setattr("modelbridge.cli.LocalAPIServer", FailingAPI)
    _patch_waiter(monkeypatch)
    _set_config_dir(monkeypatch, tmp_path)

    result = runner.invoke(app, ["serve"])

    assert result.exit_code == 1
    assert "cannot start the local server" in plain(result.output)
    assert "address already in use" in plain(result.output)
    assert all(action != "stop" for _name, action, _kwargs in calls)


# --- PID lifecycle tests (Milestone 1) ---


def _set_config_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    monkeypatch.setenv("MODELBRIDGE_CONFIG_DIR", str(tmp_path))


def test_serve_refuses_duplicate_startup_when_valid_instance_exists(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    """A live ModelBridge PID in the pid file must block a duplicate serve."""
    calls: list[tuple[str, str, dict[str, Any]]] = []
    _install_servers(monkeypatch, calls)
    _patch_waiter(monkeypatch)
    _set_config_dir(monkeypatch, tmp_path)

    # Write a pid file pointing to this test process (alive).
    pid_path = tmp_path / "server.pid"
    pid_path.write_text(str(os.getpid()), encoding="utf-8")

    # Simulate a valid ModelBridge instance owning the pid file.
    monkeypatch.setattr("modelbridge.cli.shared._is_modelbridge_process", lambda pid: True)
    monkeypatch.setattr("modelbridge.cli.serve._is_modelbridge_process", lambda pid: True)

    result = runner.invoke(app, ["serve"])
    assert result.exit_code == 1
    output = plain(result.output)
    assert "already running" in output
    assert "refusing to start a duplicate" in output
    # No servers were started.
    assert not any(action == "start" for _name, action, _kwargs in calls)
    # The pid file is untouched (not ours to remove).
    assert pid_path.exists()


def test_serve_cleans_stale_pid_file_and_starts(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    """A stale pid file (dead process) is removed before startup proceeds."""
    calls: list[tuple[str, str, dict[str, Any]]] = []
    _install_servers(monkeypatch, calls)
    _patch_waiter(monkeypatch)
    _set_config_dir(monkeypatch, tmp_path)

    # Write a pid file pointing to a definitely-dead PID.
    pid_path = tmp_path / "server.pid"
    pid_path.write_text("999999", encoding="utf-8")

    result = runner.invoke(app, ["serve"])
    assert result.exit_code == 0, result.output
    # Stale pid file was cleaned up; server started normally.
    assert not pid_path.exists()
    assert any(action == "start" for _name, action, _kwargs in calls)


def test_remove_pid_file_if_owned_only_removes_own_pid(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    """_remove_pid_file_if_owned must not delete a pid file owned by another process."""
    from modelbridge.cli.shared import _remove_pid_file_if_owned

    monkeypatch.setenv("MODELBRIDGE_CONFIG_DIR", str(tmp_path))
    pid_path = tmp_path / "server.pid"
    # A pid file written by a different PID.
    pid_path.write_text("12345", encoding="utf-8")

    _remove_pid_file_if_owned()
    # File must still exist — we don't own it.
    assert pid_path.exists()


def test_remove_pid_file_if_owned_removes_own_pid(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    """_remove_pid_file_if_owned removes the pid file when it matches this process."""
    from modelbridge.cli.shared import _remove_pid_file_if_owned

    monkeypatch.setenv("MODELBRIDGE_CONFIG_DIR", str(tmp_path))
    pid_path = tmp_path / "server.pid"
    pid_path.write_text(str(os.getpid()), encoding="utf-8")

    _remove_pid_file_if_owned()
    assert not pid_path.exists()


def test_kill_refuses_unrelated_process(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    """The kill command must not signal a process that is not ModelBridge."""

    monkeypatch.setenv("MODELBRIDGE_CONFIG_DIR", str(tmp_path))
    pid_path = tmp_path / "server.pid"
    # Point at this test process but make is_modelbridge_process return False.
    pid_path.write_text(str(os.getpid()), encoding="utf-8")

    monkeypatch.setattr("modelbridge.cli.serve._is_modelbridge_process", lambda pid: False)

    result = runner.invoke(app, ["kill"])
    assert result.exit_code == 1
    output = plain(result.output)
    assert "not a ModelBridge process" in output
    assert "refusing to signal an unrelated process" in output
    # The pid file must still exist — we did not remove it.
    assert pid_path.exists()

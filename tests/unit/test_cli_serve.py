"""CLI tests for ``modelbridge serve``.

The command is tested with injected server doubles: starting the real servers is
covered by ``test_api.py`` and ``test_dashboard.py``.  The blocking wait is
replaced with a ``KeyboardInterrupt`` so the command returns and its cleanup
(``stop`` in reverse order) can be asserted.
"""

from __future__ import annotations

import threading
from typing import Any

import pytest

from modelbridge.cli import app
from modelbridge.dashboard import DASHBOARD_HOST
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
) -> None:
    calls: list[tuple[str, str, dict[str, Any]]] = []
    _install_servers(monkeypatch, calls)
    _patch_waiter(monkeypatch)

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
) -> None:
    calls: list[tuple[str, str, dict[str, Any]]] = []
    _install_servers(monkeypatch, calls)
    _patch_waiter(monkeypatch)

    result = runner.invoke(app, ["serve", "--no-dashboard"])

    assert result.exit_code == 0, result.output
    assert all(name != "dashboard" for name, _action, _kwargs in calls)
    assert "Dashboard:" not in plain(result.output)


def test_serve_keeps_dashboard_loopback_when_api_is_remote(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, str, dict[str, Any]]] = []
    _install_servers(monkeypatch, calls)
    _patch_waiter(monkeypatch)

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
    assert api_init == {"host": "0.0.0.0", "port": 9000, "allow_remote": True}  # noqa: S104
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

    result = runner.invoke(app, ["serve"])

    assert result.exit_code == 1
    assert "cannot start the local server" in plain(result.output)
    assert "address already in use" in plain(result.output)
    assert all(action != "stop" for _name, action, _kwargs in calls)

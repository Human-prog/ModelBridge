"""Tests for the marketplace CLI (typer CliRunner with mocked urllib)."""

from __future__ import annotations

import json
from typing import Any
from urllib.request import Request

import pytest
from typer.testing import CliRunner

from modelbridge.plugins.marketplace.cli import app as cli_app


class _FakeResponse:
    def __init__(self, payload: dict[str, Any], status: int = 200) -> None:
        self._payload = payload
        self.status = status

    def read(self) -> bytes:
        return json.dumps(self._payload).encode()

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: Any) -> None:
        return None


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def test_revoke_license_reports_success(runner: CliRunner, monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def fake_urlopen(req: Request, timeout: float = 5.0) -> _FakeResponse:
        assert req.method == "POST"
        assert req.header_items()  # Content-Type header set
        captured["body"] = (
            json.loads(req.data.decode())
            if isinstance(req.data, (bytes, bytearray)) and req.data
            else {}
        )
        return _FakeResponse({"revoked": True})

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    result = runner.invoke(cli_app, ["revoke", "lic_abc_123"])

    assert result.exit_code == 0, result.output
    assert captured["body"] == {"license_key": "lic_abc_123"}
    assert "revoked" in result.output.lower()
    assert "✅" in result.output


def test_revoke_license_reports_not_found(
    runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_urlopen(req: Request, timeout: float = 5.0) -> _FakeResponse:
        return _FakeResponse({"revoked": False})

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    result = runner.invoke(cli_app, ["revoke", "does-not-exist"])

    assert result.exit_code == 1, result.output
    assert "not found" in result.output.lower()


def test_revoke_license_handles_network_error(
    runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(req: Request, timeout: float = 5.0) -> _FakeResponse:
        raise OSError("connection refused")

    monkeypatch.setattr("urllib.request.urlopen", boom)

    result = runner.invoke(cli_app, ["revoke", "lic_abc_123"])

    assert result.exit_code == 1, result.output
    assert "Revoke failed" in result.output

"""Loopback-first default binding for the local API server.

Unit test only: no socket is opened and no network call is made.
"""

from __future__ import annotations

from pathlib import Path

from modelbridge.api.server import DEFAULT_HOST, DEFAULT_PORT, LocalAPIServer


def test_default_bind_is_loopback(tmp_path: Path) -> None:
    server = LocalAPIServer(audit_path=tmp_path / "audit.log")
    assert server.host == DEFAULT_HOST == "127.0.0.1"
    assert server.port == DEFAULT_PORT == 8765
    assert server.allow_remote is False


def test_remote_binding_requires_explicit_opt_in(tmp_path: Path) -> None:
    # ``allow_remote`` is an explicit opt-in flag; the default host stays
    # loopback unless the caller supplies a different host.
    server = LocalAPIServer(allow_remote=True, audit_path=tmp_path / "audit.log")
    assert server.allow_remote is True
    assert server.host == DEFAULT_HOST == "127.0.0.1"

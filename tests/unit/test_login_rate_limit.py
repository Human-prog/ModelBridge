"""Regression tests for per-IP login rate limiting.

The important property is asymmetric: failed logins consume the per-IP
budget, but successful logins do not. Otherwise a shared NAT/office IP with
a handful of typos could lock out every legitimate user behind it.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from contextlib import contextmanager

import pytest

from modelbridge.api.server import LocalAPIServer
from modelbridge.auth.service import AuthService, RateLimitError
from modelbridge.persistence.storage import StorageEngine


def _make_service(tmp_path) -> AuthService:
    return AuthService(storage_engine=StorageEngine(state_dir=tmp_path / "storage"))


def _signup(service: AuthService, email: str, password: str):
    account, _ = service.signup(email, password)
    return account


def test_successful_logins_do_not_consume_ip_budget(tmp_path) -> None:
    """A success after failures must not itself count as an attempt."""
    service = _make_service(tmp_path)
    ip = "203.0.113.10"

    account_a = _signup(service, "alice@example.com", "correct-horse-battery-1")
    account_b = _signup(service, "bob@example.com", "correct-horse-battery-2")

    # 4 failures on A, then a success. The success must not consume budget.
    for _ in range(4):
        assert service.login(account_a.email, "wrong-password", client_ip=ip)[0] is None
    assert service.login(account_a.email, "correct-horse-battery-1", client_ip=ip)[0] is not None

    # 4 more failures => 8 failures total. A separate account keeps each
    # account below its own lock threshold.
    for _ in range(4):
        assert service.login(account_b.email, "wrong-password", client_ip=ip)[0] is None

    # Three successes follow: if successes consumed budget, the third would
    # be the 11th call and must be rate-limited.
    assert service.login(account_b.email, "correct-horse-battery-2", client_ip=ip)[0] is not None
    assert service.login(account_b.email, "correct-horse-battery-2", client_ip=ip)[0] is not None
    assert service.login(account_b.email, "correct-horse-battery-2", client_ip=ip)[0] is not None


def test_login_failures_raise_rate_limit_error(tmp_path) -> None:
    """The per-IP budget eventually rejects further attempts."""
    service = _make_service(tmp_path)
    ip = "203.0.113.20"
    account = _signup(service, "carol@example.com", "correct-horse-battery-3")

    # 9 failures are allowed; the 10th records the attempt and returns a
    # normal invalid-credentials response. The 11th is rate-limited.
    for _ in range(9):
        assert service.login(account.email, "wrong-password", client_ip=ip)[0] is None
    assert service.login(account.email, "wrong-password", client_ip=ip)[0] is None

    with pytest.raises(RateLimitError, match="Too many login attempts"):
        service.login(account.email, "wrong-password", client_ip=ip)


def test_rate_limit_is_scoped_per_ip(tmp_path) -> None:
    """A different client IP must be unaffected by another IP's failures."""
    service = _make_service(tmp_path)
    exhausted = _signup(service, "dave@example.com", "correct-horse-battery-4")
    fresh = _signup(service, "erin@example.com", "correct-horse-battery-5")

    for _ in range(9):
        assert service.login(exhausted.email, "wrong-password", client_ip="203.0.113.30")[0] is None

    assert (
        service.login(fresh.email, "correct-horse-battery-5", client_ip="203.0.113.31")[0]
        is not None
    )


def test_rate_limit_retry_after_is_positive(tmp_path) -> None:
    service = _make_service(tmp_path)
    assert service.rate_limit_retry_after > 0


@contextmanager
def _running_api(tmp_path):
    """Start the real HTTP handler with an isolated auth storage."""
    api = LocalAPIServer(
        host="127.0.0.1",
        port=0,
        production_mode=False,
        audit_path=tmp_path / "audit.jsonl",
        trust_forwarded_for=True,
    )
    api._auth_service = _make_service(tmp_path)
    api.start()
    try:
        for _ in range(100):
            if api._is_running and api._server is not None:
                break
            time.sleep(0.02)
        assert api._is_running
        yield api, api._server.server_address[1]
    finally:
        api.stop()


def _post_login(port: int, ip: str, email: str, password: str):
    body = json.dumps({"email": email, "password": password}).encode()
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/auth/login",
        data=body,
        headers={
            "Content-Type": "application/json",
            "X-Forwarded-For": ip,
        },
        method="POST",
    )
    return urllib.request.urlopen(req, timeout=5)  # noqa: S310 - loopback test endpoint


def test_http_login_returns_429_when_ip_budget_exhausted(tmp_path) -> None:
    """The HTTP layer must map RateLimitError to 429 with Retry-After."""
    with _running_api(tmp_path) as (api, port):
        account = _signup(api._auth_service, "frank@example.com", "correct-horse-battery-6")
        ip = "203.0.113.40"

        # Ten failures exhaust the per-IP budget; the account is locked
        # before that, but each failure is still recorded.
        for _ in range(10):
            with pytest.raises(urllib.error.HTTPError) as exc:
                _post_login(port, ip, account.email, "wrong-password")
            assert exc.value.code == 401

        # The next request must be rejected at the HTTP boundary.
        with pytest.raises(urllib.error.HTTPError) as exc:
            _post_login(port, ip, account.email, "wrong-password")
        assert exc.value.code == 429
        assert "Retry-After" in exc.value.headers

        # A fresh IP is unaffected. Use a different account because the
        # original account is now locked at the account level.
        other = _signup(api._auth_service, "jane@example.com", "correct-horse-battery-7")
        with _post_login(port, "203.0.113.41", other.email, "correct-horse-battery-7") as response:
            assert response.status == 200
            payload = json.loads(response.read())
        assert payload["email"] == other.email


def test_http_login_success_returns_session_token(tmp_path) -> None:
    with _running_api(tmp_path) as (api, port):
        account = _signup(api._auth_service, "frank@example.com", "correct-horse-battery-6")
        with _post_login(
            port, "203.0.113.50", account.email, "correct-horse-battery-6"
        ) as response:
            assert response.status == 200
            payload = json.loads(response.read())
        assert payload["email"] == account.email
        assert payload["verified"] is True
        assert payload["session_token"]


def test_http_login_rejects_missing_credentials(tmp_path) -> None:
    with _running_api(tmp_path) as (_api, port):
        with pytest.raises(urllib.error.HTTPError) as exc:
            _post_login(port, "203.0.113.51", "frank@example.com", "")
        assert exc.value.code == 400
        assert "email and password required" in exc.value.read().decode()

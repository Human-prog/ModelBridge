"""Regression tests for public local-auth routes and reset/verification tokens."""

from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.request
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from modelbridge.api.server import LocalAPIServer
from modelbridge.auth import service as auth_service_module


@pytest.fixture
def isolated_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setenv("MODELBRIDGE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("MODELBRIDGE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MODELBRIDGE_CACHE_DIR", str(tmp_path / "cache"))
    return tmp_path


@pytest.fixture
def running_server(isolated_home: Path) -> Iterator[LocalAPIServer]:
    server = LocalAPIServer(port=0, production_mode=False)
    server.start()
    try:
        yield server
    finally:
        server.stop()


def _base_url(server: LocalAPIServer) -> str:
    return f"http://127.0.0.1:{server.port}"


@pytest.fixture(autouse=True)
def _fake_verification_email(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep signup/verification tests off the real SMTP transport."""
    monkeypatch.setattr(
        auth_service_module,
        "send_verification_email",
        lambda _email, _link: None,
    )


def _request(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    request = urllib.request.Request(  # noqa: S310 - verified loopback HTTP
        url, data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        body = exc.read()
        try:
            parsed = json.loads(body) if body else {}
        except json.JSONDecodeError:
            parsed = {"raw": body.decode("utf-8", errors="replace")}
        return exc.code, parsed


def _signup(server: LocalAPIServer, email: str, password: str) -> dict[str, Any]:
    status, payload = _request(
        "POST", f"{_base_url(server)}/auth/signup", {"email": email, "password": password}
    )
    assert status == 200, payload
    return payload


def _login(server: LocalAPIServer, email: str, password: str) -> tuple[int, dict[str, Any]]:
    return _request(
        "POST", f"{_base_url(server)}/auth/login", {"email": email, "password": password}
    )


class TestAuthRouting:
    def test_signup_login_session_flow(self, running_server: LocalAPIServer) -> None:
        base = _base_url(running_server)
        signup = _signup(running_server, "alice@example.com", "CorrectHorse9!")
        assert signup["email"] == "alice@example.com"
        assert "verification_token" not in signup
        assert "reset_token" not in signup

        status, login = _login(running_server, "alice@example.com", "CorrectHorse9!")
        assert status == 200
        token = login["session_token"]
        assert token

        status, verified = _request("POST", f"{base}/auth/verify-session", {"token": token})
        assert status == 200
        assert verified["email"] == "alice@example.com"

        status, refreshed = _request("POST", f"{base}/auth/refresh-session", {"token": token})
        assert status == 200
        new_token = refreshed["session_token"]
        assert new_token != token

        # Rotation must revoke the old token.
        status, _ = _request("POST", f"{base}/auth/verify-session", {"token": token})
        assert status == 401
        status, _ = _request("POST", f"{base}/auth/verify-session", {"token": new_token})
        assert status == 200

        status, _ = _request("POST", f"{base}/auth/logout", {"token": new_token})
        assert status == 200
        status, _ = _request("POST", f"{base}/auth/verify-session", {"token": new_token})
        assert status == 401

    def test_duplicate_signup_and_bad_login_rejected(self, running_server: LocalAPIServer) -> None:
        base = _base_url(running_server)
        _signup(running_server, "bob@example.com", "CorrectHorse9!")
        status, payload = _request(
            "POST", f"{base}/auth/signup", {"email": "bob@example.com", "password": "x"}
        )
        assert status == 400
        assert "error" in payload

        status, payload = _login(running_server, "bob@example.com", "wrong-password")
        assert status == 401
        assert "session_token" not in payload

    def test_get_auth_mutation_routes_are_not_public_handlers(
        self, running_server: LocalAPIServer
    ) -> None:
        base = _base_url(running_server)
        # The old GET /auth/signup handler leaked verification tokens and
        # accepted credentials in a GET body; it must no longer exist.
        status, payload = _request(
            "GET", f"{base}/auth/signup?email=get@example.com&password=CorrectHorse9!"
        )
        assert status != 200
        # Requesting a reset via GET must not mint or return tokens.
        status, payload = _request(
            "GET", f"{base}/auth/request-password-reset?email=bob@example.com"
        )
        assert "reset_token" not in payload


class TestPasswordReset:
    def test_reset_token_is_never_returned_and_is_single_use(
        self,
        running_server: LocalAPIServer,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        base = _base_url(running_server)
        _signup(running_server, "carol@example.com", "OldPassword9!")
        status, login = _login(running_server, "carol@example.com", "OldPassword9!")
        assert status == 200
        old_session = login["session_token"]

        captured: list[str] = []
        monkeypatch.setattr(
            auth_service_module,
            "send_password_reset_email",
            lambda _email, link: captured.append(link),
        )

        status, body = _request(
            "POST", f"{base}/auth/request-password-reset", {"email": "carol@example.com"}
        )
        assert status == 200
        assert body == {"result": "reset_initiated"}
        assert "reset_token" not in body
        assert len(captured) == 1
        token = captured[0].split("token=", 1)[1]

        # Unknown emails must produce an indistinguishable response.
        status, unknown_body = _request(
            "POST", f"{base}/auth/request-password-reset", {"email": "nobody@example.com"}
        )
        assert status == 200
        assert unknown_body == body

        # Only the hash is stored, never the raw token.
        storage = running_server._auth_service._storage
        records = storage.list_records("password_resets")
        assert len(records) == 1
        assert records[0]["id"] == hashlib.sha256(token.encode()).hexdigest()
        assert token not in json.dumps(records)

        status, body = _request(
            "POST",
            f"{base}/auth/reset-password",
            {"token": token, "new_password": "NewPassword9!"},
        )
        assert status == 200, body

        # Old password/session are dead, new password works.
        status, _ = _login(running_server, "carol@example.com", "OldPassword9!")
        assert status == 401
        status, _ = _request("POST", f"{base}/auth/verify-session", {"token": old_session})
        assert status == 401
        status, login = _login(running_server, "carol@example.com", "NewPassword9!")
        assert status == 200

        # Replay of the consumed token must fail.
        status, _ = _request(
            "POST",
            f"{base}/auth/reset-password",
            {"token": token, "new_password": "AnotherPassword9!"},
        )
        assert status == 400

    def test_reset_preserves_account_identity_and_billing_fields(
        self,
        running_server: LocalAPIServer,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        base = _base_url(running_server)
        signup = _signup(running_server, "dave@example.com", "OldPassword9!")
        service = running_server._auth_service
        account = service._find_account_by_email("dave@example.com")
        assert account is not None
        original = {
            "id": account.id,
            "created_at": account.created_at,
            "plan": "pro",
            "status": "active",
            "trial_ends_at": (datetime.now(UTC) + timedelta(days=5)).isoformat(),
            "cancel_at": (datetime.now(UTC) + timedelta(days=20)).isoformat(),
            "business_ids": ["biz-1", "biz-2"],
        }
        account.plan = original["plan"]
        account.status = original["status"]
        account.trial_ends_at = original["trial_ends_at"]
        account.cancel_at = original["cancel_at"]
        account.business_ids = list(original["business_ids"])
        service._storage.upsert_account(account.to_storage_dict())

        captured: list[str] = []
        monkeypatch.setattr(
            auth_service_module,
            "send_password_reset_email",
            lambda _email, link: captured.append(link),
        )
        status, _ = _request(
            "POST", f"{base}/auth/request-password-reset", {"email": "dave@example.com"}
        )
        assert status == 200
        token = captured[0].split("token=", 1)[1]
        status, _ = _request(
            "POST",
            f"{base}/auth/reset-password",
            {"token": token, "new_password": "NewPassword9!"},
        )
        assert status == 200

        updated = service._find_account_by_email("dave@example.com")
        assert updated is not None
        assert updated.id == original["id"] == signup["account_id"]
        assert updated.created_at == original["created_at"]
        assert updated.plan == original["plan"]
        assert updated.status == original["status"]
        assert updated.trial_ends_at == original["trial_ends_at"]
        assert updated.cancel_at == original["cancel_at"]
        assert updated.business_ids == original["business_ids"]
        assert updated.is_verified is True

    def test_expired_reset_token_rejected(
        self,
        running_server: LocalAPIServer,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        base = _base_url(running_server)
        _signup(running_server, "erin@example.com", "OldPassword9!")
        captured: list[str] = []
        monkeypatch.setattr(
            auth_service_module,
            "send_password_reset_email",
            lambda _email, link: captured.append(link),
        )
        status, _ = _request(
            "POST", f"{base}/auth/request-password-reset", {"email": "erin@example.com"}
        )
        assert status == 200
        token = captured[0].split("token=", 1)[1]
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        storage = running_server._auth_service._storage
        record = storage.read_record("password_resets", token_hash)
        assert record is not None
        record["expires_at"] = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
        storage.write_record("password_resets", token_hash, record)

        status, _ = _request(
            "POST",
            f"{base}/auth/reset-password",
            {"token": token, "new_password": "NewPassword9!"},
        )
        assert status == 400
        status, _ = _login(running_server, "erin@example.com", "OldPassword9!")
        assert status == 200


class TestEmailVerification:
    def test_verification_token_is_single_use_and_marks_account_verified(
        self, running_server: LocalAPIServer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        captured: list[str] = []
        monkeypatch.setattr(
            auth_service_module,
            "send_verification_email",
            lambda _email, link: captured.append(link),
        )
        service = running_server._auth_service
        account, token = service.signup("frank@example.com", "CorrectHorse9!")
        assert account.is_verified is False
        assert len(captured) == 1
        assert token in captured[0]

        assert service.verify_email(token) is True
        verified = service._find_account_by_email("frank@example.com")
        assert verified is not None
        assert verified.is_verified is True

        # Single-use: same token must be rejected on replay.
        assert service.verify_email(token) is False

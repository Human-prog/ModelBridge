"""Regression tests for remote authentication hardening (mTLS, TOTP, loopback)."""

from __future__ import annotations

import base64
import hashlib
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from modelbridge.api.server import LocalAPIServer, _APIRequestHandler
from modelbridge.auth.totp import base32_to_secret, compute_totp, generate_secret, secret_to_base32
from modelbridge.security.tls import MTLSConfig
from modelbridge.security.token_rotation import TokenMetadata


@pytest.fixture
def isolated_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setenv("MODELBRIDGE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("MODELBRIDGE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MODELBRIDGE_CACHE_DIR", str(tmp_path / "cache"))
    return tmp_path


def _remote_totp_server() -> tuple[LocalAPIServer, str]:
    secret = generate_secret()
    b32 = secret_to_base32(secret)
    server = LocalAPIServer(
        host="192.168.1.100",
        port=0,
        allow_remote=True,
        auth_token="test-token-123",  # noqa: S106
        production_mode=False,
        totp_enabled=True,
        totp_secrets={},
    )
    token_bytes = b"test-token-123"
    token_hash = hashlib.sha256(token_bytes).hexdigest()[:16]
    server._token_manager._tokens = {
        token_hash: (
            token_bytes,
            TokenMetadata(
                token_id=token_hash,
                created_at=time.time(),
                expires_at=time.time() + 86400 + 3600,
                is_current=True,
            ),
        )
    }
    server._token_manager._current_token_hash = token_hash
    server._totp_secrets = {f"token:{token_hash}": b32}
    return server, b32


def _mtls_config() -> MTLSConfig:
    return MTLSConfig(
        enabled=True,
        require_client_cert=True,
        ca_cert_path=Path("ca.pem"),
        server_cert_path=Path("server.pem"),
        server_key_path=Path("server-key.pem"),
        auto_generate=False,
    )


class TestLoopbackHardening:
    def test_loopback_host_still_trusts_direct_local_request(self, isolated_home: Path) -> None:
        server = LocalAPIServer(host="127.0.0.1", port=0, production_mode=False)
        principal, error = server.authenticate({}, client_address="127.0.0.1")
        assert error is None
        assert principal is not None
        assert principal.source == "loopback"

    @pytest.mark.parametrize("header", ["X-Forwarded-For", "Forwarded", "X-Real-IP"])
    def test_forwarded_request_cannot_claim_local_principal(
        self, isolated_home: Path, header: str
    ) -> None:
        server = LocalAPIServer(host="127.0.0.1", port=0, production_mode=False)
        principal, error = server.authenticate({header: "203.0.113.7"}, client_address="127.0.0.1")
        assert principal is None
        assert error is not None

    def test_non_loopback_peer_cannot_claim_local_principal(self, isolated_home: Path) -> None:
        server = LocalAPIServer(host="127.0.0.1", port=0, production_mode=False)
        principal, error = server.authenticate({}, client_address="203.0.113.7")
        assert principal is None
        assert error is not None


class TestMTLSHardening:
    def test_common_name_from_socket_certificate_format(self, isolated_home: Path) -> None:
        server = LocalAPIServer(
            host="127.0.0.1",
            port=0,
            mtls_config=_mtls_config(),
            production_mode=False,
        )
        principal, error = server.authenticate(
            {"X-Client-Cert": "subject=commonName=test-client; issuer=commonName=Root CA"}
        )
        assert error is None
        assert principal is not None
        assert principal.source == "mtls"
        assert principal.id == "mtls:test-client"

    def test_legacy_openssl_subject_format_still_accepted(self, isolated_home: Path) -> None:
        server = LocalAPIServer(
            host="127.0.0.1",
            port=0,
            mtls_config=_mtls_config(),
            production_mode=False,
        )
        principal, error = server.authenticate(
            {"X-Client-Cert": "subject=/C=US/CN=legacy-client; issuer=/CN=Root"}
        )
        assert error is None
        assert principal is not None
        assert principal.id == "mtls:legacy-client"

    def test_mtls_required_fails_closed_without_certificate(self, isolated_home: Path) -> None:
        server = LocalAPIServer(
            host="127.0.0.1",
            port=0,
            mtls_config=_mtls_config(),
            production_mode=False,
        )
        principal, error = server.authenticate({})
        assert principal is None
        assert error is not None
        assert "certificate" in error.lower()

    def test_handler_strips_spoofed_client_cert_header(self, isolated_home: Path) -> None:
        server = LocalAPIServer(
            host="127.0.0.1",
            port=0,
            mtls_config=_mtls_config(),
            production_mode=False,
        )
        handler = object.__new__(_APIRequestHandler)
        handler.headers = {  # type: ignore[assignment]
            "X-Client-Cert": "subject=commonName=spoofed",
            "Authorization": "Bearer nope",
        }
        handler.server = SimpleNamespace(api=server)  # type: ignore[assignment]
        handler._get_client_cert_header = lambda: None  # type: ignore[method-assign]
        headers: dict[str, str] = handler._get_auth_headers()
        assert "X-Client-Cert" not in headers
        assert "x-client-cert" not in {key.lower() for key in headers}


class TestTOTPReplayProtection:
    def test_totp_code_cannot_be_replayed(self, isolated_home: Path) -> None:
        server, b32 = _remote_totp_server()
        code = compute_totp(base32_to_secret(b32))
        token_b64 = base64.b64encode(b"test-token-123").decode()
        headers = {"Authorization": f"Bearer {token_b64}", "X-TOTP": code}

        principal, error = server.authenticate(headers)
        assert error is None
        assert principal is not None
        assert principal.totp_verified is True

        replay_principal, replay_error = server.authenticate(headers)
        assert replay_principal is None
        assert replay_error is not None
        assert "invalid totp code" in replay_error.lower()

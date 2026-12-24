"""Regression tests: OAuth token exchange must hit the provider endpoint.

Regression: handle_callback/poll_device_token previously built an
OAuthTokenRequest and discarded it, returning a fake REDACTED token. These
tests assert a real token is returned from a mocked token endpoint.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import httpx
import pytest

from modelbridge.integration.oauth import (
    OAuthFlowManager,
    OAuthFlowType,
    OAuthIntegrationConfig,
)

FAKE_ACCESS = "REAL_ACCESS_TOKEN"
FAKE_REFRESH = "REAL_REFRESH"
DEVICE_RESULT = "DEVICE_TOKEN"


def _config(**over: Any) -> OAuthIntegrationConfig:
    base: dict[str, Any] = {
        "integration_id": "test",
        "provider_name": "Test",
        "authorization_endpoint": "https://auth.test/authorize",
        "token_endpoint": "https://auth.test/token",
        "revocation_endpoint": "https://auth.test/revoke",
        "client_id": "cid",
        "client_secret": "csecret",
        "scopes": ["read"],
        "redirect_uris": ["http://127.0.0.1:8765/cb"],
        "flow_type": OAuthFlowType.AUTHORIZATION_CODE_PKCE,
        "pkce_required": True,
    }
    base.update(over)
    return OAuthIntegrationConfig(**base)


def _fake_response(payload: dict[str, Any]) -> MagicMock:
    m = MagicMock()
    m.json.return_value = payload
    m.raise_for_status.return_value = None
    return m


def test_handle_callback_exchanges_code_for_real_token() -> None:
    mgr = OAuthFlowManager()
    cfg = _config()
    mgr.start_authorization_code_flow(cfg, "http://127.0.0.1:8765/cb", state="st")

    captured: dict[str, Any] = {}

    def fake_post(
        url: str,
        data: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
        **kw: Any,
    ) -> MagicMock:
        captured["url"] = url
        captured["data"] = data
        return _fake_response(
            {
                "access_token": FAKE_ACCESS,
                "token_type": "Bearer",
                "expires_in": 3600,
                "refresh_token": FAKE_REFRESH,
                "scope": "read",
            }
        )

    with patch("httpx.post", side_effect=fake_post):
        tok = mgr.handle_callback("st", "authcode123")

    assert tok.access_token == FAKE_ACCESS
    assert tok.refresh_token == FAKE_REFRESH
    assert tok.access_token != "<REDACTED>"  # noqa: S105 - asserting not the placeholder
    # the request actually went to the token endpoint with the code + PKCE verifier
    assert captured["url"] == cfg.token_endpoint
    assert captured["data"]["grant_type"] == "authorization_code"
    assert captured["data"]["code"] == "authcode123"
    assert captured["data"]["code_verifier"]


def test_handle_callback_http_error_raises() -> None:
    mgr = OAuthFlowManager()
    cfg = _config()
    mgr.start_authorization_code_flow(cfg, "http://127.0.0.1:8765/cb", state="st2")

    def boom(*a: object, **k: object) -> None:
        raise httpx.HTTPError("boom")

    with patch("httpx.post", side_effect=boom), pytest.raises(RuntimeError):
        mgr.handle_callback("st2", "code")


def test_poll_device_token_exchanges_device_code() -> None:
    mgr = OAuthFlowManager()
    cfg = _config(device_authorization_endpoint="https://auth.test/device")
    resp = mgr.start_device_code_flow(cfg)
    dc = resp.device_code
    mgr._device_codes[dc]["verified"] = True  # user approved

    captured: dict[str, Any] = {}

    def fake_post(url: str, data: dict[str, Any] | None = None, **kw: Any) -> MagicMock:
        captured["data"] = data
        return _fake_response({"access_token": DEVICE_RESULT, "token_type": "Bearer"})

    with patch("httpx.post", side_effect=fake_post):
        tok = mgr.poll_device_token(dc)

    assert tok is not None
    assert tok.access_token == DEVICE_RESULT
    assert captured["data"]["grant_type"] == "urn:ietf:params:oauth:grant-type:device_code"
    assert captured["data"]["device_code"] == dc

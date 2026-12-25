"""Marketplace API tests.

Run with: python3 -m pytest tests/marketplace/ -q
"""

import importlib
import os
import types
from pathlib import Path
from urllib.parse import urlparse

import jwt
import pytest
from fastapi.testclient import TestClient

import modelbridge.plugins.marketplace.api as api_module


def _reload_with_secret(secret: str = "test-marketplace-secret-min-32-bytes!!") -> None:  # noqa: S107
    import os

    os.environ["MODELBRIDGE_MARKETPLACE_SECRET"] = secret
    os.environ["STRIPE_WEBHOOK_SECRET"] = "whsec_test"  # noqa: S105
    os.environ["STRIPE_SECRET_KEY"] = "sk_test_123"  # noqa: S105
    importlib.reload(api_module)


def _make_token() -> str:
    import jwt

    return jwt.encode({"sub": "test"}, "test-marketplace-secret-min-32-bytes!!", algorithm="HS256")


def _auth_headers() -> dict[str, str]:
    return {"Authorization": "Bearer " + _make_token()}


def _fresh_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    _reload_with_secret()
    monkeypatch.setattr(api_module, "LICENSE_DB_PATH", tmp_path / "licenses.json")
    monkeypatch.setattr(api_module, "PENDING_PURCHASES_PATH", tmp_path / "pending.json")
    return TestClient(api_module.app)


def test_health_endpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _fresh_client(tmp_path, monkeypatch)
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["jwt_configured"] is True


def test_list_plugins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _fresh_client(tmp_path, monkeypatch)
    resp = client.get("/api/marketplace/plugins")
    assert resp.status_code == 200
    names = {p["name"] for p in resp.json()}
    assert {"premium-filters", "admin-dashboard", "plumbing-basic", "plumbing-pro"} <= names


def test_purchase_free_plugin_issues_license(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _fresh_client(tmp_path, monkeypatch)
    resp = client.post(
        "/api/marketplace/purchase",
        json={
            "plugin_name": "premium-filters",
            "customer_email": "alice@example.com",
        },
        headers=_auth_headers(),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "issued"
    assert body["plugin_name"] == "premium-filters"
    assert body["license_key"]

    # Verify the key validates
    verify = api_module.verify_license_key(body["license_key"], "premium-filters")
    assert verify["valid"] is True
    # License is bound to the authenticated caller (sub = "test")
    assert verify["user_id"] == "test"


def test_create_checkout_session_creates_pending_purchase(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _reload_with_secret()
    monkeypatch.setattr(api_module, "LICENSE_DB_PATH", tmp_path / "licenses.json")
    monkeypatch.setattr(api_module, "PENDING_PURCHASES_PATH", tmp_path / "pending.json")

    priced_catalog = {
        "paid-plugin": {
            "name": "paid-plugin",
            "version": "1.0.0",
            "description": "A paid plugin",
            "category": "tools",
            "price_cents": 1500,
            "is_subscription": False,
            "trial_days": 0,
            "features": [],
        }
    }
    monkeypatch.setattr(api_module, "_catalog", lambda: priced_catalog)

    fake_session = types.SimpleNamespace(
        id="cs_test_123", url="https://checkout.stripe.com/cs_test_123"
    )
    fake_stripe = types.SimpleNamespace(
        checkout=types.SimpleNamespace(
            Session=types.SimpleNamespace(
                create=lambda **kw: fake_session,
                retrieve=lambda sid: fake_session,
            ),
            retrieve=lambda sid: fake_session,
        ),
        error=types.SimpleNamespace(SignatureVerificationError=Exception),
    )
    monkeypatch.setattr(api_module, "stripe", fake_stripe)
    monkeypatch.setattr(api_module, "_STRIPE_AVAILABLE", True)

    result = api_module.create_checkout_session(
        plugin_name="paid-plugin",
        customer_email="bob@example.com",
        success_url="http://localhost/success",
        cancel_url="http://localhost/cancel",
    )
    assert result["status"] == "pending"
    assert result["session_id"] == "cs_test_123"
    assert result["amount_cents"] == 1500
    checkout = urlparse(result["checkout_url"])
    assert checkout.scheme == "https"
    assert checkout.hostname == "checkout.stripe.com"
    assert checkout.path.startswith("/cs_")

    pending = api_module._load_pending()
    assert "cs_test_123" in pending
    assert pending["cs_test_123"]["status"] == "pending"


def test_webhook_invalid_signature_returns_400(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _reload_with_secret()
    monkeypatch.setattr(api_module, "LICENSE_DB_PATH", tmp_path / "licenses.json")
    monkeypatch.setattr(api_module, "PENDING_PURCHASES_PATH", tmp_path / "pending.json")

    class SigError(Exception):
        pass

    fake_stripe = types.SimpleNamespace(
        Webhook=types.SimpleNamespace(
            construct_event=lambda *a, **k: (_ for _ in ()).throw(SigError("bad sig"))
        ),
        error=types.SimpleNamespace(SignatureVerificationError=SigError),
    )
    monkeypatch.setattr(api_module, "stripe", fake_stripe)
    monkeypatch.setattr(api_module, "_STRIPE_AVAILABLE", True)

    client = TestClient(api_module.app)
    resp = client.post(
        "/api/marketplace/stripe-webhook",
        content=b"{}",
        headers={"stripe-signature": "t=1,v1=badsig"},
    )
    assert resp.status_code == 400, resp.text


def test_webhook_completed_delivers_license(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _reload_with_secret()
    monkeypatch.setattr(api_module, "LICENSE_DB_PATH", tmp_path / "licenses.json")
    monkeypatch.setattr(api_module, "PENDING_PURCHASES_PATH", tmp_path / "pending.json")

    pending_entry = {
        "checkout_session_id": "cs_test_123",
        "plugin_name": "premium-filters",
        "customer_email": "carol@example.com",
        "amount_cents": 4900,
        "currency": "usd",
        "mode": "payment",
        "status": "pending",
        "created_at": "2026-01-01T00:00:00+00:00",
        "fulfilled_at": None,
    }
    api_module._save_pending({"cs_test_123": pending_entry})

    event = {
        "type": "checkout.session.completed",
        "data": {"object": {"id": "cs_test_123", "payment_status": "paid"}},
    }
    fake_stripe = types.SimpleNamespace(
        Webhook=types.SimpleNamespace(construct_event=lambda *a, **k: event),
        checkout=types.SimpleNamespace(
            Session=types.SimpleNamespace(
                retrieve=lambda sid: types.SimpleNamespace(
                    get=lambda k, d=None: "paid" if k == "payment_status" else d
                )
            )
        ),
        error=types.SimpleNamespace(SignatureVerificationError=Exception),
    )
    monkeypatch.setattr(api_module, "stripe", fake_stripe)
    monkeypatch.setattr(api_module, "_STRIPE_AVAILABLE", True)

    client = TestClient(api_module.app)
    resp = client.post(
        "/api/marketplace/stripe-webhook",
        content=b"{}",
        headers={"stripe-signature": "t=1,v1=goodsig"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "license_delivered"
    assert body["plugin_name"] == "premium-filters"
    assert body["license_key"]

    # License verifies and purchase is marked fulfilled
    verify = api_module.verify_license_key(body["license_key"], "premium-filters")
    assert verify["valid"] is True
    entry = api_module._load_licenses()[body["license_key"]]
    assert entry.get("checkout_session") == "cs_test_123"
    pending = api_module._load_pending()
    assert pending["cs_test_123"]["status"] == "fulfilled"

    # Idempotency: same webhook again -> already_fulfilled
    resp2 = client.post(
        "/api/marketplace/stripe-webhook",
        content=b"{}",
        headers={"stripe-signature": "t=1,v1=goodsig"},
    )
    assert resp2.status_code == 200
    assert resp2.json()["status"] == "already_fulfilled"


def test_webhook_ignores_non_completed_event(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _reload_with_secret()
    monkeypatch.setattr(api_module, "LICENSE_DB_PATH", tmp_path / "licenses.json")
    monkeypatch.setattr(api_module, "PENDING_PURCHASES_PATH", tmp_path / "pending.json")
    event = {"type": "checkout.session.expired", "data": {"object": {"id": "cs_x"}}}
    fake_stripe = types.SimpleNamespace(
        Webhook=types.SimpleNamespace(construct_event=lambda *a, **k: event),
        error=types.SimpleNamespace(SignatureVerificationError=Exception),
    )
    monkeypatch.setattr(api_module, "stripe", fake_stripe)
    monkeypatch.setattr(api_module, "_STRIPE_AVAILABLE", True)

    client = TestClient(api_module.app)
    resp = client.post(
        "/api/marketplace/stripe-webhook",
        content=b"{}",
        headers={"stripe-signature": "t=1,v1=goodsig"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "ignored"


def test_verify_license_invalid_and_expired(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _reload_with_secret()
    monkeypatch.setattr(api_module, "LICENSE_DB_PATH", tmp_path / "licenses.json")

    bad = api_module.verify_license_key("not.a.jwt.at.all")
    assert bad["valid"] is False
    assert bad["error"] is not None

    # Expired: build key with past expiry
    from datetime import UTC, datetime, timedelta

    key = api_module.create_license_key(
        "dave@example.com",
        "premium-filters",
        license_type="perpetual",
        expires_at=datetime.now(UTC) - timedelta(days=1),
    )
    expired = api_module.verify_license_key(key, "premium-filters")
    assert expired["valid"] is False
    assert expired["error"] == "expired"


def test_verify_license_revoked_and_plugin_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _reload_with_secret()
    monkeypatch.setattr(api_module, "LICENSE_DB_PATH", tmp_path / "licenses.json")

    key = api_module.create_license_key(
        "erin@example.com", "premium-filters", license_type="perpetual"
    )
    assert api_module.verify_license_key(key, "premium-filters")["valid"] is True

    # Wrong plugin on a live key -> plugin mismatch
    mismatch = api_module.verify_license_key(key, "admin-dashboard")
    assert mismatch["valid"] is False
    assert mismatch["error"] == "plugin mismatch"

    # Revoked key -> revoked (takes precedence over plugin mismatch)
    assert api_module.revoke_license(key) is True
    revoked = api_module.verify_license_key(key, "premium-filters")
    assert revoked["valid"] is False
    assert revoked["error"] == "revoked"

    # Revoking unknown key returns False
    assert api_module.revoke_license("not.a.license") is False


def test_license_revoke_endpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _fresh_client(tmp_path, monkeypatch)
    resp = client.post(
        "/api/marketplace/purchase",
        json={"plugin_name": "plumbing-basic", "customer_email": "test"},
        headers=_auth_headers(),
    )
    key = resp.json()["license_key"]

    revoked_resp = client.post(
        "/api/marketplace/license/revoke",
        json={"license_key": key},
        headers=_auth_headers(),
    )
    assert revoked_resp.status_code == 200
    assert revoked_resp.json()["revoked"] is True

    verify = client.post(
        "/api/marketplace/license/verify",
        json={"license_key": key, "plugin_name": "plumbing-basic"},
        headers=_auth_headers(),
    )
    assert verify.json()["valid"] is False


def test_download_free_plugin_public(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _fresh_client(tmp_path, monkeypatch)
    resp = client.get("/api/marketplace/plugins/premium-filters/download")
    assert resp.status_code == 200
    assert resp.json()["license_required"] is False


def test_download_subscription_requires_license(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _fresh_client(tmp_path, monkeypatch)
    # No authorization header -> 401
    resp = client.get("/api/marketplace/plugins/plumbing-pro/download")
    assert resp.status_code == 401, resp.text

    # Valid license for plumbing-pro -> 200 + entitlement
    purchase = client.post(
        "/api/marketplace/purchase",
        json={"plugin_name": "plumbing-pro", "customer_email": "g@example.com"},
        headers=_auth_headers(),
    )
    key = purchase.json()["license_key"]
    resp = client.get(
        "/api/marketplace/plugins/plumbing-pro/download",
        headers={"Authorization": f"Bearer {key}"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["license_required"] is True
    assert body["license_valid"] is True
    # License is bound to the authenticated caller (sub = "test")
    assert body["user_id"] == "test"


def test_download_wrong_plugin_license_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _fresh_client(tmp_path, monkeypatch)
    # Wrong plugin license -> 403
    purchase = client.post(
        "/api/marketplace/purchase",
        json={"plugin_name": "plumbing-basic", "customer_email": "h@example.com"},
        headers=_auth_headers(),
    )
    key = purchase.json()["license_key"]
    resp = client.get(
        "/api/marketplace/plugins/plumbing-pro/download",
        headers={"Authorization": f"Bearer {key}"},
    )
    assert resp.status_code == 403, resp.text


def test_jwt_not_configured_returns_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MODELBRIDGE_MARKETPLACE_SECRET", raising=False)
    importlib.reload(api_module)
    monkeypatch.setattr(api_module, "LICENSE_DB_PATH", tmp_path / "licenses.json")
    monkeypatch.setattr(api_module, "PENDING_PURCHASES_PATH", tmp_path / "pending.json")
    client = TestClient(api_module.app, raise_server_exceptions=False)
    resp = client.post(
        "/api/marketplace/purchase",
        json={"plugin_name": "premium-filters", "customer_email": "i@example.com"},
    )
    assert resp.status_code in (500, 503)


def test_purchase_without_auth_returns_401(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _fresh_client(tmp_path, monkeypatch)
    resp = client.post(
        "/api/marketplace/purchase",
        json={"plugin_name": "premium-filters", "customer_email": "alice@example.com"},
    )
    assert resp.status_code == 401, resp.text


def test_purchase_with_invalid_token_returns_403(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _fresh_client(tmp_path, monkeypatch)
    resp = client.post(
        "/api/marketplace/purchase",
        json={"plugin_name": "premium-filters", "customer_email": "alice@example.com"},
        headers={"Authorization": "Bearer not-a-valid-token"},
    )
    assert resp.status_code == 403, resp.text


def test_purchase_binds_license_to_authenticated_caller(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A free-plugin license must be bound to the authenticated caller's sub,
    not to an arbitrary customer_email from the request body."""
    client = _fresh_client(tmp_path, monkeypatch)
    resp = client.post(
        "/api/marketplace/purchase",
        json={
            "plugin_name": "premium-filters",
            "customer_email": "someone-else@example.com",
        },
        headers=_auth_headers(),
    )
    assert resp.status_code == 200, resp.text
    key = resp.json()["license_key"]

    # The license is bound to the JWT sub ("test"), not the body email.
    verify = api_module.verify_license_key(key, "premium-filters")
    assert verify["valid"] is True
    assert verify["user_id"] == "test"
    assert verify["user_id"] != "someone-else@example.com"


def test_billing_endpoint_rejects_invalid_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Billing (customer/subscription/invoice) endpoints must reject invalid
    bearer tokens, not just accept any Bearer-prefixed header."""
    _reload_with_secret()
    monkeypatch.setattr(api_module, "LICENSE_DB_PATH", tmp_path / "licenses.json")
    monkeypatch.setattr(api_module, "PENDING_PURCHASES_PATH", tmp_path / "pending.json")

    import modelbridge.plugins.marketplace.billing as billing_mod

    os.environ["MODELBRIDGE_MARKETPLACE_DIR"] = str(tmp_path / "marketplace")
    importlib.reload(billing_mod)

    # Bind the reloaded billing router into a fresh app
    from fastapi import FastAPI

    test_app = FastAPI()
    test_app.include_router(billing_mod.router)

    client = TestClient(test_app)
    valid_headers = {
        "Authorization": "Bearer "
        + jwt.encode({"sub": "test"}, "test-marketplace-secret-min-32-bytes!!", algorithm="HS256")
    }
    create_resp = client.post(
        "/api/marketplace/customers",
        json={"email": "billing-test@example.com"},
        headers=valid_headers,
    )
    assert create_resp.status_code == 201, create_resp.text
    customer_id = create_resp.json()["id"]

    # Invalid token should be rejected
    bad_resp = client.get(
        f"/api/marketplace/customers/{customer_id}",
        headers={"Authorization": "Bearer not-a-valid-token"},
    )
    assert bad_resp.status_code == 403, bad_resp.text

    # Missing auth should be rejected
    no_auth_resp = client.get(f"/api/marketplace/customers/{customer_id}")
    assert no_auth_resp.status_code == 401, no_auth_resp.text

"""Billing lifecycle tests: customers, subscriptions, invoices, receipts, entitlements.

Runs the real FastAPI app (including the billing router) against a temporary
``MODELBRIDGE_MARKETPLACE_DIR`` so stores are isolated per test.
"""

from __future__ import annotations

import importlib
import json
import os
import types
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import modelbridge.plugins.marketplace.api as api_module


def _client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    os.environ["MODELBRIDGE_MARKETPLACE_DIR"] = str(tmp_path / "marketplace")
    os.environ["MODELBRIDGE_MARKETPLACE_SECRET"] = "test-billing-secret-min-32-bytes!!"  # noqa: S105
    import modelbridge.plugins.marketplace.billing as _billing_mod

    importlib.reload(_billing_mod)
    importlib.reload(api_module)  # bind the freshly reloaded billing module into the app
    return TestClient(api_module.app)


def _make_token() -> str:
    import jwt

    return jwt.encode({"sub": "test"}, "test-billing-secret-min-32-bytes!!", algorithm="HS256")


def _auth_headers() -> dict[str, str]:
    return {"Authorization": "Bearer " + _make_token()}


def _post(client: TestClient, path: str, payload: dict[str, Any]) -> Any:
    return client.post(path, json=payload, headers=_auth_headers())


# --------------------------------------------------------------------------- #
# Customers
# --------------------------------------------------------------------------- #


def test_create_customer_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    response = _post(
        client, "/api/marketplace/customers", {"email": "alice@example.com", "username": "alice"}
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["email"] == "alice@example.com"
    assert body["username"] == "alice"
    assert body["status"] == "active"
    assert body["id"].startswith("cust_")
    assert "created_at" in body


def test_create_customer_invalid_email(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    response = _post(client, "/api/marketplace/customers", {"email": "not-an-email"})
    assert response.status_code == 400, response.text


def test_get_customer_ok_and_not_found(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    created = _post(client, "/api/marketplace/customers", {"email": "bob@example.com"}).json()
    customer_id = created["id"]

    response = client.get(f"/api/marketplace/customers/{customer_id}", headers=_auth_headers())
    assert response.status_code == 200
    assert response.json()["id"] == customer_id

    response = client.get("/api/marketplace/customers/cust_missing", headers=_auth_headers())
    assert response.status_code == 404


# --------------------------------------------------------------------------- #
# Subscriptions
# --------------------------------------------------------------------------- #


def test_create_subscription_active(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "carol@example.com"}).json()
    response = _post(
        client,
        "/api/marketplace/subscriptions",
        {"customer_id": customer["id"], "plan_id": "pro"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["customer_id"] == customer["id"]
    assert body["plan_id"] == "pro"
    assert body["status"] == "active"
    assert body["price_cents"] == 1999
    assert body["current_period_end"] is not None


def test_create_subscription_trialing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "dave@example.com"}).json()
    response = _post(
        client,
        "/api/marketplace/subscriptions",
        {"customer_id": customer["id"], "plan_id": "pro", "trial_days": 14},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "trialing"
    trial_end = datetime.fromisoformat(body["trial_end"])
    delta = trial_end - datetime.now(UTC)
    assert abs(delta.total_seconds() - 14 * 86400) < 2 * 3600


def test_create_subscription_unknown_customer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(tmp_path, monkeypatch)
    response = _post(
        client,
        "/api/marketplace/subscriptions",
        {"customer_id": "cust_missing", "plan_id": "pro"},
    )
    assert response.status_code == 400, response.text


def test_create_subscription_unknown_plan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "erin@example.com"}).json()
    response = _post(
        client,
        "/api/marketplace/subscriptions",
        {"customer_id": customer["id"], "plan_id": "nope"},
    )
    assert response.status_code == 400, response.text


def test_cancel_subscription_at_period_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "frank@example.com"}).json()
    sub = _post(
        client, "/api/marketplace/subscriptions", {"customer_id": customer["id"], "plan_id": "pro"}
    ).json()
    response = client.post(
        f"/api/marketplace/subscriptions/{sub['id']}/cancel",
        json={"at_period_end": True},
        headers=_auth_headers(),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["cancel_at_period_end"] is True
    assert body["status"] == "active"


def test_cancel_subscription_immediate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "grace@example.com"}).json()
    sub = _post(
        client, "/api/marketplace/subscriptions", {"customer_id": customer["id"], "plan_id": "pro"}
    ).json()
    response = client.post(
        f"/api/marketplace/subscriptions/{sub['id']}/cancel",
        json={"at_period_end": False},
        headers=_auth_headers(),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "canceled"
    assert body["canceled_at"] is not None


def test_update_subscription_plan_upgrade(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "heidi@example.com"}).json()
    sub = _post(
        client, "/api/marketplace/subscriptions", {"customer_id": customer["id"], "plan_id": "pro"}
    ).json()
    response = client.post(
        f"/api/marketplace/subscriptions/{sub['id']}/plan",
        json={"new_plan_id": "enterprise"},
        headers=_auth_headers(),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["plan_id"] == "enterprise"
    assert body["price_cents"] == 9999
    assert body["status"] == "active"

    # A proration credit invoice should have been recorded.
    invoices = client.get(
        f"/api/marketplace/customers/{customer['id']}/invoices", headers=_auth_headers()
    ).json()
    assert any(inv["metadata"].get("type") == "proration_credit" for inv in invoices), invoices


def test_list_customer_subscriptions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "ivan@example.com"}).json()
    _post(
        client, "/api/marketplace/subscriptions", {"customer_id": customer["id"], "plan_id": "pro"}
    )
    response = client.get(
        f"/api/marketplace/customers/{customer['id']}/subscriptions", headers=_auth_headers()
    )
    assert response.status_code == 200
    assert len(response.json()) == 1


# --------------------------------------------------------------------------- #
# Invoices and receipts
# --------------------------------------------------------------------------- #


def test_record_and_pay_invoice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "judy@example.com"}).json()
    invoice = _post(
        client,
        "/api/marketplace/invoices",
        {"customer_id": customer["id"], "amount_cents": 1500, "status": "open"},
    ).json()
    assert invoice["status"] == "open"

    response = client.post(
        f"/api/marketplace/invoices/{invoice['id']}/pay", headers=_auth_headers()
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "paid"
    assert body["paid_at"] is not None


def test_generate_receipt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "karl@example.com"}).json()
    invoice = _post(
        client,
        "/api/marketplace/invoices",
        {"customer_id": customer["id"], "amount_cents": 2000, "status": "paid"},
    ).json()
    client.post(f"/api/marketplace/invoices/{invoice['id']}/pay", headers=_auth_headers())

    response = client.post(
        f"/api/marketplace/invoices/{invoice['id']}/receipt", headers=_auth_headers()
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "issued"
    assert body["amount_cents"] == 2000

    receipts_dir = Path(os.environ["MODELBRIDGE_MARKETPLACE_DIR"]) / "receipts"
    receipt_files = list(receipts_dir.glob("rcpt_*.json"))
    assert len(receipt_files) == 1
    saved = json.loads(receipt_files[0].read_text(encoding="utf-8"))
    assert saved["invoice_id"] == invoice["id"]


def test_generate_receipt_rejects_unsafe_invoice_id(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    os.environ["MODELBRIDGE_MARKETPLACE_DIR"] = str(tmp_path / "marketplace")
    billing = importlib.reload(
        importlib.import_module("modelbridge.plugins.marketplace.billing")
    )

    with pytest.raises(billing.BillingError):
        billing.generate_receipt("../escape")

    receipts_dir = tmp_path / "marketplace" / "receipts"
    assert not (receipts_dir / "escape.json").exists()
    assert not (tmp_path / "marketplace" / "escape.json").exists()


def test_generate_receipt_sanitizes_invoice_id(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    os.environ["MODELBRIDGE_MARKETPLACE_DIR"] = str(tmp_path / "marketplace")
    billing = importlib.reload(
        importlib.import_module("modelbridge.plugins.marketplace.billing")
    )

    class _Invoice:
        status = "paid"
        id = "inv_test"
        customer_id = "cust_test"
        amount_cents = 1000
        currency = "usd"
        issued_at = datetime.now(UTC).isoformat()
        paid_at = issued_at
        receipt_url = None

        def to_dict(self) -> dict[str, Any]:
            return {
                "id": self.id,
                "customer_id": self.customer_id,
                "amount_cents": self.amount_cents,
                "currency": self.currency,
                "status": self.status,
                "issued_at": self.issued_at,
                "paid_at": self.paid_at,
                "receipt_url": self.receipt_url,
            }

    monkeypatch.setattr(billing, "get_invoice", lambda _invoice_id: _Invoice())

    result = billing.generate_receipt("../escape")
    assert result["invoice_id"] == "../escape"

    receipts_dir = tmp_path / "marketplace" / "receipts"
    assert (receipts_dir / "escape.json").exists()
    assert not (tmp_path / "marketplace" / "escape.json").exists()


def test_receipt_requires_paid_invoice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "larry@example.com"}).json()
    invoice = _post(
        client,
        "/api/marketplace/invoices",
        {"customer_id": customer["id"], "amount_cents": 1000, "status": "open"},
    ).json()
    response = client.post(
        f"/api/marketplace/invoices/{invoice['id']}/receipt", headers=_auth_headers()
    )
    assert response.status_code == 400, response.text


# --------------------------------------------------------------------------- #
# Entitlements + trial expiry enforcement
# --------------------------------------------------------------------------- #


def test_entitlement_active_subscription_entitled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "mallory@example.com"}).json()
    sub = _post(
        client, "/api/marketplace/subscriptions", {"customer_id": customer["id"], "plan_id": "pro"}
    ).json()

    response = client.get(
        f"/api/marketplace/entitlements/{customer['id']}/premium_plugin", headers=_auth_headers()
    )
    assert response.status_code == 200
    body = response.json()
    assert body["entitled"] is True
    assert body["reason"] == "active_subscription"
    assert body["expires_at"] == sub["current_period_end"]


def test_entitlement_no_subscription(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "nobody@example.com"}).json()
    response = client.get(
        f"/api/marketplace/entitlements/{customer['id']}/premium_plugin", headers=_auth_headers()
    )
    assert response.status_code == 200
    body = response.json()
    assert body["entitled"] is False
    assert body["reason"] == "no_active_entitlement"


def test_entitlement_plan_does_not_cover_plugin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "olga@example.com"}).json()
    _post(
        client, "/api/marketplace/subscriptions", {"customer_id": customer["id"], "plan_id": "free"}
    )
    response = client.get(
        f"/api/marketplace/entitlements/{customer['id']}/premium_plugin", headers=_auth_headers()
    )
    assert response.status_code == 200
    assert response.json()["entitled"] is False


def test_entitlement_expired_trial_is_past_due(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "pat@example.com"}).json()
    sub = _post(
        client,
        "/api/marketplace/subscriptions",
        {"customer_id": customer["id"], "plan_id": "pro", "trial_days": 14},
    ).json()
    assert sub["status"] == "trialing"

    # Force the trial into the past directly in the store.
    store_path = Path(os.environ["MODELBRIDGE_MARKETPLACE_DIR"]) / "subscriptions.json"
    store = json.loads(store_path.read_text())
    store[sub["id"]]["trial_end"] = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    store_path.write_text(json.dumps(store))

    response = client.get(
        f"/api/marketplace/entitlements/{customer['id']}/premium_plugin", headers=_auth_headers()
    )
    assert response.status_code == 200
    body = response.json()
    assert body["entitled"] is False

    # The store should reflect the enforced past_due status.
    updated = json.loads(store_path.read_text())[sub["id"]]
    assert updated["status"] == "past_due"


def test_entitlement_unknown_customer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    response = client.get(
        "/api/marketplace/entitlements/cust_missing/premium_plugin", headers=_auth_headers()
    )
    assert response.status_code == 200
    assert response.json()["entitled"] is False
    assert response.json()["reason"] == "customer_not_found"


# --------------------------------------------------------------------------- #
# Usage metering
# --------------------------------------------------------------------------- #


def test_record_usage_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "alice@example.com"}).json()

    response = _post(
        client,
        "/api/marketplace/usage",
        {
            "customer_id": customer["id"],
            "metric_type": "tokens",
            "amount": 1250.5,
            "metadata": {"model": "qwen", "prompt_tokens": 1000},
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["id"].startswith("usage_")
    assert body["customer_id"] == customer["id"]
    assert body["metric_type"] == "tokens"
    assert body["amount"] == 1250.5
    assert body["metadata"]["model"] == "qwen"


def test_record_usage_unknown_customer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    response = _post(
        client,
        "/api/marketplace/usage",
        {"customer_id": "cust_missing", "metric_type": "tokens", "amount": 100.0},
    )
    assert response.status_code == 400, response.text


def test_record_usage_empty_metric_type(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "bob@example.com"}).json()
    response = _post(
        client,
        "/api/marketplace/usage",
        {"customer_id": customer["id"], "metric_type": "   ", "amount": 100.0},
    )
    assert response.status_code == 400, response.text


def test_record_usage_negative_amount(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "carol@example.com"}).json()
    response = _post(
        client,
        "/api/marketplace/usage",
        {"customer_id": customer["id"], "metric_type": "tokens", "amount": -5.0},
    )
    assert response.status_code == 400, response.text


def test_list_usage_for_customer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "dave@example.com"}).json()
    _post(
        client,
        "/api/marketplace/usage",
        {"customer_id": customer["id"], "metric_type": "tokens", "amount": 100.0},
    )
    _post(
        client,
        "/api/marketplace/usage",
        {"customer_id": customer["id"], "metric_type": "requests", "amount": 50.0},
    )

    response = client.get(
        f"/api/marketplace/customers/{customer['id']}/usage", headers=_auth_headers()
    )
    assert response.status_code == 200, response.text
    records = response.json()
    assert len(records) == 2
    metrics = {r["metric_type"] for r in records}
    assert metrics == {"tokens", "requests"}


def test_aggregate_usage_with_time_window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "erin@example.com"}).json()
    now = datetime.now(UTC)
    start = now.isoformat()
    _post(
        client,
        "/api/marketplace/usage",
        {"customer_id": customer["id"], "metric_type": "tokens", "amount": 100.0},
    )
    end = (now + timedelta(days=1)).isoformat()
    _post(
        client,
        "/api/marketplace/usage",
        {"customer_id": customer["id"], "metric_type": "tokens", "amount": 200.0},
    )

    response = client.get(
        f"/api/marketplace/customers/{customer['id']}/usage/tokens",
        params={"start_time": start, "end_time": end},
        headers=_auth_headers(),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["metric_type"] == "tokens"
    assert body["record_count"] == 2
    assert body["total_amount"] == 300.0


def test_generate_metered_invoice_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "frank@example.com"}).json()
    _post(
        client,
        "/api/marketplace/usage",
        {"customer_id": customer["id"], "metric_type": "tokens", "amount": 1000.0},
    )
    _post(
        client,
        "/api/marketplace/usage",
        {"customer_id": customer["id"], "metric_type": "tokens", "amount": 2000.0},
    )

    response = _post(
        client,
        "/api/marketplace/invoices/metered",
        {
            "customer_id": customer["id"],
            "metric_type": "tokens",
            "rate_cents_per_unit": 0.01,
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["id"].startswith("inv_")
    assert body["customer_id"] == customer["id"]
    # 3000 tokens * 0.01 cents/token = 30 cents
    assert body["amount_cents"] == 30
    assert body["status"] == "open"
    assert body["metadata"]["metric_type"] == "tokens"
    assert body["metadata"]["record_count"] == 2


def test_generate_metered_invoice_unknown_customer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(tmp_path, monkeypatch)
    response = _post(
        client,
        "/api/marketplace/invoices/metered",
        {
            "customer_id": "cust_missing",
            "metric_type": "tokens",
            "rate_cents_per_unit": 0.01,
        },
    )
    assert response.status_code == 400, response.text


def test_generate_metered_invoice_negative_rate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(tmp_path, monkeypatch)
    customer = _post(client, "/api/marketplace/customers", {"email": "grace@example.com"}).json()
    response = _post(
        client,
        "/api/marketplace/invoices/metered",
        {
            "customer_id": customer["id"],
            "metric_type": "tokens",
            "rate_cents_per_unit": -1.0,
        },
    )
    assert response.status_code == 400, response.text

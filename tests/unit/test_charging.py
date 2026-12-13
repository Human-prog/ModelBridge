"""Unit tests for the billing charging system.

All Stripe API calls are intercepted via an injectable ``fetch`` callable,
so no network is used and no real Stripe credentials are required.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from modelbridge.billing.charging import (
    ChargingConfigurationError,
    ChargingSystem,
    Customer,
    CustomerNotFoundError,
    PaymentError,
    QuotaExceededError,
    Subscription,
    SubscriptionNotFoundError,
    WebhookError,
    uuid4_hex,
)
from modelbridge.billing.metering import MeteringSystem

# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


class FakeStorage:
    """In-memory stand-in for StorageEngine used to isolate tests."""

    def __init__(self) -> None:
        self._data: dict[str, dict[str, dict]] = {}

    def write_record(self, collection: str, record_id: str, data: dict) -> None:
        self._data.setdefault(collection, {})[record_id] = dict(data)

    def list_records(self, collection: str) -> list[dict]:
        data = self._data.get(collection, {})
        return [{"id": rid, **rec} for rid, rec in data.items()]

    def filter_records(self, collection: str, predicate) -> list[dict]:
        data = self._data.get(collection, {})
        results = []
        for rid, rec in data.items():
            if predicate(rid, rec):
                results.append({"id": rid, **rec})
        return results


def make_fetch(responses: dict[tuple[str, str], tuple[int, str]]):
    """Build a fake ``fetch`` keyed by ``(method, path)``.

    Each entry maps ``("POST", "/customers")`` -> ``(status, json_body)``.
    """

    def fetch(url, method, headers, body):
        path = url.split("/v1", 1)[-1] if "/v1" in url else url
        key = (method.upper(), path)
        if key not in responses:
            raise PaymentError(f"no fake response for {method} {path}")
        status, body = responses[key]
        return status, body

    return fetch


def make_charging_system(fetch=None, metering=None, storage=None):
    from modelbridge.billing.metering import MeteringSystem

    if storage is None:
        storage = FakeStorage()
    if metering is None:
        metering = MeteringSystem(storage=storage)
    return ChargingSystem(
        metering=metering,
        storage=storage,
        fetch=fetch,
    )


# --------------------------------------------------------------------------- #
# uuid4_hex
# --------------------------------------------------------------------------- #


def test_uuid4_hex_returns_hex_string():
    value = uuid4_hex()
    assert len(value) == 12
    int(value, 16)  # raises if not hex


def test_uuid4_hex_unique():
    assert uuid4_hex() != uuid4_hex()


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #


def test_is_configured_false_when_no_key(monkeypatch):
    monkeypatch.delenv("MODELBRIDGE_STRIPE_SECRET_KEY", raising=False)
    sys = make_charging_system()
    assert sys.is_configured() is False


def test_is_configured_true_when_key_set(monkeypatch):
    monkeypatch.setenv("MODELBRIDGE_STRIPE_SECRET_KEY", "sk_test_123")
    sys = make_charging_system()
    assert sys.is_configured() is True


def test_stripe_secret_key_raises_when_missing(monkeypatch):
    monkeypatch.delenv("MODELBRIDGE_STRIPE_SECRET_KEY", raising=False)
    sys = make_charging_system()
    with pytest.raises(ChargingConfigurationError):
        _ = sys.stripe_secret_key


def test_webhook_secret_raises_when_missing(monkeypatch):
    monkeypatch.delenv("MODELBRIDGE_STRIPE_WEBHOOK_SECRET", raising=False)
    sys = make_charging_system()
    with pytest.raises(ChargingConfigurationError):
        _ = sys.webhook_secret


def test_price_id_for_plan_none_when_not_configured(monkeypatch):
    for env in (
        "MODELBRIDGE_STRIPE_PRO_PRICE_ID",
        "MODELBRIDGE_STRIPE_TEAM_PRICE_ID",
        "MODELBRIDGE_STRIPE_ENTERPRISE_PRICE_ID",
    ):
        monkeypatch.delenv(env, raising=False)
    sys = make_charging_system()
    assert sys.price_id_for_plan("pro") is None


def test_price_id_for_plan_reads_env(monkeypatch):
    monkeypatch.setenv("MODELBRIDGE_STRIPE_PRO_PRICE_ID", "price_pro_123")
    sys = make_charging_system()
    assert sys.price_id_for_plan("pro") == "price_pro_123"


# --------------------------------------------------------------------------- #
# Customers
# --------------------------------------------------------------------------- #


def test_create_customer_persists_and_returns():
    responses = {
        ("POST", "/customers"): (
            200,
            json.dumps(
                {
                    "id": "cus_123",
                    "email": "a@example.com",
                    "name": "Acme",
                    "created": 1700000000,
                }
            ),
        )
    }
    sys = make_charging_system(fetch=make_fetch(responses))
    cust = sys.create_customer("org-1", "a@example.com", name="Acme")
    assert cust.org_id == "org-1"
    assert cust.stripe_customer_id == "cus_123"
    assert cust.email == "a@example.com"
    assert cust.name == "Acme"

    # Retrieved from storage.
    again = sys.get_customer("org-1")
    assert again.stripe_customer_id == "cus_123"


def test_create_customer_is_idempotent():
    responses = {
        ("POST", "/customers"): (200, json.dumps({"id": "cus_123", "email": "a@example.com"}))
    }
    sys = make_charging_system(fetch=make_fetch(responses))
    c1 = sys.create_customer("org-1", "a@example.com")
    c2 = sys.create_customer("org-1", "a@example.com")
    # Second call should not hit Stripe again (idempotent via existing record).
    assert c1.stripe_customer_id == c2.stripe_customer_id


def test_get_customer_raises_when_missing():
    sys = make_charging_system()
    with pytest.raises(CustomerNotFoundError):
        sys.get_customer("org-missing")


# --------------------------------------------------------------------------- #
# Metering gate
# --------------------------------------------------------------------------- #


def test_can_upgrade_blocks_over_quota():
    storage = FakeStorage()
    metering = MeteringSystem(storage=storage)
    # Record usage at the free-tier limit.
    metering.record_usage("org-1", "api_requests", 150_000.0)  # over pro limit
    sys = make_charging_system(metering=metering, storage=storage)
    assert sys.can_upgrade("org-1", "pro") is False


def test_can_upgrade_allows_within_quota():
    storage = FakeStorage()
    metering = MeteringSystem(storage=storage)
    metering.record_usage("org-1", "api_requests", 10.0)
    sys = make_charging_system(metering=metering, storage=storage)
    assert sys.can_upgrade("org-1", "pro") is True


def test_require_within_quota_raises_when_over():
    storage = FakeStorage()
    metering = MeteringSystem(storage=storage)
    metering.record_usage("org-1", "api_requests", 150_000.0)  # over pro limit
    sys = make_charging_system(metering=metering, storage=storage)
    with pytest.raises(QuotaExceededError):
        sys.require_within_quota("org-1", "pro")


# --------------------------------------------------------------------------- #
# Subscriptions
# --------------------------------------------------------------------------- #


def test_create_subscription_gates_on_metering():
    storage = FakeStorage()
    metering = MeteringSystem(storage=storage)
    metering.record_usage("org-1", "api_requests", 150_000.0)  # over pro limit
    sys = make_charging_system(metering=metering, storage=storage)

    responses = {
        ("POST", "/customers"): (200, json.dumps({"id": "cus_1", "email": "a@example.com"})),
    }
    sys._fetch = make_fetch(responses)  # customer fetch
    with pytest.raises(QuotaExceededError):
        sys.create_subscription("org-1", "pro", price_id="price_pro_1")


def test_create_subscription_requires_price_id(monkeypatch):
    monkeypatch.delenv("MODELBRIDGE_STRIPE_PRO_PRICE_ID", raising=False)
    storage = FakeStorage()
    metering = MeteringSystem(storage=storage)
    sys = make_charging_system(metering=metering, storage=storage)

    responses = {
        ("POST", "/customers"): (200, json.dumps({"id": "cus_1", "email": "a@example.com"})),
    }
    sys._fetch = make_fetch(responses)
    with pytest.raises(ChargingConfigurationError):
        sys.create_subscription("org-1", "pro")


def test_create_subscription_full_flow():
    storage = FakeStorage()
    metering = MeteringSystem(storage=storage)
    responses = {
        ("POST", "/customers"): (
            200,
            json.dumps({"id": "cus_1", "email": "a@example.com", "created": 1700000000}),
        ),
        ("POST", "/subscriptions"): (
            200,
            json.dumps(
                {
                    "id": "sub_1",
                    "status": "active",
                    "current_period_end": 1702592400,
                }
            ),
        ),
    }
    sys = make_charging_system(metering=metering, storage=storage, fetch=make_fetch(responses))
    sys.create_customer("org-1", "a@example.com")

    sub = sys.create_subscription("org-1", "pro", price_id="price_pro_1")
    assert sub.org_id == "org-1"
    assert sub.plan == "pro"
    assert sub.status == "active"
    assert sub.is_active is True
    assert sub.stripe_subscription_id == "sub_1"

    # Retrieved from storage.
    again = sys.get_subscription("org-1")
    assert again.stripe_subscription_id == "sub_1"


def test_create_subscription_rejects_free_plan():
    sys = make_charging_system()
    with pytest.raises(PaymentError):
        sys.create_subscription("org-1", "free")


def test_cancel_subscription():
    storage = FakeStorage()
    metering = MeteringSystem(storage=storage)
    responses = {
        ("POST", "/customers"): (
            200,
            json.dumps({"id": "cus_1", "email": "a@example.com", "created": 1700000000}),
        ),
        ("POST", "/subscriptions"): (
            200,
            json.dumps({"id": "sub_1", "status": "active", "current_period_end": 1702592400}),
        ),
        ("DELETE", "/subscriptions/sub_1"): (
            200,
            json.dumps({"id": "sub_1", "status": "canceled"}),
        ),
    }
    sys = make_charging_system(metering=metering, storage=storage, fetch=make_fetch(responses))
    sys.create_customer("org-1", "a@example.com")

    sub = sys.create_subscription("org-1", "pro", price_id="price_pro_1")
    assert sub.status == "active"

    canceled = sys.cancel_subscription("org-1")
    assert canceled.status == "canceled"

    again = sys.get_subscription("org-1")
    assert again.status == "canceled"


def test_cancel_subscription_raises_when_none():
    sys = make_charging_system()
    with pytest.raises(SubscriptionNotFoundError):
        sys.cancel_subscription("org-missing")


def test_list_subscriptions_returns_all():
    storage = FakeStorage()
    metering = MeteringSystem(storage=storage)
    responses = {
        ("POST", "/customers"): (
            200,
            json.dumps({"id": "cus_1", "email": "a@example.com", "created": 1700000000}),
        ),
        ("POST", "/subscriptions"): (
            200,
            json.dumps({"id": "sub_1", "status": "active", "current_period_end": 1702592400}),
        ),
    }
    sys = make_charging_system(metering=metering, storage=storage, fetch=make_fetch(responses))
    sys.create_customer("org-1", "a@example.com")
    sys.create_subscription("org-1", "pro", price_id="price_pro_1")
    subs = sys.list_subscriptions()
    assert len(subs) == 1
    assert subs[0].org_id == "org-1"


# --------------------------------------------------------------------------- #
# Payment intents
# --------------------------------------------------------------------------- #


def test_create_payment_intent_full_flow():
    storage = FakeStorage()
    metering = MeteringSystem(storage=storage)
    responses = {
        ("POST", "/payment_intents"): (
            200,
            json.dumps(
                {
                    "id": "pi_1",
                    "status": "requires_payment_method",
                    "client_secret": "pi_1_secret_abc",
                    "created": 1700000000,
                }
            ),
        )
    }
    sys = make_charging_system(metering=metering, storage=storage, fetch=make_fetch(responses))

    intent = sys.create_payment_intent("org-1", 5000, currency="usd")
    assert intent.org_id == "org-1"
    assert intent.amount == 5000
    assert intent.currency == "usd"
    assert intent.client_secret == "pi_1_secret_abc"  # noqa: S105 -- test fixture value
    assert intent.succeeded is False

    again = sys.get_payment_intent("org-1", intent.id)
    assert again.stripe_payment_intent_id == "pi_1"


def test_create_payment_intent_with_existing_customer():
    storage = FakeStorage()
    metering = MeteringSystem(storage=storage)
    responses = {
        ("POST", "/customers"): (
            200,
            json.dumps({"id": "cus_1", "email": "a@example.com", "created": 1700000000}),
        ),
        ("POST", "/payment_intents"): (
            200,
            json.dumps(
                {
                    "id": "pi_1",
                    "status": "succeeded",
                    "client_secret": "pi_1_secret_abc",
                    "created": 1700000000,
                }
            ),
        ),
    }
    sys = make_charging_system(metering=metering, storage=storage, fetch=make_fetch(responses))
    sys.create_customer("org-1", "a@example.com")
    intent = sys.create_payment_intent("org-1", 5000, customer_email="a@example.com")
    assert intent.succeeded is True


def test_get_payment_intent_raises_when_missing():
    sys = make_charging_system()
    with pytest.raises(PaymentError):
        sys.get_payment_intent("org-1", "pi_missing")


# --------------------------------------------------------------------------- #
# Webhooks
# --------------------------------------------------------------------------- #


def _make_signature(payload: bytes, secret: str, timestamp: int | None = None) -> str:
    import hashlib
    import hmac

    if timestamp is None:
        timestamp = int(datetime.now(UTC).timestamp())
    signed = f"{timestamp}.".encode("ascii") + payload
    sig = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={sig}"


def test_verify_webhook_signature_valid(monkeypatch):
    monkeypatch.setenv("MODELBRIDGE_STRIPE_WEBHOOK_SECRET", "whsec_test")
    sys = make_charging_system()
    payload = b'{"id":"evt_1","type":"invoice.paid"}'
    sig = _make_signature(payload, "whsec_test")
    # Should not raise.
    sys.verify_webhook_signature(payload, sig)


def test_verify_webhook_signature_missing_header(monkeypatch):
    monkeypatch.setenv("MODELBRIDGE_STRIPE_WEBHOOK_SECRET", "whsec_test")
    sys = make_charging_system()
    with pytest.raises(WebhookError):
        sys.verify_webhook_signature(b"{}", None)


def test_verify_webhook_signature_bad_signature(monkeypatch):
    monkeypatch.setenv("MODELBRIDGE_STRIPE_WEBHOOK_SECRET", "whsec_test")
    sys = make_charging_system()
    with pytest.raises(WebhookError):
        sys.verify_webhook_signature(b"{}", "t=123,v1=badsig")


def test_verify_webhook_signature_expired(monkeypatch):
    monkeypatch.setenv("MODELBRIDGE_STRIPE_WEBHOOK_SECRET", "whsec_test")
    sys = make_charging_system()
    payload = b'{"id":"evt_1","type":"invoice.paid"}'
    sig = _make_signature(
        payload, "whsec_test", timestamp=int(datetime.now(UTC).timestamp()) - 1000
    )
    with pytest.raises(WebhookError):
        sys.verify_webhook_signature(payload, sig)


def test_handle_webhook_invoice_paid_updates_subscription():
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("MODELBRIDGE_STRIPE_WEBHOOK_SECRET", "whsec_test")
    storage = FakeStorage()
    metering = MeteringSystem(storage=storage)
    sys = make_charging_system(metering=metering, storage=storage)

    # Pre-create a subscription via storage directly (bypassing Stripe).
    from modelbridge.billing.charging import Subscription

    sub = Subscription(
        id="sub-local-1",
        org_id="org-1",
        stripe_customer_id="cus_1",
        stripe_subscription_id="sub_stripe_1",
        plan="pro",
        status="incomplete",
        created_at=datetime.now(UTC).isoformat(),
        updated_at=datetime.now(UTC).isoformat(),
    )
    storage.write_record("subscriptions", sub.id, sub.to_storage_dict())

    # Also register the customer so org lookup works.
    cust = Customer(
        id="cust-local-1",
        org_id="org-1",
        stripe_customer_id="cus_1",
        email="a@example.com",
        name=None,
        created_at=datetime.now(UTC).isoformat(),
    )
    storage.write_record("customers", cust.id, cust.to_storage_dict())

    event = {
        "id": "evt_1",
        "type": "invoice.paid",
        "data": {
            "object": {
                "subscription": "sub_stripe_1",
                "customer": "cus_1",
                "lines": {"data": [{"period": {"end": 1702592400}}]},
            }
        },
    }
    payload = json.dumps(event).encode("utf-8")
    sig = _make_signature(payload, "whsec_test")

    result = sys.handle_webhook(payload, sig)
    assert result["handled"] is True
    assert result["status"] == "active"

    updated = sys.get_subscription("org-1")
    assert updated.status == "active"


def test_handle_webhook_payment_failed_updates_subscription():
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("MODELBRIDGE_STRIPE_WEBHOOK_SECRET", "whsec_test")
    storage = FakeStorage()
    metering = MeteringSystem(storage=storage)
    sys = make_charging_system(metering=metering, storage=storage)

    sub = Subscription(
        id="sub-local-2",
        org_id="org-1",
        stripe_customer_id="cus_1",
        stripe_subscription_id="sub_stripe_2",
        plan="pro",
        status="active",
        created_at=datetime.now(UTC).isoformat(),
        updated_at=datetime.now(UTC).isoformat(),
    )
    storage.write_record("subscriptions", sub.id, sub.to_storage_dict())

    event = {
        "id": "evt_2",
        "type": "invoice.payment_failed",
        "data": {"object": {"subscription": "sub_stripe_2", "customer": "cus_1"}},
    }
    payload = json.dumps(event).encode("utf-8")
    sig = _make_signature(payload, "whsec_test")

    result = sys.handle_webhook(payload, sig)
    assert result["handled"] is True
    assert result["status"] == "past_due"

    updated = sys.get_subscription("org-1")
    assert updated.status == "past_due"


def test_handle_webhook_subscription_deleted_cancels():
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("MODELBRIDGE_STRIPE_WEBHOOK_SECRET", "whsec_test")
    storage = FakeStorage()
    metering = MeteringSystem(storage=storage)
    sys = make_charging_system(metering=metering, storage=storage)

    sub = Subscription(
        id="sub-local-3",
        org_id="org-1",
        stripe_customer_id="cus_1",
        stripe_subscription_id="sub_stripe_3",
        plan="pro",
        status="active",
        created_at=datetime.now(UTC).isoformat(),
        updated_at=datetime.now(UTC).isoformat(),
    )
    storage.write_record("subscriptions", sub.id, sub.to_storage_dict())

    event = {
        "id": "evt_3",
        "type": "customer.subscription.deleted",
        "data": {"object": {"id": "sub_stripe_3"}},
    }
    payload = json.dumps(event).encode("utf-8")
    sig = _make_signature(payload, "whsec_test")

    result = sys.handle_webhook(payload, sig)
    assert result["handled"] is True
    assert result["status"] == "canceled"

    updated = sys.get_subscription("org-1")
    assert updated.status == "canceled"


def test_handle_webhook_unhandled_event_type():
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("MODELBRIDGE_STRIPE_WEBHOOK_SECRET", "whsec_test")
    sys = make_charging_system()

    event = {"id": "evt_9", "type": "some.unknown.event", "data": {"object": {}}}
    payload = json.dumps(event).encode("utf-8")
    sig = _make_signature(payload, "whsec_test")

    result = sys.handle_webhook(payload, sig)
    assert result["handled"] is False
    assert result["reason"] == "unhandled event type"


def test_handle_webhook_bad_json_raises():
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("MODELBRIDGE_STRIPE_WEBHOOK_SECRET", "whsec_test")
    sys = make_charging_system()
    with pytest.raises(WebhookError):
        sys.handle_webhook(b"not json", "t=1,v1=x")


# --------------------------------------------------------------------------- #
# Billing summary
# --------------------------------------------------------------------------- #


def test_billing_summary_free_org():
    storage = FakeStorage()
    metering = MeteringSystem(storage=storage)
    metering.record_usage("org-1", "api_requests", 50.0)
    sys = make_charging_system(metering=metering, storage=storage)

    summary = sys.billing_summary("org-1")
    assert summary["org_id"] == "org-1"
    assert summary["plan"] == "free"
    assert summary["customer_id"] is None
    assert summary["subscription_status"] is None
    assert summary["within_quota"] is True


def test_billing_summary_paid_org():
    storage = FakeStorage()
    metering = MeteringSystem(storage=storage)
    responses = {
        ("POST", "/customers"): (
            200,
            json.dumps({"id": "cus_1", "email": "a@example.com", "created": 1700000000}),
        ),
        ("POST", "/subscriptions"): (
            200,
            json.dumps({"id": "sub_1", "status": "active", "current_period_end": 1702592400}),
        ),
    }
    sys = make_charging_system(metering=metering, storage=storage, fetch=make_fetch(responses))
    sys.create_customer("org-1", "a@example.com")
    sys.create_subscription("org-1", "team", price_id="price_team_1")

    summary = sys.billing_summary("org-1")
    assert summary["plan"] == "team"
    assert summary["customer_id"] == "cus_1"
    assert summary["subscription_status"] == "active"
    assert summary["subscription_active"] is True

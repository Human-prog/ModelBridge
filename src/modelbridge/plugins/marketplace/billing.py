"""Customer accounts, subscriptions, and billing lifecycle for the marketplace.

Persistent JSON stores (atomic write via tmp + os.replace) under
``MODELBRIDGE_MARKETPLACE_DIR`` (default ``~/.modelbridge/marketplace``):

* ``accounts.json``        - Customer records
* ``subscriptions.json``   - Subscription records
* ``invoices.json``        - Invoice records
* ``receipts/``            - One receipt JSON per paid invoice
* ``usage.json``           - Append-only usage records for metered billing

All timestamps are UTC ISO-8601 strings. Subscription/trial expiry is enforced
lazily: an expired trialing subscription is reported as ``past_due`` and
denied entitlement the next time it is inspected.

Limitations documented here (not hidden):
- No payment processor integration beyond Stripe checkout (P0). Invoices are
  marked paid via the /pay endpoint or Stripe webhook reconciliation.
- Receipts are stored as JSON files; email delivery is a logged stub. Wire an
  SMTP/SendGrid/SES sender at P5 when a delivery provider is configured.
- Single-process file store; no cross-process locking. Deploy one worker.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TypeVar
from uuid import uuid4

import jwt
from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel, Field

_LOGGER = logging.getLogger(__name__)

_JWT_SECRET = os.environ.get("MODELBRIDGE_MARKETPLACE_SECRET")
_MIN_JWT_SECRET_BYTES = 32

# Serializes all read-modify-write cycles on the JSON file stores so that
# concurrent request threads cannot clobber each other's updates.  A reentrant
# lock is used because some public mutation functions call other mutation
# functions internally (e.g. create_subscription -> _attach_subscription_to_customer,
# update_subscription_plan -> record_invoice).
_STORE_LOCK = threading.RLock()


def _require_auth(authorization: str | None) -> str:
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="authorization required"
        )
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid authorization header"
        )
    token = parts[1]
    if not _JWT_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="marketplace not configured",
        )
    try:
        jwt.decode(token, _JWT_SECRET, algorithms=["HS256"])
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=f"invalid token: {exc}"
        ) from None
    return token


T = TypeVar("T")


def with_store_lock(func: Callable[..., T]) -> Callable[..., T]:
    """Decorator: wrap a store-mutating function in _STORE_LOCK."""

    def wrapper(*args: object, **kwargs: object) -> T:
        with _STORE_LOCK:
            return func(*args, **kwargs)

    return wrapper


MARKETPLACE_DIR = Path(
    os.environ.get(
        "MODELBRIDGE_MARKETPLACE_DIR",
        str(Path.home() / ".modelbridge" / "marketplace"),
    )
)
ACCOUNTS_PATH = MARKETPLACE_DIR / "accounts.json"
SUBSCRIPTIONS_PATH = MARKETPLACE_DIR / "subscriptions.json"
INVOICES_PATH = MARKETPLACE_DIR / "invoices.json"
RECEIPTS_DIR = MARKETPLACE_DIR / "receipts"
USAGE_PATH = MARKETPLACE_DIR / "usage.json"

for _path in (MARKETPLACE_DIR, RECEIPTS_DIR):
    _path.mkdir(parents=True, exist_ok=True)

router = APIRouter(prefix="/api/marketplace", tags=["billing"])

# Plan catalog. price_cents in minor units of currency. ``plugins`` lists the
# premium plugin names entitled under this plan (aligned with packages.PREMIUM_PLUGINS).
PLANS: dict[str, dict[str, Any]] = {
    "free": {
        "name": "Free",
        "price_cents": 0,
        "currency": "usd",
        "interval": "month",
        "plugins": [],
    },
    "pro": {
        "name": "Pro",
        "price_cents": 1999,
        "currency": "usd",
        "interval": "month",
        "plugins": ["premium_plugin"],
    },
    "team": {
        "name": "Team",
        "price_cents": 9999,
        "currency": "usd",
        "interval": "month",
        "plugins": ["premium_plugin", "team_collaboration", "shared_projects"],
    },
    "enterprise": {
        "name": "Enterprise",
        "price_cents": 9999,
        "currency": "usd",
        "interval": "month",
        "plugins": ["premium_plugin", "premium_plugin_a"],
    },
}

DEFAULT_TRIAL_DAYS = int(os.environ.get("MODELBRIDGE_TRIAL_DAYS", "14"))

SUBSCRIPTION_STATUSES = {
    "incomplete",
    "active",
    "trialing",
    "past_due",
    "canceled",
    "unpaid",
    "incomplete_expired",
}
INVOICE_STATUSES = {"draft", "open", "paid", "voided", "uncollectible"}


class BillingError(RuntimeError):
    """Raised for billing domain violations (unknown customer/plan, etc.)."""


# --------------------------------------------------------------------------- #
# Stores
# --------------------------------------------------------------------------- #


def _iso_now() -> str:
    return datetime.now(UTC).isoformat()


def _load_json(path: Path, default: Any) -> Any:
    try:
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return default
    except json.JSONDecodeError as exc:
        _LOGGER.error("Corrupt store %s: %s", path, exc)
        return default


def _save_json(path: Path, data: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)


def _load_store(path: Path, default: Any) -> Any:
    return _load_json(path, default)


def _save_store(path: Path, data: Any) -> None:
    _save_json(path, data)


# --------------------------------------------------------------------------- #
# Models
# --------------------------------------------------------------------------- #


class Customer(BaseModel):
    id: str
    email: str
    username: str | None = None
    created_at: str
    status: str = "active"  # active | suspended
    license_ids: list[str] = Field(default_factory=list)
    subscription_ids: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump()


class Subscription(BaseModel):
    id: str
    customer_id: str
    plan_id: str
    status: str = "incomplete"  # incomplete | active | trialing | past_due | canceled | unpaid | incomplete_expired
    price_cents: int = 0
    currency: str = "usd"
    interval: str = "month"  # month | year
    current_period_start: str | None = None
    current_period_end: str | None = None
    trial_start: str | None = None
    trial_end: str | None = None
    cancel_at_period_end: bool = False
    canceled_at: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump()


class Invoice(BaseModel):
    id: str
    customer_id: str
    subscription_id: str | None = None
    amount_cents: int
    currency: str = "usd"
    status: str = "open"  # draft | open | paid | voided | uncollectible
    issued_at: str
    due_at: str | None = None
    paid_at: str | None = None
    receipt_url: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump()


class UsageRecord(BaseModel):
    id: str
    customer_id: str
    metric_type: str  # e.g. "tokens", "requests", "compute_seconds"
    amount: float
    timestamp: str
    metadata: dict[str, Any] = Field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump()


# --------------------------------------------------------------------------- #
# Customer store
# --------------------------------------------------------------------------- #


def _customers() -> dict[str, dict[str, Any]]:
    raw = _load_store(ACCOUNTS_PATH, {})
    return raw if isinstance(raw, dict) else {}


def _save_customers(data: dict[str, dict[str, Any]]) -> None:
    _save_store(ACCOUNTS_PATH, data)


@with_store_lock
def create_customer(email: str, username: str | None = None) -> Customer:
    if "@" not in email or not email.strip():
        raise BillingError("invalid email")
    customer = Customer(
        id=f"cust_{uuid4().hex[:16]}",
        email=email.strip().lower(),
        username=username.strip() if username else None,
        created_at=_iso_now(),
    )
    data = _customers()
    data[customer.id] = customer.to_dict()
    _save_customers(data)
    _LOGGER.info("Created customer %s (%s)", customer.id, customer.email)
    return customer


def get_customer(customer_id: str) -> Customer | None:
    data = _customers()
    if customer_id not in data:
        return None
    return Customer(**data[customer_id])


def list_customers() -> list[Customer]:
    return [Customer(**c) for c in _customers().values()]


@with_store_lock
def set_customer_status(customer_id: str, status: str) -> Customer:
    customer = get_customer(customer_id)
    if customer is None:
        raise BillingError(f"customer {customer_id} not found")
    customer.status = status
    data = _customers()
    data[customer.id] = customer.to_dict()
    _save_customers(data)
    return customer


# --------------------------------------------------------------------------- #
# Subscription store
# --------------------------------------------------------------------------- #


def _subscriptions() -> dict[str, dict[str, Any]]:
    raw = _load_store(SUBSCRIPTIONS_PATH, {})
    return raw if isinstance(raw, dict) else {}


def _save_subscriptions(data: dict[str, dict[str, Any]]) -> None:
    _save_store(SUBSCRIPTIONS_PATH, data)


def _interval_delta(interval: str) -> timedelta:
    if interval == "year":
        return timedelta(days=365)
    return timedelta(days=30)


@with_store_lock
def create_subscription(
    customer_id: str,
    plan_id: str,
    trial_days: int | None = None,
) -> Subscription:
    if get_customer(customer_id) is None:
        raise BillingError(f"customer {customer_id} not found")
    plan = PLANS.get(plan_id)
    if plan is None:
        raise BillingError(f"unknown plan {plan_id}")

    now = datetime.now(UTC)
    price_cents = int(plan.get("price_cents", 0) or 0)
    interval = str(plan.get("interval", "month"))

    if trial_days and int(trial_days) > 0:
        trial_start = now
        trial_end = now + timedelta(days=int(trial_days))
        status = "trialing"
        period_end = trial_end
    else:
        trial_start = None
        trial_end = None
        status = "active"
        period_end = now + _interval_delta(interval)

    subscription = Subscription(
        id=f"sub_{uuid4().hex[:16]}",
        customer_id=customer_id,
        plan_id=plan_id,
        status=status,
        price_cents=price_cents,
        currency=str(plan.get("currency", "usd")),
        interval=interval,
        current_period_start=_iso_now(),
        current_period_end=period_end.isoformat(),
        trial_start=trial_start.isoformat() if trial_start else None,
        trial_end=trial_end.isoformat() if trial_end else None,
    )
    data = _subscriptions()
    data[subscription.id] = subscription.to_dict()
    _save_subscriptions(data)
    _attach_subscription_to_customer(customer_id, subscription.id)
    _LOGGER.info(
        "Created subscription %s for customer %s plan %s status %s",
        subscription.id,
        customer_id,
        plan_id,
        status,
    )
    return subscription


def get_subscription(subscription_id: str) -> Subscription | None:
    data = _subscriptions()
    if subscription_id not in data:
        return None
    return Subscription(**data[subscription_id])


def list_subscriptions() -> list[Subscription]:
    return [Subscription(**s) for s in _subscriptions().values()]


def list_customer_subscriptions(customer_id: str) -> list[Subscription]:
    return [
        Subscription(**s) for s in _subscriptions().values() if s.get("customer_id") == customer_id
    ]


@with_store_lock
def _attach_subscription_to_customer(customer_id: str, subscription_id: str) -> None:
    customer = get_customer(customer_id)
    if customer is None:
        return
    ids = list(customer.subscription_ids)
    if subscription_id not in ids:
        ids.append(subscription_id)
    customer.subscription_ids = ids
    data = _customers()
    data[customer.id] = customer.to_dict()
    _save_customers(data)


@with_store_lock
def cancel_subscription(subscription_id: str, at_period_end: bool = True) -> Subscription:
    subscription = get_subscription(subscription_id)
    if subscription is None:
        raise BillingError(f"subscription {subscription_id} not found")
    now = datetime.now(UTC)
    if at_period_end:
        subscription.cancel_at_period_end = True
    else:
        subscription.status = "canceled"
        subscription.canceled_at = _iso_now()
        subscription.current_period_end = now.isoformat()
        subscription.cancel_at_period_end = False
    data = _subscriptions()
    data[subscription.id] = subscription.to_dict()
    _save_subscriptions(data)
    _LOGGER.info(
        "Canceled subscription %s at_period_end=%s",
        subscription_id,
        at_period_end,
    )
    return subscription


@with_store_lock
def update_subscription_plan(subscription_id: str, new_plan_id: str) -> Subscription:
    subscription = get_subscription(subscription_id)
    if subscription is None:
        raise BillingError(f"subscription {subscription_id} not found")
    old_plan = PLANS.get(subscription.plan_id)
    new_plan = PLANS.get(new_plan_id)
    if old_plan is None or new_plan is None:
        raise BillingError("unknown plan")

    now = datetime.now(UTC)
    # Proration credit for unused time on the old plan, applied as an invoice line item.
    credit_cents = 0
    period_end = subscription.current_period_end
    period_start = subscription.current_period_start
    if period_end is not None and period_start is not None:
        period_end_dt = datetime.fromisoformat(period_end)
        if period_end_dt > now:
            total_days = max((period_end_dt - datetime.fromisoformat(period_start)).days, 1)
            remaining_days = max((period_end_dt - now).days, 0)
            credit_cents = round(
                (remaining_days / total_days) * int(old_plan.get("price_cents", 0) or 0)
            )

    interval = str(new_plan.get("interval", "month"))
    subscription.plan_id = new_plan_id
    subscription.price_cents = int(new_plan.get("price_cents", 0) or 0)
    subscription.interval = interval
    subscription.status = "active"
    subscription.cancel_at_period_end = False
    subscription.current_period_start = _iso_now()
    subscription.current_period_end = (now + _interval_delta(interval)).isoformat()
    data = _subscriptions()
    data[subscription.id] = subscription.to_dict()
    _save_subscriptions(data)

    if credit_cents > 0:
        record_invoice(
            subscription.customer_id,
            subscription.id,
            -credit_cents,
            metadata={"type": "proration_credit", "from_plan": subscription.plan_id},
        )
    _LOGGER.info(
        "Updated subscription %s to plan %s (proration credit %d cents)",
        subscription_id,
        new_plan_id,
        credit_cents,
    )
    return subscription


# --------------------------------------------------------------------------- #
# Trial expiry enforcement
# --------------------------------------------------------------------------- #


@with_store_lock
def enforce_trial_expiry(subscription: Subscription) -> Subscription:
    """Mark an expired trialing subscription as past_due and deny entitlement."""
    if subscription.status != "trialing" or not subscription.trial_end:
        return subscription
    trial_end = datetime.fromisoformat(subscription.trial_end)
    if datetime.now(UTC) > trial_end:
        subscription.status = "past_due"
        data = _subscriptions()
        data[subscription.id] = subscription.to_dict()
        _save_subscriptions(data)
        _LOGGER.info("Trial expired for subscription %s -> past_due", subscription.id)
    return subscription


# --------------------------------------------------------------------------- #
# Invoice store
# --------------------------------------------------------------------------- #


def _invoices() -> dict[str, dict[str, Any]]:
    raw = _load_store(INVOICES_PATH, {})
    return raw if isinstance(raw, dict) else {}


def _save_invoices(data: dict[str, dict[str, Any]]) -> None:
    _save_store(INVOICES_PATH, data)


@with_store_lock
def record_invoice(
    customer_id: str,
    subscription_id: str | None,
    amount_cents: int,
    status: str = "open",
    metadata: dict[str, Any] | None = None,
) -> Invoice:
    if get_customer(customer_id) is None:
        raise BillingError(f"customer {customer_id} not found")
    if status not in INVOICE_STATUSES:
        raise BillingError(f"invalid invoice status {status}")
    invoice = Invoice(
        id=f"inv_{uuid4().hex[:16]}",
        customer_id=customer_id,
        subscription_id=subscription_id,
        amount_cents=int(amount_cents),
        status=status,
        issued_at=_iso_now(),
        due_at=(datetime.now(UTC) + timedelta(days=30)).isoformat(),
        metadata=metadata or {},
    )
    data = _invoices()
    data[invoice.id] = invoice.to_dict()
    _save_invoices(data)
    _LOGGER.info(
        "Recorded invoice %s for customer %s (%d cents)", invoice.id, customer_id, amount_cents
    )
    return invoice


def get_invoice(invoice_id: str) -> Invoice | None:
    data = _invoices()
    if invoice_id not in data:
        return None
    return Invoice(**data[invoice_id])


def list_customer_invoices(customer_id: str) -> list[Invoice]:
    return [Invoice(**inv) for inv in _invoices().values() if inv.get("customer_id") == customer_id]


@with_store_lock
def pay_invoice(invoice_id: str) -> Invoice:
    invoice = get_invoice(invoice_id)
    if invoice is None:
        raise BillingError(f"invoice {invoice_id} not found")
    invoice.status = "paid"
    invoice.paid_at = _iso_now()
    data = _invoices()
    data[invoice.id] = invoice.to_dict()
    _save_invoices(data)
    return invoice


# --------------------------------------------------------------------------- #
# Receipts
# --------------------------------------------------------------------------- #


@with_store_lock
def generate_receipt(invoice_id: str) -> dict[str, Any]:
    invoice = get_invoice(invoice_id)
    if invoice is None:
        raise BillingError(f"invoice {invoice_id} not found")
    if invoice.status != "paid":
        raise BillingError(f"invoice {invoice_id} is not paid")
    receipt = {
        "receipt_id": f"rcpt_{uuid4().hex[:16]}",
        "invoice_id": invoice_id,
        "customer_id": invoice.customer_id,
        "amount_cents": invoice.amount_cents,
        "currency": invoice.currency,
        "issued_at": invoice.paid_at or invoice.issued_at,
        "status": "issued",
    }
    RECEIPTS_DIR.mkdir(parents=True, exist_ok=True)
    # Receipt filenames are derived from an invoice id, so restrict them to a
    # safe basename before touching the filesystem.  Invoice ids are normally
    # generated, but callers may pass arbitrary strings.
    safe_invoice_id = os.path.basename(invoice_id)
    if (
        "/" in invoice_id
        or "\\" in invoice_id
        or invoice_id in ("", ".", "..")
        or safe_invoice_id != invoice_id
    ):
        raise BillingError("invalid invoice id")
    receipt_path = RECEIPTS_DIR / f"{safe_invoice_id}.json"
    _save_json(receipt_path, receipt)
    invoice.receipt_url = f"/api/marketplace/invoices/{invoice_id}/receipt"
    data = _invoices()
    data[invoice_id] = invoice.to_dict()
    _save_invoices(data)
    _LOGGER.info("Issued receipt %s for invoice %s", receipt["receipt_id"], invoice_id)
    return receipt


# --------------------------------------------------------------------------- #
# Usage metering store
# --------------------------------------------------------------------------- #


def _usages() -> dict[str, dict[str, Any]]:
    raw = _load_store(USAGE_PATH, {})
    return raw if isinstance(raw, dict) else {}


def _save_usages(data: dict[str, dict[str, Any]]) -> None:
    _save_store(USAGE_PATH, data)


@with_store_lock
def record_usage(
    customer_id: str,
    metric_type: str,
    amount: float,
    metadata: dict[str, Any] | None = None,
) -> UsageRecord:
    """Record a usage event for a customer under a given metric type.

    Usage events are append-only records keyed by a UUID id. They are later
    aggregated by ``aggregate_usage`` for metered invoicing.
    """
    if get_customer(customer_id) is None:
        raise BillingError(f"customer {customer_id} not found")
    if not metric_type or not metric_type.strip():
        raise BillingError("metric_type must be a non-empty string")
    if amount < 0:
        raise BillingError("amount must be non-negative")

    record = UsageRecord(
        id=f"usage_{uuid4().hex[:16]}",
        customer_id=customer_id,
        metric_type=metric_type.strip(),
        amount=float(amount),
        timestamp=_iso_now(),
        metadata=metadata or {},
    )
    data = _usages()
    data[record.id] = record.to_dict()
    _save_usages(data)
    _LOGGER.info(
        "Recorded usage %s for customer %s metric %s amount %s",
        record.id,
        customer_id,
        metric_type,
        amount,
    )
    return record


def aggregate_usage(
    customer_id: str,
    metric_type: str,
    start_time: str | None = None,
    end_time: str | None = None,
) -> dict[str, Any]:
    """Aggregate usage for a customer/metric over an optional time window.

    Returns total amount, count, and the per-record list within the window.
    """
    if get_customer(customer_id) is None:
        raise BillingError(f"customer {customer_id} not found")

    start_dt = datetime.fromisoformat(start_time) if start_time else None
    end_dt = datetime.fromisoformat(end_time) if end_time else None

    total = 0.0
    count = 0
    records: list[dict[str, Any]] = []
    for rec in _usages().values():
        if rec.get("customer_id") != customer_id:
            continue
        if rec.get("metric_type") != metric_type:
            continue
        ts = datetime.fromisoformat(rec.get("timestamp", ""))
        if start_dt is not None and ts < start_dt:
            continue
        if end_dt is not None and ts >= end_dt:
            continue
        total += float(rec.get("amount", 0))
        count += 1
        records.append(rec)

    return {
        "customer_id": customer_id,
        "metric_type": metric_type,
        "total_amount": round(total, 6),
        "record_count": count,
        "start_time": start_time,
        "end_time": end_time,
        "records": records,
    }


def list_usage(customer_id: str) -> list[UsageRecord]:
    """List all usage records for a customer, newest first."""
    if get_customer(customer_id) is None:
        raise BillingError(f"customer {customer_id} not found")
    records = [UsageRecord(**r) for r in _usages().values() if r.get("customer_id") == customer_id]
    records.sort(key=lambda r: r.timestamp, reverse=True)
    return records


@with_store_lock
def generate_metered_invoice(
    customer_id: str,
    subscription_id: str | None,
    metric_type: str,
    rate_cents_per_unit: float,
    start_time: str | None = None,
    end_time: str | None = None,
) -> Invoice:
    """Generate a metered invoice from aggregated usage.

    The invoice amount is ``total_amount * rate_cents_per_unit`` rounded to
    whole cents. Usage within ``[start_time, end_time)`` is billed.
    """
    if get_customer(customer_id) is None:
        raise BillingError(f"customer {customer_id} not found")
    if rate_cents_per_unit < 0:
        raise BillingError("rate_cents_per_unit must be non-negative")

    agg = aggregate_usage(customer_id, metric_type, start_time=start_time, end_time=end_time)
    amount_cents = round(agg["total_amount"] * rate_cents_per_unit)
    metadata: dict[str, Any] = {
        "type": "metered",
        "metric_type": metric_type,
        "rate_cents_per_unit": rate_cents_per_unit,
        "record_count": agg["record_count"],
        "total_amount": agg["total_amount"],
    }
    if start_time is not None:
        metadata["start_time"] = start_time
    if end_time is not None:
        metadata["end_time"] = end_time

    invoice = Invoice(
        id=f"inv_{uuid4().hex[:16]}",
        customer_id=customer_id,
        subscription_id=subscription_id,
        amount_cents=amount_cents,
        status="open",
        issued_at=_iso_now(),
        due_at=(datetime.now(UTC) + timedelta(days=30)).isoformat(),
        metadata=metadata,
    )
    data = _invoices()
    data[invoice.id] = invoice.to_dict()
    _save_invoices(data)
    _LOGGER.info(
        "Generated metered invoice %s for customer %s metric %s (%d cents from %d records)",
        invoice.id,
        customer_id,
        metric_type,
        amount_cents,
        agg["record_count"],
    )
    return invoice


# --------------------------------------------------------------------------- #
# Entitlements
# --------------------------------------------------------------------------- #


def customer_entitlement(customer_id: str, plugin_name: str) -> dict[str, Any]:
    if get_customer(customer_id) is None:
        return {
            "entitled": False,
            "reason": "customer_not_found",
            "customer_id": customer_id,
            "plugin_name": plugin_name,
        }

    for subscription in list_customer_subscriptions(customer_id):
        enforce_trial_expiry(subscription)
        if subscription.status not in ("active", "trialing"):
            continue
        plan = PLANS.get(subscription.plan_id, {})
        if plugin_name not in plan.get("plugins", []):
            continue
        period_end = subscription.current_period_end
        if period_end is not None and datetime.now(UTC) > datetime.fromisoformat(period_end):
            continue
        trial_end = subscription.trial_end
        if (
            subscription.status == "trialing"
            and trial_end is not None
            and datetime.now(UTC) > datetime.fromisoformat(trial_end)
        ):
            continue
        return {
            "entitled": True,
            "reason": "active_subscription",
            "customer_id": customer_id,
            "plugin_name": plugin_name,
            "subscription": subscription.to_dict(),
            "expires_at": subscription.current_period_end or subscription.trial_end,
        }

    return {
        "entitled": False,
        "reason": "no_active_entitlement",
        "customer_id": customer_id,
        "plugin_name": plugin_name,
    }


# --------------------------------------------------------------------------- #
# API
# --------------------------------------------------------------------------- #


class CreateCustomerRequest(BaseModel):
    email: str
    username: str | None = None


class CreateSubscriptionRequest(BaseModel):
    customer_id: str
    plan_id: str
    trial_days: int | None = None


class CancelSubscriptionRequest(BaseModel):
    at_period_end: bool = True


class UpdatePlanRequest(BaseModel):
    new_plan_id: str


class RecordInvoiceRequest(BaseModel):
    customer_id: str
    subscription_id: str | None = None
    amount_cents: int
    status: str = "open"


class EntitlementResponse(BaseModel):
    entitled: bool
    reason: str
    customer_id: str
    plugin_name: str
    subscription: dict[str, Any] | None = None
    expires_at: str | None = None


@router.post("/customers", status_code=status.HTTP_201_CREATED)
def create_customer_endpoint(
    request: CreateCustomerRequest, authorization: str | None = Header(None)
) -> dict[str, Any]:
    _require_auth(authorization)
    try:
        customer = create_customer(request.email, request.username)
    except BillingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return customer.to_dict()


@router.get("/customers/{customer_id}")
def get_customer_endpoint(
    customer_id: str, authorization: str | None = Header(None)
) -> dict[str, Any]:
    _require_auth(authorization)
    customer = get_customer(customer_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="customer not found")
    return customer.to_dict()


@router.post("/subscriptions", status_code=status.HTTP_201_CREATED)
def create_subscription_endpoint(
    request: CreateSubscriptionRequest, authorization: str | None = Header(None)
) -> dict[str, Any]:
    _require_auth(authorization)
    try:
        subscription = create_subscription(request.customer_id, request.plan_id, request.trial_days)
    except BillingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return subscription.to_dict()


@router.post("/subscriptions/{subscription_id}/cancel")
def cancel_subscription_endpoint(
    subscription_id: str,
    request: CancelSubscriptionRequest,
    authorization: str | None = Header(None),
) -> dict[str, Any]:
    _require_auth(authorization)
    try:
        subscription = cancel_subscription(subscription_id, request.at_period_end)
    except BillingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return subscription.to_dict()


@router.post("/subscriptions/{subscription_id}/plan")
def update_plan_endpoint(
    subscription_id: str, request: UpdatePlanRequest, authorization: str | None = Header(None)
) -> dict[str, Any]:
    _require_auth(authorization)
    try:
        subscription = update_subscription_plan(subscription_id, request.new_plan_id)
    except BillingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return subscription.to_dict()


@router.get("/subscriptions/{subscription_id}")
def get_subscription_endpoint(
    subscription_id: str, authorization: str | None = Header(None)
) -> dict[str, Any]:
    _require_auth(authorization)
    subscription = get_subscription(subscription_id)
    if subscription is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="subscription not found")
    return subscription.to_dict()


@router.get("/customers/{customer_id}/subscriptions")
def list_customer_subscriptions_endpoint(
    customer_id: str, authorization: str | None = Header(None)
) -> list[dict[str, Any]]:
    _require_auth(authorization)
    if get_customer(customer_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="customer not found")
    return [s.to_dict() for s in list_customer_subscriptions(customer_id)]


@router.post("/invoices", status_code=status.HTTP_201_CREATED)
def record_invoice_endpoint(
    request: RecordInvoiceRequest, authorization: str | None = Header(None)
) -> dict[str, Any]:
    _require_auth(authorization)
    try:
        invoice = record_invoice(
            request.customer_id,
            request.subscription_id,
            request.amount_cents,
            request.status,
        )
    except BillingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return invoice.to_dict()


@router.post("/invoices/{invoice_id}/pay")
def pay_invoice_endpoint(
    invoice_id: str, authorization: str | None = Header(None)
) -> dict[str, Any]:
    _require_auth(authorization)
    try:
        invoice = pay_invoice(invoice_id)
    except BillingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return invoice.to_dict()


@router.get("/customers/{customer_id}/invoices")
def list_customer_invoices_endpoint(
    customer_id: str, authorization: str | None = Header(None)
) -> list[dict[str, Any]]:
    _require_auth(authorization)
    if get_customer(customer_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="customer not found")
    return [inv.to_dict() for inv in list_customer_invoices(customer_id)]


@router.post("/invoices/{invoice_id}/receipt")
def generate_receipt_endpoint(
    invoice_id: str, authorization: str | None = Header(None)
) -> dict[str, Any]:
    _require_auth(authorization)
    try:
        receipt = generate_receipt(invoice_id)
    except BillingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return receipt


@router.get("/entitlements/{customer_id}/{plugin_name}", response_model=EntitlementResponse)
def entitlement_endpoint(
    customer_id: str, plugin_name: str, authorization: str | None = Header(None)
) -> dict[str, Any]:
    _require_auth(authorization)
    return customer_entitlement(customer_id, plugin_name)


# --------------------------------------------------------------------------- #
# Usage metering API models
# --------------------------------------------------------------------------- #


class RecordUsageRequest(BaseModel):
    customer_id: str
    metric_type: str
    amount: float
    metadata: dict[str, Any] | None = None


class GenerateMeteredInvoiceRequest(BaseModel):
    customer_id: str
    subscription_id: str | None = None
    metric_type: str
    rate_cents_per_unit: float
    start_time: str | None = None
    end_time: str | None = None


# --------------------------------------------------------------------------- #
# Usage metering API endpoints
# --------------------------------------------------------------------------- #


@router.post("/usage", status_code=status.HTTP_201_CREATED)
def record_usage_endpoint(
    request: RecordUsageRequest, authorization: str | None = Header(None)
) -> dict[str, Any]:
    _require_auth(authorization)
    try:
        record = record_usage(
            request.customer_id,
            request.metric_type,
            request.amount,
            request.metadata,
        )
    except BillingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return record.to_dict()


@router.get("/customers/{customer_id}/usage")
def list_usage_endpoint(
    customer_id: str, authorization: str | None = Header(None)
) -> list[dict[str, Any]]:
    _require_auth(authorization)
    if get_customer(customer_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="customer not found")
    return [r.to_dict() for r in list_usage(customer_id)]


@router.get("/customers/{customer_id}/usage/{metric_type}")
def aggregate_usage_endpoint(
    customer_id: str,
    metric_type: str,
    start_time: str | None = None,
    end_time: str | None = None,
    authorization: str | None = Header(None),
) -> dict[str, Any]:
    _require_auth(authorization)
    if get_customer(customer_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="customer not found")
    return aggregate_usage(
        customer_id,
        metric_type,
        start_time=start_time,
        end_time=end_time,
    )


@router.post("/invoices/metered", status_code=status.HTTP_201_CREATED)
def generate_metered_invoice_endpoint(
    request: GenerateMeteredInvoiceRequest, authorization: str | None = Header(None)
) -> dict[str, Any]:
    _require_auth(authorization)
    try:
        invoice = generate_metered_invoice(
            request.customer_id,
            request.subscription_id,
            request.metric_type,
            request.rate_cents_per_unit,
            start_time=request.start_time,
            end_time=request.end_time,
        )
    except BillingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return invoice.to_dict()

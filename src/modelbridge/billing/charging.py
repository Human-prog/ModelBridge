"""Subscription lifecycle and payment processing via Stripe.

ChargingSystem orchestrates:

  - Stripe customer creation (one per organization)
  - Subscription create / cancel for paid plans (Pro, Team, Enterprise)
  - Payment-intent creation for one-time charges
  - Stripe webhook handling (invoice.paid, invoice.payment_failed,
    customer.subscription.deleted)
  - Metering gate: a plan upgrade is only permitted when the org is within
    quota for the target plan

Zero hardcoded secrets: Stripe credentials come from
``MODELBRIDGE_STRIPE_*`` environment variables at runtime.

Multi-tenant: every subscription/customer/payment-intent is scoped to an
``org_id`` so organizations cannot see or mutate each other's billing state.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from modelbridge.core.errors import ModelBridgeError

from .metering import MeteringSystem, get_plan_limits

# --------------------------------------------------------------------------- #
# Environment variable names (zero hardcoded secrets)
# --------------------------------------------------------------------------- #

STRIPE_SECRET_KEY_ENV = "MODELBRIDGE_STRIPE_SECRET_KEY"  # noqa: S105 -- env var name, not a secret
STRIPE_WEBHOOK_SECRET_ENV = "MODELBRIDGE_STRIPE_WEBHOOK_SECRET"  # noqa: S105 -- env var name, not a secret
STRIPE_BASE_URL_ENV = "MODELBRIDGE_STRIPE_BASE_URL"
STRIPE_PRO_PRICE_ID_ENV = "MODELBRIDGE_STRIPE_PRO_PRICE_ID"
STRIPE_TEAM_PRICE_ID_ENV = "MODELBRIDGE_STRIPE_TEAM_PRICE_ID"
STRIPE_ENTERPRISE_PRICE_ID_ENV = "MODELBRIDGE_STRIPE_ENTERPRISE_PRICE_ID"

_DEFAULT_STRIPE_BASE_URL = "https://api.stripe.com/v1"

# Plans that require charging (Free is $0, never charged).
_PAID_PLANS = {"pro", "team", "enterprise"}

# Plan price-id env var mapping.
_PRICE_ID_ENV: dict[str, str] = {
    "pro": STRIPE_PRO_PRICE_ID_ENV,
    "team": STRIPE_TEAM_PRICE_ID_ENV,
    "enterprise": STRIPE_ENTERPRISE_PRICE_ID_ENV,
}


# --------------------------------------------------------------------------- #
# Errors
# --------------------------------------------------------------------------- #


class ChargingError(ModelBridgeError):
    """Base class for charging errors."""


class ChargingConfigurationError(ChargingError):
    """Raised when required Stripe configuration is missing."""


class QuotaExceededError(ChargingError):
    """Raised when a plan upgrade would exceed metering quota for the target
    plan."""


class PaymentError(ChargingError):
    """Raised when a Stripe payment request fails."""


class WebhookError(ChargingError):
    """Raised when a webhook signature is invalid or handling fails."""


class CustomerNotFoundError(ChargingError):
    """Raised when no Stripe customer exists for an org."""


class SubscriptionNotFoundError(ChargingError):
    """Raised when no subscription exists for an org."""


# --------------------------------------------------------------------------- #
# Data types
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Customer:
    """A Stripe customer scoped to an organization."""

    id: str
    org_id: str
    stripe_customer_id: str
    email: str
    name: str | None
    created_at: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_storage_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "org_id": self.org_id,
            "stripe_customer_id": self.stripe_customer_id,
            "email": self.email,
            "name": self.name,
            "created_at": self.created_at,
            "metadata": self.metadata,
        }

    @classmethod
    def model_validate_storage(cls, data: dict[str, Any]) -> Customer:
        return cls(
            id=data["id"],
            org_id=data["org_id"],
            stripe_customer_id=data["stripe_customer_id"],
            email=data["email"],
            name=data.get("name"),
            created_at=data["created_at"],
            metadata=data.get("metadata", {}) or {},
        )


@dataclass(frozen=True)
class Subscription:
    """A subscription scoped to an organization."""

    id: str
    org_id: str
    stripe_customer_id: str
    stripe_subscription_id: str | None
    plan: str
    status: str  # active, past_due, canceled, unpaid, incomplete
    created_at: str
    updated_at: str
    price_id: str | None = None
    current_period_end: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_storage_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "org_id": self.org_id,
            "stripe_customer_id": self.stripe_customer_id,
            "stripe_subscription_id": self.stripe_subscription_id,
            "plan": self.plan,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "price_id": self.price_id,
            "current_period_end": self.current_period_end,
            "metadata": self.metadata,
        }

    @classmethod
    def model_validate_storage(cls, data: dict[str, Any]) -> Subscription:
        return cls(
            id=data["id"],
            org_id=data["org_id"],
            stripe_customer_id=data["stripe_customer_id"],
            stripe_subscription_id=data.get("stripe_subscription_id"),
            plan=data["plan"],
            status=data["status"],
            created_at=data["created_at"],
            updated_at=data["updated_at"],
            price_id=data.get("price_id"),
            current_period_end=data.get("current_period_end"),
            metadata=data.get("metadata", {}) or {},
        )

    @property
    def is_active(self) -> bool:
        return self.status == "active"

    @property
    def is_paid(self) -> bool:
        return self.plan.lower() in _PAID_PLANS and self.is_active


@dataclass(frozen=True)
class PaymentIntent:
    """A one-time payment intent scoped to an organization."""

    id: str
    org_id: str
    stripe_payment_intent_id: str
    amount: int  # cents
    currency: str
    status: str  # requires_payment_method, processing, succeeded, canceled, ...
    client_secret: str | None
    created_at: str

    def to_storage_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "org_id": self.org_id,
            "stripe_payment_intent_id": self.stripe_payment_intent_id,
            "amount": self.amount,
            "currency": self.currency,
            "status": self.status,
            "client_secret": self.client_secret,
            "created_at": self.created_at,
        }

    @classmethod
    def model_validate_storage(cls, data: dict[str, Any]) -> PaymentIntent:
        return cls(
            id=data["id"],
            org_id=data["org_id"],
            stripe_payment_intent_id=data["stripe_payment_intent_id"],
            amount=int(data["amount"]),
            currency=data["currency"],
            status=data["status"],
            client_secret=data.get("client_secret"),
            created_at=data["created_at"],
        )

    @property
    def succeeded(self) -> bool:
        return self.status == "succeeded"


# --------------------------------------------------------------------------- #
# Charging system
# --------------------------------------------------------------------------- #


class ChargingSystem:
    """Orchestrates Stripe-based charging with a metering pre-check.

    Parameters
    ----------
    metering:
        An existing :class:`MeteringSystem` to reuse for quota checks.
        When omitted, a new engine is created under ``state_dir``.
    storage:
        An existing :class:`StorageEngine` to reuse for subscription state.
        When omitted and ``metering`` is not given, a new engine is created
        under ``state_dir``.
    state_dir:
        Directory for durable state when no engine is injected.  Defaults to
        ``$MODELBRIDGE_STATE_DIR`` or ``~/.modelbridge/state``.
    fetch:
        Injectable Stripe API caller
        ``(url, method, headers, body) -> (status, body)``.  Defaults to a
        real ``urllib``-based caller that hits Stripe.
    """

    _SUBSCRIPTIONS_COLLECTION = "subscriptions"
    _CUSTOMERS_COLLECTION = "customers"
    _PAYMENT_INTENTS_COLLECTION = "payment_intents"

    def __init__(
        self,
        metering: MeteringSystem | None = None,
        storage: Any | None = None,
        state_dir: str | os.PathLike[str] | None = None,
        fetch: Callable[[str, str, dict[str, str] | None, bytes | None], tuple[int, str]] | None = None,
    ) -> None:
        from modelbridge.persistence.storage import StorageEngine

        if metering is not None:
            self._metering = metering
            self._storage = metering._storage  # reuse the same engine
        elif storage is not None:
            self._metering = MeteringSystem(storage=storage)
            self._storage = storage
        else:
            if state_dir is None:
                state_dir = os.environ.get(
                    "MODELBRIDGE_STATE_DIR",
                    str(Path.home() / ".modelbridge" / "state"),
                )
            self._storage = StorageEngine(Path(state_dir))
            self._metering = MeteringSystem(storage=self._storage)

        self._fetch = fetch or self._default_fetch

    # ------------------------------------------------------------------ #
    # Configuration (env vars only — zero hardcoded secrets)
    # ------------------------------------------------------------------ #

    @property
    def stripe_secret_key(self) -> str:
        key = os.environ.get(STRIPE_SECRET_KEY_ENV)
        if not key:
            raise ChargingConfigurationError(
                f"{STRIPE_SECRET_KEY_ENV} is required for charging"
            )
        return key

    @property
    def webhook_secret(self) -> str:
        secret = os.environ.get(STRIPE_WEBHOOK_SECRET_ENV)
        if not secret:
            raise ChargingConfigurationError(
                f"{STRIPE_WEBHOOK_SECRET_ENV} is required for webhook verification"
            )
        return secret

    @property
    def base_url(self) -> str:
        return os.environ.get(STRIPE_BASE_URL_ENV, _DEFAULT_STRIPE_BASE_URL)

    def price_id_for_plan(self, plan: str) -> str | None:
        """Return the Stripe price ID for a paid plan, or None if not
        configured via environment variable."""
        env_name = _PRICE_ID_ENV.get(plan.lower())
        if not env_name:
            return None
        return os.environ.get(env_name)

    def is_configured(self) -> bool:
        """Return True when the Stripe secret key is configured."""
        return bool(os.environ.get(STRIPE_SECRET_KEY_ENV))

    # ------------------------------------------------------------------ #
    # Storage helpers
    # ------------------------------------------------------------------ #

    def _read_customer(self, org_id: str) -> Customer | None:
        records = self._storage.list_records(self._CUSTOMERS_COLLECTION)
        for rec in records:
            if rec.get("org_id") == org_id:
                return Customer.model_validate_storage(rec)
        return None

    def _write_customer(self, customer: Customer) -> None:
        self._storage.write_record(
            self._CUSTOMERS_COLLECTION, customer.id, customer.to_storage_dict()
        )

    def _read_subscription(self, org_id: str) -> Subscription | None:
        records = self._storage.list_records(self._SUBSCRIPTIONS_COLLECTION)
        for rec in records:
            if rec.get("org_id") == org_id:
                return Subscription.model_validate_storage(rec)
        return None

    def _write_subscription(self, sub: Subscription) -> None:
        self._storage.write_record(
            self._SUBSCRIPTIONS_COLLECTION, sub.id, sub.to_storage_dict()
        )

    def _read_payment_intent(self, org_id: str, intent_id: str) -> PaymentIntent | None:
        records = self._storage.list_records(self._PAYMENT_INTENTS_COLLECTION)
        for rec in records:
            if rec.get("org_id") == org_id and rec.get("id") == intent_id:
                return PaymentIntent.model_validate_storage(rec)
        return None

    def _write_payment_intent(self, intent: PaymentIntent) -> None:
        self._storage.write_record(
            self._PAYMENT_INTENTS_COLLECTION, intent.id, intent.to_storage_dict()
        )

    # ------------------------------------------------------------------ #
    # Stripe API layer
    # ------------------------------------------------------------------ #

    @staticmethod
    def _default_fetch(
        url: str,
        method: str,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
    ) -> tuple[int, str]:
        """Real Stripe API caller using ``urllib`` (no network in tests)."""
        import base64
        from urllib import error as _urlerror
        from urllib import request as _urlrequest

        secret_key = os.environ.get(STRIPE_SECRET_KEY_ENV, "")
        auth_headers = dict(headers or {})
        if secret_key:
            encoded = base64.b64encode(secret_key.encode("utf-8")).decode("ascii")
            auth_headers["Authorization"] = f"Basic {encoded}"
        if body is not None and "Content-Type" not in {k.lower() for k in auth_headers}:
            auth_headers["Content-Type"] = "application/x-www-form-urlencoded"

        req = _urlrequest.Request(  # noqa: S310
            url, data=body, headers=auth_headers, method=method
        )
        try:
            with _urlrequest.urlopen(req, timeout=30) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except _urlerror.HTTPError as exc:
            body_text = exc.read().decode("utf-8", errors="replace")
            return exc.code, body_text
        except _urlerror.URLError as exc:
            raise PaymentError(f"Stripe API unreachable: {exc}") from exc

    def _stripe_request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Make a Stripe API request and return the parsed JSON body.

        Raises :class:`PaymentError` on non-2xx responses.
        """
        url = f"{self.base_url}{path}"
        headers: dict[str, str] = {}
        body: bytes | None = None

        if params:
            from urllib.parse import urlencode

            body = urlencode(params).encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded"

        status, body_text = self._fetch(url, method, headers, body)

        if not (200 <= status < 300):
            raise PaymentError(
                f"Stripe {method} {path} returned HTTP {status}: {body_text}"
            )

        try:
            return json.loads(body_text) if body_text.strip() else {}
        except json.JSONDecodeError as exc:
            raise PaymentError(
                f"Stripe returned invalid JSON for {method} {path}: {body_text}"
            ) from exc

    # ------------------------------------------------------------------ #
    # Metering gate
    # ------------------------------------------------------------------ #

    def can_upgrade(self, org_id: str, plan: str) -> bool:
        """Return True when the org's current usage fits within the target
        plan's limits, i.e. charging for ``plan`` is permitted.

        Uses the metering system to check every meter against the target
        plan's limits.  Returns False when any meter would be over quota.
        """
        plan = plan or "free"
        if plan not in _PAID_PLANS and plan != "free":
            return True  # Unknown/enterprise: don't block
        usage = self._metering.get_org_usage(org_id)
        limits = get_plan_limits(plan)
        for meter_type, used in usage.items():
            limit = limits.get(meter_type, 0)
            if limit < 0:
                continue  # unlimited
            if used > float(limit):
                return False
        return True

    def require_within_quota(self, org_id: str, plan: str) -> None:
        """Raise :class:`QuotaExceededError` when the org is over quota for
        the target plan."""
        if not self.can_upgrade(org_id, plan):
            usage = self._metering.get_org_usage(org_id)
            limits = get_plan_limits(plan)
            over = [
                m for m, u in usage.items()
                if limits.get(m, 0) >= 0 and u > float(limits.get(m, 0))
            ]
            raise QuotaExceededError(
                f"org {org_id} is over quota for plan {plan!r}; over meters: {over}"
            )

    # ------------------------------------------------------------------ #
    # Customers
    # ------------------------------------------------------------------ #

    def create_customer(
        self,
        org_id: str,
        email: str,
        name: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Customer:
        """Create a Stripe customer for an org and persist the mapping.

        Idempotent: if a customer already exists for the org, returns it.
        """
        existing = self._read_customer(org_id)
        if existing is not None:
            return existing

        params: dict[str, Any] = {"email": email}
        if name:
            params["name"] = name
        params["metadata"] = {"org_id": org_id}
        if metadata:
            params["metadata"].update(metadata)

        # Stripe nests metadata as metadata[org_id]; flatten for form encoding.
        flat: dict[str, Any] = {}
        for k, v in params.items():
            if k == "metadata" and isinstance(v, dict):
                for mk, mv in v.items():
                    flat[f"metadata[{mk}]"] = mv
            else:
                flat[k] = v

        data = self._stripe_request("POST", "/customers", flat)
        customer = Customer(
            id=f"cust-{uuid4_hex()}",
            org_id=org_id,
            stripe_customer_id=data.get("id", ""),
            email=data.get("email", email),
            name=data.get("name"),
            created_at=data.get(
                "created", datetime.now(UTC).isoformat()
            ) if isinstance(data.get("created"), str | int) else datetime.now(UTC).isoformat(),
            metadata=metadata or {},
        )
        # Normalize created_at to an ISO string.
        if not isinstance(customer.created_at, str):
            customer_created = datetime.now(UTC).isoformat()
        else:
            customer_created = customer.created_at
        customer = Customer(
            id=customer.id,
            org_id=customer.org_id,
            stripe_customer_id=customer.stripe_customer_id,
            email=customer.email,
            name=customer.name,
            created_at=customer_created,
            metadata=customer.metadata,
        )
        self._write_customer(customer)
        return customer

    def get_customer(self, org_id: str) -> Customer:
        """Return the persisted Stripe customer for an org, or raise."""
        customer = self._read_customer(org_id)
        if customer is None:
            raise CustomerNotFoundError(f"no Stripe customer for org {org_id}")
        return customer

    # ------------------------------------------------------------------ #
    # Subscriptions
    # ------------------------------------------------------------------ #

    def create_subscription(
        self,
        org_id: str,
        plan: str,
        price_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Subscription:
        """Create a paid subscription for an org.

        Metering gate: the org must be within quota for ``plan`` before
        charging is permitted.  Raises :class:`QuotaExceededError` otherwise.

        Raises :class:`ChargingConfigurationError` when no Stripe price ID is
        configured for the plan.
        """
        if plan.lower() not in _PAID_PLANS:
            raise PaymentError(f"plan {plan!r} is not a paid plan")

        self.require_within_quota(org_id, plan)

        price_id = price_id or self.price_id_for_plan(plan)
        if not price_id:
            raise ChargingConfigurationError(
                f"no Stripe price ID configured for plan {plan!r}; "
                f"set {_PRICE_ID_ENV.get(plan.lower(), '')}"
            )

        customer = self.get_customer(org_id)

        # Cancel any existing subscription first.
        existing = self._read_subscription(org_id)
        if existing is not None and existing.stripe_subscription_id:
            with contextlib.suppress(PaymentError):
                # Stripe may already have canceled it; continue.
                self._stripe_request(
                    "DELETE",
                    f"/subscriptions/{existing.stripe_subscription_id}",
                )

        params: dict[str, Any] = {
            "customer": customer.stripe_customer_id,
            "items[0][price]": price_id,
            "metadata[org_id]": org_id,
            "metadata[plan]": plan,
        }
        if metadata:
            for k, v in metadata.items():
                params[f"metadata[{k}]"] = v

        data = self._stripe_request("POST", "/subscriptions", params)

        sub = Subscription(
            id=f"sub-{uuid4_hex()}",
            org_id=org_id,
            stripe_customer_id=customer.stripe_customer_id,
            stripe_subscription_id=data.get("id", ""),
            plan=plan,
            status=data.get("status", "incomplete"),
            created_at=datetime.now(UTC).isoformat(),
            updated_at=datetime.now(UTC).isoformat(),
            price_id=price_id,
            current_period_end=_iso_from_stripe(data.get("current_period_end")),
            metadata=metadata or {},
        )
        self._write_subscription(sub)
        return sub

    def get_subscription(self, org_id: str) -> Subscription:
        """Return the persisted subscription for an org, or raise."""
        sub = self._read_subscription(org_id)
        if sub is None:
            raise SubscriptionNotFoundError(f"no subscription for org {org_id}")
        return sub

    def cancel_subscription(self, org_id: str) -> Subscription:
        """Cancel an org's subscription at Stripe and persist the change."""
        sub = self.get_subscription(org_id)
        if sub.stripe_subscription_id:
            with contextlib.suppress(PaymentError):
                # Stripe may already have canceled it; persist local state.
                self._stripe_request(
                    "DELETE", f"/subscriptions/{sub.stripe_subscription_id}"
                )
        canceled = Subscription(
            id=sub.id,
            org_id=sub.org_id,
            stripe_customer_id=sub.stripe_customer_id,
            stripe_subscription_id=sub.stripe_subscription_id,
            plan=sub.plan,
            status="canceled",
            created_at=sub.created_at,
            updated_at=datetime.now(UTC).isoformat(),
            price_id=sub.price_id,
            current_period_end=sub.current_period_end,
            metadata=sub.metadata,
        )
        self._write_subscription(canceled)
        return canceled

    def list_subscriptions(self) -> list[Subscription]:
        """Return all persisted subscriptions (admin/audit use)."""
        records = self._storage.list_records(self._SUBSCRIPTIONS_COLLECTION)
        return [Subscription.model_validate_storage(r) for r in records]

    # ------------------------------------------------------------------ #
    # Payment intents (one-time charges)
    # ------------------------------------------------------------------ #

    def create_payment_intent(
        self,
        org_id: str,
        amount: int,
        currency: str = "usd",
        customer_email: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> PaymentIntent:
        """Create a Stripe payment intent for a one-time charge.

        ``amount`` is in the smallest currency unit (cents for USD).
        """
        customer = None
        if customer_email:
            try:
                customer = self.get_customer(org_id)
            except CustomerNotFoundError:
                customer = self.create_customer(org_id, customer_email)

        params: dict[str, Any] = {
            "amount": str(amount),
            "currency": currency,
            "metadata[org_id]": org_id,
        }
        if customer is not None:
            params["customer"] = customer.stripe_customer_id
        if metadata:
            for k, v in metadata.items():
                params[f"metadata[{k}]"] = v

        data = self._stripe_request("POST", "/payment_intents", params)

        intent = PaymentIntent(
            id=f"pi-{uuid4_hex()}",
            org_id=org_id,
            stripe_payment_intent_id=data.get("id", ""),
            amount=amount,
            currency=currency,
            status=data.get("status", "requires_payment_method"),
            client_secret=data.get("client_secret"),
            created_at=data.get("created", datetime.now(UTC).isoformat())
            if isinstance(data.get("created"), str | int)
            else datetime.now(UTC).isoformat(),
        )
        self._write_payment_intent(intent)
        return intent

    def get_payment_intent(self, org_id: str, intent_id: str) -> PaymentIntent:
        """Return a persisted payment intent, or raise."""
        intent = self._read_payment_intent(org_id, intent_id)
        if intent is None:
            raise PaymentError(f"no payment intent {intent_id} for org {org_id}")
        return intent

    # ------------------------------------------------------------------ #
    # Webhooks
    # ------------------------------------------------------------------ #

    def verify_webhook_signature(
        self,
        payload_body: bytes | str,
        signature_header: str | None,
        tolerance_seconds: int = 300,
    ) -> None:
        """Verify a Stripe webhook signature.

        Raises :class:`WebhookError` when the signature is invalid or missing.
        Stripe signs ``timestamp + "." + payload`` with HMAC-SHA256 using the
        webhook secret and sends it as ``v1=...`` in the
        ``Stripe-Signature`` header.
        """
        if not signature_header:
            raise WebhookError("missing Stripe-Signature header")

        if isinstance(payload_body, str):
            payload_body = payload_body.encode("utf-8")

        # Parse the header: t=timestamp,v1=signature[,v0=...]
        parts: dict[str, str] = {}
        for item in signature_header.split(","):
            if "=" in item:
                k, v = item.split("=", 1)
                parts[k.strip()] = v.strip()

        timestamp = parts.get("t")
        signatures = [parts.get(k, "") for k in parts if k.startswith("v")]
        if not timestamp or not any(signatures):
            raise WebhookError("malformed Stripe-Signature header")

        # Tolerance check.
        try:
            ts = int(timestamp)
        except ValueError:
            raise WebhookError("invalid timestamp in Stripe-Signature header") from None
        now = int(datetime.now(UTC).timestamp())
        if abs(now - ts) > tolerance_seconds:
            raise WebhookError("timestamp outside tolerance window")

        signed_payload = f"{ts}.".encode("ascii") + payload_body
        expected = hmac.new(
            self.webhook_secret.encode("utf-8"), signed_payload, hashlib.sha256
        ).hexdigest()

        if not any(
            hmac.compare_digest(expected, sig) for sig in signatures if sig
        ):
            raise WebhookError("no matching signature in Stripe-Signature header")

    def handle_webhook(
        self,
        payload_body: bytes | str,
        signature_header: str | None,
    ) -> dict[str, Any]:
        """Verify and dispatch a Stripe webhook event.

        Returns a dict describing the handled event.  Raises
        :class:`WebhookError` on signature failure or unknown event type.
        """
        self.verify_webhook_signature(payload_body, signature_header)

        if isinstance(payload_body, str):
            payload_body = payload_body.encode("utf-8")

        try:
            event = json.loads(payload_body)
        except json.JSONDecodeError as exc:
            raise WebhookError("invalid JSON payload") from exc

        event_type = event.get("type", "")
        data = event.get("data", {}).get("object", {})

        if event_type == "invoice.paid":
            return self._handle_invoice_paid(event, data)
        if event_type == "invoice.payment_failed":
            return self._handle_payment_failed(event, data)
        if event_type == "customer.subscription.deleted":
            return self._handle_subscription_deleted(event, data)
        if event_type == "customer.subscription.updated":
            return self._handle_subscription_updated(event, data)

        return {
            "event_id": event.get("id"),
            "type": event_type,
            "handled": False,
            "reason": "unhandled event type",
        }

    # -- internal webhook handlers --------------------------------------- #

    def _find_subscription_by_stripe_id(
        self, stripe_subscription_id: str | None
    ) -> Subscription | None:
        if not stripe_subscription_id:
            return None
        records = self._storage.list_records(self._SUBSCRIPTIONS_COLLECTION)
        for rec in records:
            if rec.get("stripe_subscription_id") == stripe_subscription_id:
                return Subscription.model_validate_storage(rec)
        return None

    def _handle_invoice_paid(
        self, event: dict[str, Any], data: dict[str, Any]
    ) -> dict[str, Any]:
        subscription_id = data.get("subscription")
        customer_id = data.get("customer")
        org_id = self._org_id_from_customer(customer_id) if customer_id else None  # noqa: F841

        if subscription_id:
            sub = self._find_subscription_by_stripe_id(subscription_id)
            if sub is not None:
                updated = Subscription(
                    id=sub.id,
                    org_id=sub.org_id,
                    stripe_customer_id=sub.stripe_customer_id,
                    stripe_subscription_id=sub.stripe_subscription_id,
                    plan=sub.plan,
                    status="active",
                    created_at=sub.created_at,
                    updated_at=datetime.now(UTC).isoformat(),
                    price_id=sub.price_id,
                    current_period_end=_iso_from_stripe(
                        data.get("lines", {}).get("data", [{}])[0]
                        .get("period", {})
                        .get("end")
                        if isinstance(data.get("lines"), dict)
                        else None
                    )
                    or sub.current_period_end,
                    metadata=sub.metadata,
                )
                self._write_subscription(updated)
                return {
                    "event_id": event.get("id"),
                    "type": "invoice.paid",
                    "handled": True,
                    "org_id": sub.org_id,
                    "subscription_id": sub.id,
                    "status": "active",
                }

        return {
            "event_id": event.get("id"),
            "type": "invoice.paid",
            "handled": False,
            "reason": "no matching subscription",
        }

    def _handle_payment_failed(
        self, event: dict[str, Any], data: dict[str, Any]
    ) -> dict[str, Any]:
        subscription_id = data.get("subscription")
        customer_id = data.get("customer")
        org_id = self._org_id_from_customer(customer_id) if customer_id else None  # noqa: F841

        if subscription_id:
            sub = self._find_subscription_by_stripe_id(subscription_id)
            if sub is not None:
                updated = Subscription(
                    id=sub.id,
                    org_id=sub.org_id,
                    stripe_customer_id=sub.stripe_customer_id,
                    stripe_subscription_id=sub.stripe_subscription_id,
                    plan=sub.plan,
                    status="past_due",
                    created_at=sub.created_at,
                    updated_at=datetime.now(UTC).isoformat(),
                    price_id=sub.price_id,
                    current_period_end=sub.current_period_end,
                    metadata=sub.metadata,
                )
                self._write_subscription(updated)
                return {
                    "event_id": event.get("id"),
                    "type": "invoice.payment_failed",
                    "handled": True,
                    "org_id": sub.org_id,
                    "subscription_id": sub.id,
                    "status": "past_due",
                }

        return {
            "event_id": event.get("id"),
            "type": "invoice.payment_failed",
            "handled": False,
            "reason": "no matching subscription",
        }

    def _handle_subscription_deleted(
        self, event: dict[str, Any], data: dict[str, Any]
    ) -> dict[str, Any]:
        subscription_id = data.get("id")
        sub = self._find_subscription_by_stripe_id(subscription_id)
        if sub is not None:
            canceled = Subscription(
                id=sub.id,
                org_id=sub.org_id,
                stripe_customer_id=sub.stripe_customer_id,
                stripe_subscription_id=sub.stripe_subscription_id,
                plan=sub.plan,
                status="canceled",
                created_at=sub.created_at,
                updated_at=datetime.now(UTC).isoformat(),
                price_id=sub.price_id,
                current_period_end=sub.current_period_end,
                metadata=sub.metadata,
            )
            self._write_subscription(canceled)
            return {
                "event_id": event.get("id"),
                "type": "customer.subscription.deleted",
                "handled": True,
                "org_id": sub.org_id,
                "subscription_id": sub.id,
                "status": "canceled",
            }
        return {
            "event_id": event.get("id"),
            "type": "customer.subscription.deleted",
            "handled": False,
            "reason": "no matching subscription",
        }

    def _handle_subscription_updated(
        self, event: dict[str, Any], data: dict[str, Any]
    ) -> dict[str, Any]:
        subscription_id = data.get("id")
        sub = self._find_subscription_by_stripe_id(subscription_id)
        if sub is not None:
            updated = Subscription(
                id=sub.id,
                org_id=sub.org_id,
                stripe_customer_id=sub.stripe_customer_id,
                stripe_subscription_id=sub.stripe_subscription_id,
                plan=sub.plan,
                status=data.get("status", sub.status),
                created_at=sub.created_at,
                updated_at=datetime.now(UTC).isoformat(),
                price_id=sub.price_id,
                current_period_end=_iso_from_stripe(data.get("current_period_end"))
                or sub.current_period_end,
                metadata=sub.metadata,
            )
            self._write_subscription(updated)
            return {
                "event_id": event.get("id"),
                "type": "customer.subscription.updated",
                "handled": True,
                "org_id": sub.org_id,
                "subscription_id": sub.id,
                "status": updated.status,
            }
        return {
            "event_id": event.get("id"),
            "type": "customer.subscription.updated",
            "handled": False,
            "reason": "no matching subscription",
        }

    def _org_id_from_customer(self, stripe_customer_id: str) -> str | None:
        records = self._storage.list_records(self._CUSTOMERS_COLLECTION)
        for rec in records:
            if rec.get("stripe_customer_id") == stripe_customer_id:
                return rec.get("org_id")
        return None

    # ------------------------------------------------------------------ #
    # Summary / audit
    # ------------------------------------------------------------------ #

    def billing_summary(self, org_id: str) -> dict[str, Any]:
        """Return a billing summary for an org: customer, subscription,
        usage, and whether the org is within quota for its current plan."""
        customer = self._read_customer(org_id)
        subscription = self._read_subscription(org_id)
        usage = self._metering.get_org_usage(org_id)
        plan = subscription.plan if subscription else "free"
        limits = get_plan_limits(plan)
        within_quota = all(
            u <= float(limit_val) if limit_val >= 0 else True
            for m, u in usage.items()
            for limit_val in [limits.get(m, 0)]
        )
        return {
            "org_id": org_id,
            "plan": plan,
            "customer_id": customer.stripe_customer_id if customer else None,
            "subscription_status": subscription.status if subscription else None,
            "subscription_active": subscription.is_active if subscription else False,
            "usage": usage,
            "limits": limits,
            "within_quota": within_quota,
        }


def uuid4_hex() -> str:
    """Return a short UUID4 hex string."""
    from uuid import uuid4

    return uuid4().hex[:12]


def _iso_from_stripe(value: Any) -> str | None:
    """Best-effort conversion of a Stripe timestamp to an ISO string."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=UTC).isoformat()
        except (ValueError, OSError):
            return None
    return None


__all__ = [
    "STRIPE_BASE_URL_ENV",
    "STRIPE_ENTERPRISE_PRICE_ID_ENV",
    "STRIPE_PRO_PRICE_ID_ENV",
    "STRIPE_SECRET_KEY_ENV",
    "STRIPE_TEAM_PRICE_ID_ENV",
    "STRIPE_WEBHOOK_SECRET_ENV",
    "ChargingConfigurationError",
    "ChargingError",
    "ChargingSystem",
    "Customer",
    "CustomerNotFoundError",
    "PaymentError",
    "PaymentIntent",
    "QuotaExceededError",
    "Subscription",
    "SubscriptionNotFoundError",
    "WebhookError",
    "uuid4_hex",
]

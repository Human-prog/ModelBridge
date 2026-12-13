"""Billing and metering package for ModelBridge.

Submodules:
  metering -- Usage metering and plan-quota enforcement.
  charging -- Stripe-based subscription lifecycle and payment processing.

Charging is gated behind the auth/orgs/roles/metering precondition; this
package provides the metering and charging layers.  No payment provider
secrets are hardcoded -- any provider credentials come from environment
variables at runtime.
"""

from __future__ import annotations

from modelbridge.billing.charging import (
    STRIPE_BASE_URL_ENV,
    STRIPE_ENTERPRISE_PRICE_ID_ENV,
    STRIPE_PRO_PRICE_ID_ENV,
    STRIPE_SECRET_KEY_ENV,
    STRIPE_TEAM_PRICE_ID_ENV,
    STRIPE_WEBHOOK_SECRET_ENV,
    ChargingConfigurationError,
    ChargingError,
    ChargingSystem,
    Customer,
    CustomerNotFoundError,
    PaymentError,
    PaymentIntent,
    QuotaExceededError,
    Subscription,
    SubscriptionNotFoundError,
    WebhookError,
    uuid4_hex,
)
from modelbridge.billing.metering import (
    METER_API_REQUESTS,
    METER_COMPUTE_MINUTES,
    METER_INTEGRATIONS,
    METER_STORAGE_GB,
    METER_WORKSPACE_MEMBERS,
    MeteringError,
    MeteringLimitExceeded,
    MeteringSystem,
    QuotaCheck,
    UnknownMeterError,
    UsageRecord,
    get_plan_limits,
)

__all__ = [
    "METER_API_REQUESTS",
    "METER_COMPUTE_MINUTES",
    "METER_INTEGRATIONS",
    "METER_STORAGE_GB",
    "METER_WORKSPACE_MEMBERS",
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
    "MeteringError",
    "MeteringLimitExceeded",
    "MeteringSystem",
    "PaymentError",
    "PaymentIntent",
    "QuotaCheck",
    "QuotaExceededError",
    "Subscription",
    "SubscriptionNotFoundError",
    "UnknownMeterError",
    "UsageRecord",
    "WebhookError",
    "get_plan_limits",
    "uuid4_hex",
]

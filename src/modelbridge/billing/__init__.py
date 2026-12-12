"""Billing and metering package for ModelBridge.

Submodules:
  metering -- Usage metering and plan-quota enforcement.

Charging is gated behind the auth/orgs/roles/metering precondition; this
package provides the metering layer only.  No payment provider secrets are
hardcoded -- any provider credentials come from environment variables at
runtime.
"""

from __future__ import annotations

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
    "MeteringError",
    "MeteringLimitExceeded",
    "MeteringSystem",
    "QuotaCheck",
    "UnknownMeterError",
    "UsageRecord",
    "get_plan_limits",
]

"""Usage metering and plan-quota enforcement for billing.

Tracks per-organization usage across meter types (API requests, integrations,
workspace members, storage GB, compute minutes) and enforces plan-based
quotas before charging is permitted.

Usage records are stored durably in the JSON-backed persistence layer under
the ``usage`` collection.  All timestamps are UTC ISO-8601 strings.  Billing
periods are calendar months (reset on the 1st).

Zero hardcoded secrets -- any provider credentials come from environment
variables at runtime.
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from modelbridge.auth.account import can_use_feature
from modelbridge.core.errors import ModelBridgeError
from modelbridge.persistence.storage import StorageEngine

# --------------------------------------------------------------------------- #
# Errors
# --------------------------------------------------------------------------- #


class MeteringError(ModelBridgeError):
    """Base class for metering failures."""


class MeteringLimitExceeded(MeteringError):
    """Raised when an operation would push usage past its plan quota."""


class UnknownMeterError(MeteringError):
    """Raised for an unrecognized meter type."""


# --------------------------------------------------------------------------- #
# Meter types
# --------------------------------------------------------------------------- #

METER_API_REQUESTS = "api_requests"
METER_INTEGRATIONS = "integrations"
METER_WORKSPACE_MEMBERS = "workspace_members"
METER_STORAGE_GB = "storage_gb"
METER_COMPUTE_MINUTES = "compute_minutes"

_ALL_METERS: frozenset[str] = frozenset(
    {
        METER_API_REQUESTS,
        METER_INTEGRATIONS,
        METER_WORKSPACE_MEMBERS,
        METER_STORAGE_GB,
        METER_COMPUTE_MINUTES,
    }
)

# --------------------------------------------------------------------------- #
# Plan limits (monthly).  -1 means unlimited.
# --------------------------------------------------------------------------- #

_PLAN_LIMITS: dict[str, dict[str, int]] = {
    "free": {
        METER_API_REQUESTS: 10_000,
        METER_INTEGRATIONS: 3,
        METER_WORKSPACE_MEMBERS: 5,
        METER_STORAGE_GB: 5,
        METER_COMPUTE_MINUTES: 600,
    },
    "pro": {
        METER_API_REQUESTS: 100_000,
        METER_INTEGRATIONS: 25,
        METER_WORKSPACE_MEMBERS: 20,
        METER_STORAGE_GB: 50,
        METER_COMPUTE_MINUTES: 6_000,
    },
    "team": {
        METER_API_REQUESTS: 1_000_000,
        METER_INTEGRATIONS: 100,
        METER_WORKSPACE_MEMBERS: 100,
        METER_STORAGE_GB: 500,
        METER_COMPUTE_MINUTES: 60_000,
    },
    "enterprise": {
        METER_API_REQUESTS: -1,
        METER_INTEGRATIONS: -1,
        METER_WORKSPACE_MEMBERS: -1,
        METER_STORAGE_GB: -1,
        METER_COMPUTE_MINUTES: -1,
    },
}


def get_plan_limits(plan: str) -> dict[str, int]:
    """Return the monthly meter limits for a plan.

    Unknown plans fall back to the free tier.  A limit of ``-1`` means
    unlimited.
    """
    return dict(_PLAN_LIMITS.get(plan.lower().strip(), _PLAN_LIMITS["free"]))


# --------------------------------------------------------------------------- #
# Period helpers
# --------------------------------------------------------------------------- #


def current_billing_period() -> tuple[str, str]:
    """Return ``(period_start, period_end)`` ISO strings for the current
    calendar-month billing period.

    ``period_start`` is the 1st of the current month at 00:00 UTC;
    ``period_end`` is the 1st of the next month at 00:00 UTC (exclusive).
    """
    now = datetime.now(UTC)
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if start.month == 12:
        end = start.replace(year=start.year + 1, month=1)
    else:
        end = start.replace(month=start.month + 1)
    return start.isoformat(), end.isoformat()


def _in_period(recorded_at: str, period_start: str, period_end: str) -> bool:
    try:
        ts = datetime.fromisoformat(recorded_at)
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        start = datetime.fromisoformat(period_start)
        end = datetime.fromisoformat(period_end)
        if start.tzinfo is None:
            start = start.replace(tzinfo=UTC)
        if end.tzinfo is None:
            end = end.replace(tzinfo=UTC)
        return start <= ts < end
    except (ValueError, TypeError):
        return False


# --------------------------------------------------------------------------- #
# Data types
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class UsageRecord:
    """A single usage event.

    ``id`` is a stable UUID.  ``amount`` is the quantity consumed (e.g.
    number of API requests, GB of storage).  ``feature`` is an optional
    namespaced feature tag the usage is attributed to.
    """

    id: str
    org_id: str
    meter_type: str
    amount: float
    feature: str | None = None
    recorded_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_storage_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "org_id": self.org_id,
            "meter_type": self.meter_type,
            "amount": self.amount,
            "feature": self.feature,
            "recorded_at": self.recorded_at,
            "metadata": self.metadata,
        }

    @classmethod
    def model_validate_storage(cls, data: dict[str, Any]) -> UsageRecord:
        return cls(
            id=data["id"],
            org_id=data["org_id"],
            meter_type=data["meter_type"],
            amount=float(data.get("amount", 0)),
            feature=data.get("feature"),
            recorded_at=data.get("recorded_at", datetime.now(UTC).isoformat()),
            metadata=data.get("metadata", {}) or {},
        )


@dataclass(frozen=True)
class QuotaCheck:
    """Result of a quota check.

    ``allowed`` is ``True`` when the requested amount fits within the plan
    limit.  ``limit`` is ``None`` for unlimited plans.  ``remaining`` is
    ``None`` when unlimited.
    """

    allowed: bool
    meter_type: str
    limit: int | None
    used: float
    remaining: float | None
    requested: float


# --------------------------------------------------------------------------- #
# Metering system
# --------------------------------------------------------------------------- #


class MeteringSystem:
    """Tracks usage and enforces plan quotas per organization.

    Parameters
    ----------
    storage:
        An existing :class:`StorageEngine` to reuse.  When omitted, a new
        engine is created under ``state_dir`` (or ``$MODELBRIDGE_STATE_DIR``
        or ``~/.modelbridge/state``).
    """

    _USAGE_COLLECTION = "usage"

    def __init__(
        self,
        storage: StorageEngine | None = None,
        state_dir: str | Path | None = None,
    ) -> None:
        if storage is not None:
            self._storage = storage
        else:
            if state_dir is None:
                state_dir = os.environ.get(
                    "MODELBRIDGE_STATE_DIR",
                    str(Path.home() / ".modelbridge" / "state"),
                )
            self._storage = StorageEngine(Path(state_dir))

    # ------------------------------------------------------------------ #
    # Recording
    # ------------------------------------------------------------------ #
    def record_usage(
        self,
        org_id: str,
        meter_type: str,
        amount: float,
        feature: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> UsageRecord:
        """Record a usage event and return the persisted :class:`UsageRecord`.

        Raises
        ------
        UnknownMeterError
            If ``meter_type`` is not a known meter.
        MeteringError
            If ``amount`` is negative.
        """
        if meter_type not in _ALL_METERS:
            raise UnknownMeterError(
                f"unknown meter type {meter_type!r}; known meters: {sorted(_ALL_METERS)}"
            )
        if amount < 0:
            raise MeteringError(f"usage amount must be non-negative, got {amount!r}")

        record = UsageRecord(
            id=uuid.uuid4().hex,
            org_id=org_id,
            meter_type=meter_type,
            amount=float(amount),
            feature=feature,
            metadata=metadata or {},
        )
        self._storage.write_record(self._USAGE_COLLECTION, record.id, record.to_storage_dict())
        return record

    def record_api_request(
        self,
        org_id: str,
        count: int = 1,
        feature: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> UsageRecord:
        """Convenience wrapper recording API-request usage."""
        return self.record_usage(
            org_id,
            METER_API_REQUESTS,
            float(count),
            feature=feature,
            metadata=metadata,
        )

    # ------------------------------------------------------------------ #
    # Querying
    # ------------------------------------------------------------------ #
    def get_usage(
        self,
        org_id: str,
        meter_type: str,
        period_start: str | None = None,
        period_end: str | None = None,
    ) -> float:
        """Return total consumed usage for an org/meter within a period.

        Defaults to the current billing period.
        """
        if meter_type not in _ALL_METERS:
            raise UnknownMeterError(meter_type)
        if period_start is None or period_end is None:
            period_start, period_end = current_billing_period()

        records = self._storage.filter_records(
            self._USAGE_COLLECTION,
            lambda rid, rec: rec.get("org_id") == org_id and rec.get("meter_type") == meter_type,
        )
        return sum(
            float(rec.get("amount", 0))
            for rec in records
            if _in_period(rec.get("recorded_at", ""), period_start, period_end)
        )

    def get_org_usage(
        self,
        org_id: str,
        period_start: str | None = None,
        period_end: str | None = None,
    ) -> dict[str, float]:
        """Return total usage for every meter for an org within a period."""
        if period_start is None or period_end is None:
            period_start, period_end = current_billing_period()
        return {
            meter: self.get_usage(org_id, meter, period_start, period_end)
            for meter in sorted(_ALL_METERS)
        }

    # ------------------------------------------------------------------ #
    # Quota enforcement
    # ------------------------------------------------------------------ #
    def check_quota(
        self,
        org_id: str,
        meter_type: str,
        requested_amount: float,
        plan: str | None = None,
        period_start: str | None = None,
        period_end: str | None = None,
    ) -> QuotaCheck:
        """Check whether ``requested_amount`` fits within the plan quota.

        Returns a :class:`QuotaCheck` without mutating state.  Does not
        raise when over quota -- call :meth:`enforce` for that.
        """
        if meter_type not in _ALL_METERS:
            raise UnknownMeterError(meter_type)
        if requested_amount < 0:
            raise MeteringError(f"requested amount must be non-negative, got {requested_amount!r}")

        plan = plan or "free"
        used = self.get_usage(org_id, meter_type, period_start, period_end)
        limits = get_plan_limits(plan)
        limit = limits.get(meter_type, 0)

        if limit < 0:
            remaining = None
            allowed = True
        else:
            remaining = max(0.0, float(limit) - used)
            allowed = (used + requested_amount) <= float(limit)

        return QuotaCheck(
            allowed=allowed,
            meter_type=meter_type,
            limit=None if limit < 0 else limit,
            used=used,
            remaining=remaining,
            requested=float(requested_amount),
        )

    def enforce(
        self,
        org_id: str,
        meter_type: str,
        requested_amount: float,
        plan: str | None = None,
        period_start: str | None = None,
        period_end: str | None = None,
    ) -> QuotaCheck:
        """Check quota and raise :class:`MeteringLimitExceeded` if over.

        Returns the :class:`QuotaCheck` when allowed.
        """
        check = self.check_quota(
            org_id, meter_type, requested_amount, plan, period_start, period_end
        )
        if not check.allowed:
            raise MeteringLimitExceeded(
                f"org {org_id!r} would exceed {meter_type} quota: "
                f"used {check.used} + requested {check.requested} > limit {check.limit}"
            )
        return check

    def can_use_feature(self, org_id: str, feature: str, plan: str | None = None) -> bool:
        """Delegate to the auth entitlement engine for feature gating."""
        return bool(can_use_feature(plan or "free", feature))

    # ------------------------------------------------------------------ #
    # Plan integration
    # ------------------------------------------------------------------ #
    def plan_allows_meter(self, plan: str, meter_type: str) -> bool:
        """Return True when the plan has a defined (non-zero) limit for a meter."""
        if meter_type not in _ALL_METERS:
            raise UnknownMeterError(meter_type)
        return get_plan_limits(plan).get(meter_type, 0) != 0

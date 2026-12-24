"""Provider cost tracking, measured-vs-estimated, and quota alerts (M4.9).

Extends the metering system with provider-specific cost metadata,
measured vs estimated cost tracking, and configurable quota alerts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum
from pathlib import Path
from typing import Any

from modelbridge.billing.metering import MeteringSystem
from modelbridge.contracts.provider_v1 import ProviderType


class CostUnit(Enum):
    """Unit for cost calculations."""

    PER_TOKEN = "per_token"  # noqa: S105 - cost meter id, not a secret  # nosec: B105
    PER_REQUEST = "per_request"
    PER_SECOND = "per_second"
    PER_MINUTE = "per_minute"
    PER_HOUR = "per_hour"
    PER_DAY = "per_day"
    PER_MONTH = "per_month"
    FLAT = "flat"


class CostType(Enum):
    """Type of cost entry."""

    ESTIMATED = "estimated"
    MEASURED = "measured"
    BILLED = "billed"


@dataclass(frozen=True, slots=True)
class ProviderCostMetadata:
    """Cost metadata for a provider and model combination."""

    provider_type: ProviderType
    provider_name: str
    model_id: str
    input_token_cost: Decimal | None = None  # Cost per 1M input tokens
    output_token_cost: Decimal | None = None  # Cost per 1M output tokens
    request_cost: Decimal | None = None  # Cost per request
    compute_cost_per_second: Decimal | None = None  # Cost per second of compute
    minimum_charge: Decimal | None = None
    currency: str = "USD"
    cost_unit: CostUnit = CostUnit.PER_TOKEN
    effective_from: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    effective_to: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider_type": self.provider_type.value,
            "provider_name": self.provider_name,
            "model_id": self.model_id,
            "input_token_cost": str(self.input_token_cost) if self.input_token_cost else None,
            "output_token_cost": str(self.output_token_cost) if self.output_token_cost else None,
            "request_cost": str(self.request_cost) if self.request_cost else None,
            "compute_cost_per_second": str(self.compute_cost_per_second)
            if self.compute_cost_per_second
            else None,
            "minimum_charge": str(self.minimum_charge) if self.minimum_charge else None,
            "currency": self.currency,
            "cost_unit": self.cost_unit.value,
            "effective_from": self.effective_from,
            "effective_to": self.effective_to,
            "metadata": self.metadata,
        }


@dataclass(frozen=True, slots=True)
class CostEstimate:
    """Cost estimate for a model invocation."""

    provider_type: ProviderType
    model_id: str
    estimated_input_tokens: int
    estimated_output_tokens: int
    estimated_requests: int = 1
    estimated_compute_seconds: float = 0.0
    estimated_cost: Decimal = Decimal("0")
    currency: str = "USD"
    breakdown: dict[str, Decimal] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    estimated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider_type": self.provider_type.value,
            "model_id": self.model_id,
            "estimated_input_tokens": self.estimated_input_tokens,
            "estimated_output_tokens": self.estimated_output_tokens,
            "estimated_requests": self.estimated_requests,
            "estimated_compute_seconds": self.estimated_compute_seconds,
            "estimated_cost": str(self.estimated_cost),
            "currency": self.currency,
            "breakdown": {k: str(v) for k, v in self.breakdown.items()},
            "metadata": self.metadata,
            "estimated_at": self.estimated_at,
        }


@dataclass(frozen=True, slots=True)
class MeasuredCost:
    """Measured (actual) cost from provider billing data."""

    provider_type: ProviderType
    model_id: str
    actual_input_tokens: int
    actual_output_tokens: int
    actual_requests: int
    actual_compute_seconds: float
    measured_cost: Decimal
    currency: str = "USD"
    billing_period_start: str = field(
        default_factory=lambda: datetime.now(UTC).replace(day=1).isoformat()
    )
    billing_period_end: str | None = None
    provider_billing_id: str | None = None
    measured_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider_type": self.provider_type.value,
            "model_id": self.model_id,
            "actual_input_tokens": self.actual_input_tokens,
            "actual_output_tokens": self.actual_output_tokens,
            "actual_requests": self.actual_requests,
            "actual_compute_seconds": self.actual_compute_seconds,
            "measured_cost": str(self.measured_cost),
            "currency": self.currency,
            "billing_period_start": self.billing_period_start,
            "billing_period_end": self.billing_period_end,
            "provider_billing_id": self.provider_billing_id,
            "measured_at": self.measured_at,
            "metadata": self.metadata,
        }


@dataclass(frozen=True, slots=True)
class CostComparison:
    """Comparison between estimated and measured costs."""

    provider_type: ProviderType
    model_id: str
    estimate: CostEstimate
    measured: MeasuredCost
    variance: Decimal  # measured - estimated (positive = over estimate)
    variance_percent: float
    is_within_tolerance: bool
    tolerance_percent: float = 10.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider_type": self.provider_type.value,
            "model_id": self.model_id,
            "estimate": self.estimate.to_dict(),
            "measured": self.measured.to_dict(),
            "variance": str(self.variance),
            "variance_percent": self.variance_percent,
            "is_within_tolerance": self.is_within_tolerance,
            "tolerance_percent": self.tolerance_percent,
        }


class AlertLevel(Enum):
    """Alert severity level."""

    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class AlertTrigger(Enum):
    """What triggered the alert."""

    QUOTA_THRESHOLD = "quota_threshold"
    COST_THRESHOLD = "cost_threshold"
    VARIANCE_EXCEEDED = "variance_exceeded"
    ANOMALY_DETECTED = "anomaly_detected"


@dataclass(frozen=True, slots=True)
class QuotaAlert:
    """Alert for quota or cost threshold breaches."""

    alert_id: str
    org_id: str
    alert_level: AlertLevel
    trigger: AlertTrigger
    meter_type: str | None = None
    provider_type: ProviderType | None = None
    model_id: str | None = None
    current_value: float | None = None
    threshold_value: float | None = None
    percentage: float | None = None
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)
    acknowledged: bool = False
    acknowledged_by: str | None = None
    acknowledged_at: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "alert_id": self.alert_id,
            "org_id": self.org_id,
            "alert_level": self.alert_level.value,
            "trigger": self.trigger.value,
            "meter_type": self.meter_type,
            "provider_type": self.provider_type.value if self.provider_type else None,
            "model_id": self.model_id,
            "current_value": self.current_value,
            "threshold_value": self.threshold_value,
            "percentage": self.percentage,
            "message": self.message,
            "details": self.details,
            "acknowledged": self.acknowledged,
            "acknowledged_by": self.acknowledged_by,
            "acknowledged_at": self.acknowledged_at,
            "created_at": self.created_at,
        }


class QuotaAlertRule:
    """Rule for generating quota alerts."""

    def __init__(
        self,
        rule_id: str,
        name: str,
        meter_type: str,
        warning_threshold: float = 0.75,  # 75%
        critical_threshold: float = 0.90,  # 90%
        org_id: str | None = None,
        enabled: bool = True,
    ) -> None:
        self.rule_id = rule_id
        self.name = name
        self.meter_type = meter_type
        self.warning_threshold = warning_threshold
        self.critical_threshold = critical_threshold
        self.org_id = org_id
        self.enabled = enabled

    def check(
        self,
        metering: MeteringSystem,
        org_id: str,
        period_start: str | None = None,
        period_end: str | None = None,
    ) -> list[QuotaAlert]:
        """Check the rule and return any alerts."""
        if not self.enabled:
            return []

        target_org = self.org_id or org_id
        check = metering.check_quota(target_org, self.meter_type, 0)
        if check.limit is None:
            return []  # Unlimited, no alerts

        percentage = check.used / float(check.limit) if check.limit > 0 else 0
        alerts: list[QuotaAlert] = []

        if percentage >= self.critical_threshold:
            alerts.append(
                QuotaAlert(
                    alert_id=f"alert-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}",
                    org_id=target_org,
                    alert_level=AlertLevel.CRITICAL,
                    trigger=AlertTrigger.QUOTA_THRESHOLD,
                    meter_type=self.meter_type,
                    current_value=check.used,
                    threshold_value=float(check.limit),
                    percentage=percentage * 100,
                    message=f"Critical: {self.meter_type} usage at {percentage:.1%} of quota",
                    details={"rule_id": self.rule_id, "rule_name": self.name},
                )
            )
        elif percentage >= self.warning_threshold:
            alerts.append(
                QuotaAlert(
                    alert_id=f"alert-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}",
                    org_id=target_org,
                    alert_level=AlertLevel.WARNING,
                    trigger=AlertTrigger.QUOTA_THRESHOLD,
                    meter_type=self.meter_type,
                    current_value=check.used,
                    threshold_value=float(check.limit),
                    percentage=percentage * 100,
                    message=f"Warning: {self.meter_type} usage at {percentage:.1%} of quota",
                    details={"rule_id": self.rule_id, "rule_name": self.name},
                )
            )

        return alerts


class CostAlertRule:
    """Rule for generating cost alerts."""

    def __init__(
        self,
        rule_id: str,
        name: str,
        provider_type: ProviderType,
        model_id: str | None = None,
        daily_cost_threshold: Decimal | None = None,
        monthly_cost_threshold: Decimal | None = None,
        variance_tolerance: float = 0.10,  # 10%
        enabled: bool = True,
    ) -> None:
        self.rule_id = rule_id
        self.name = name
        self.provider_type = provider_type
        self.model_id = model_id
        self.daily_cost_threshold = daily_cost_threshold
        self.monthly_cost_threshold = monthly_cost_threshold
        self.variance_tolerance = variance_tolerance
        self.enabled = enabled


class CostTracker:
    """Tracks provider costs with estimated vs measured comparison."""

    def __init__(self, state_dir: Path | str | None = None) -> None:
        if state_dir is None:
            state_dir = Path.home() / ".modelbridge" / "state"
        self._state_dir = Path(state_dir)
        self._state_dir.mkdir(parents=True, exist_ok=True)
        self._cost_metadata: dict[str, ProviderCostMetadata] = {}
        self._estimates: list[CostEstimate] = []
        self._measured: list[MeasuredCost] = []
        self._alerts: list[QuotaAlert] = []
        self._quota_alert_rules: list[QuotaAlertRule] = []
        self._cost_alert_rules: list[CostAlertRule] = []
        self._load()

    def _load(self) -> None:
        """Load cost metadata from disk."""
        # Implementation would load from JSON files
        pass

    def _save(self) -> None:
        """Save cost metadata to disk."""
        # Implementation would save to JSON files
        pass

    # -- Provider cost metadata --------------------------------------------

    def set_provider_cost(
        self,
        provider_type: ProviderType,
        provider_name: str,
        model_id: str,
        input_token_cost: Decimal | None = None,
        output_token_cost: Decimal | None = None,
        request_cost: Decimal | None = None,
        compute_cost_per_second: Decimal | None = None,
        minimum_charge: Decimal | None = None,
        currency: str = "USD",
        cost_unit: CostUnit = CostUnit.PER_TOKEN,
        metadata: dict[str, Any] | None = None,
    ) -> ProviderCostMetadata:
        """Set or update provider cost metadata."""
        key = f"{provider_type.value}:{model_id}"
        metadata_obj = ProviderCostMetadata(
            provider_type=provider_type,
            provider_name=provider_name,
            model_id=model_id,
            input_token_cost=input_token_cost,
            output_token_cost=output_token_cost,
            request_cost=request_cost,
            compute_cost_per_second=compute_cost_per_second,
            minimum_charge=minimum_charge,
            currency=currency,
            cost_unit=cost_unit,
            metadata=metadata or {},
        )
        self._cost_metadata[key] = metadata_obj
        self._save()
        return metadata_obj

    def get_provider_cost(
        self, provider_type: ProviderType, model_id: str
    ) -> ProviderCostMetadata | None:
        """Get provider cost metadata."""
        key = f"{provider_type.value}:{model_id}"
        return self._cost_metadata.get(key)

    def list_provider_costs(self) -> list[ProviderCostMetadata]:
        """List all provider cost metadata."""
        return list(self._cost_metadata.values())

    # -- Cost estimation ----------------------------------------------------

    def estimate_cost(
        self,
        provider_type: ProviderType,
        model_id: str,
        estimated_input_tokens: int,
        estimated_output_tokens: int,
        estimated_requests: int = 1,
        estimated_compute_seconds: float = 0.0,
    ) -> CostEstimate:
        """Estimate cost for a model invocation."""
        cost_meta = self.get_provider_cost(provider_type, model_id)
        if cost_meta is None:
            # No cost metadata, return zero estimate
            return CostEstimate(
                provider_type=provider_type,
                model_id=model_id,
                estimated_input_tokens=estimated_input_tokens,
                estimated_output_tokens=estimated_output_tokens,
                estimated_requests=estimated_requests,
                estimated_compute_seconds=estimated_compute_seconds,
            )

        breakdown = {}
        total = Decimal("0")

        if cost_meta.input_token_cost and estimated_input_tokens > 0:
            cost = (cost_meta.input_token_cost * Decimal(str(estimated_input_tokens))) / Decimal(
                "1000000"
            )
            breakdown["input_tokens"] = cost.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
            total += breakdown["input_tokens"]

        if cost_meta.output_token_cost and estimated_output_tokens > 0:
            cost = (cost_meta.output_token_cost * Decimal(str(estimated_output_tokens))) / Decimal(
                "1000000"
            )
            breakdown["output_tokens"] = cost.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
            total += breakdown["output_tokens"]

        if cost_meta.request_cost and estimated_requests > 0:
            cost = cost_meta.request_cost * Decimal(str(estimated_requests))
            breakdown["requests"] = cost.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
            total += breakdown["requests"]

        if cost_meta.compute_cost_per_second and estimated_compute_seconds > 0:
            cost = cost_meta.compute_cost_per_second * Decimal(str(estimated_compute_seconds))
            breakdown["compute"] = cost.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
            total += breakdown["compute"]

        if cost_meta.minimum_charge and total < cost_meta.minimum_charge:
            total = cost_meta.minimum_charge
            breakdown["minimum_charge_applied"] = total

        estimate = CostEstimate(
            provider_type=provider_type,
            model_id=model_id,
            estimated_input_tokens=estimated_input_tokens,
            estimated_output_tokens=estimated_output_tokens,
            estimated_requests=estimated_requests,
            estimated_compute_seconds=estimated_compute_seconds,
            estimated_cost=total,
            currency=cost_meta.currency,
            breakdown=breakdown,
        )
        self._estimates.append(estimate)
        return estimate

    # -- Measured cost recording --------------------------------------------

    def record_measured_cost(
        self,
        provider_type: ProviderType,
        model_id: str,
        actual_input_tokens: int,
        actual_output_tokens: int,
        actual_requests: int,
        actual_compute_seconds: float,
        measured_cost: Decimal,
        currency: str = "USD",
        provider_billing_id: str | None = None,
        billing_period_start: str | None = None,
        billing_period_end: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> MeasuredCost:
        """Record measured cost from provider billing."""
        if billing_period_start is None:
            billing_period_start = datetime.now(UTC).replace(day=1).isoformat()

        measured = MeasuredCost(
            provider_type=provider_type,
            model_id=model_id,
            actual_input_tokens=actual_input_tokens,
            actual_output_tokens=actual_output_tokens,
            actual_requests=actual_requests,
            actual_compute_seconds=actual_compute_seconds,
            measured_cost=measured_cost,
            currency=currency,
            billing_period_start=billing_period_start,
            billing_period_end=billing_period_end,
            provider_billing_id=provider_billing_id,
            metadata=metadata or {},
        )
        self._measured.append(measured)
        self._save()
        return measured

    # -- Cost comparison ----------------------------------------------------

    def compare_estimate_vs_measured(
        self,
        provider_type: ProviderType,
        model_id: str,
        tolerance_percent: float = 10.0,
    ) -> CostComparison | None:
        """Compare latest estimate vs measured cost for a model."""
        # Find latest estimate and measured for this provider/model
        estimates = [
            e
            for e in self._estimates
            if e.provider_type == provider_type and e.model_id == model_id
        ]
        measured_list = [
            m for m in self._measured if m.provider_type == provider_type and m.model_id == model_id
        ]

        if not estimates or not measured_list:
            return None

        estimate = estimates[-1]
        measured = measured_list[-1]

        variance = measured.measured_cost - estimate.estimated_cost
        variance_percent = (
            float(variance / estimate.estimated_cost * 100) if estimate.estimated_cost > 0 else 0
        )
        is_within = abs(variance_percent) <= tolerance_percent

        return CostComparison(
            provider_type=provider_type,
            model_id=model_id,
            estimate=estimate,
            measured=measured,
            variance=variance.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP),
            variance_percent=variance_percent,
            is_within_tolerance=is_within,
            tolerance_percent=tolerance_percent,
        )

    # -- Quota alerts -------------------------------------------------------

    def add_quota_alert_rule(self, rule: QuotaAlertRule) -> None:
        """Add a quota alert rule."""
        self._quota_alert_rules.append(rule)

    def remove_quota_alert_rule(self, rule_id: str) -> bool:
        """Remove a quota alert rule."""
        for i, rule in enumerate(self._quota_alert_rules):
            if rule.rule_id == rule_id:
                self._quota_alert_rules.pop(i)
                return True
        return False

    def check_quota_alerts(
        self,
        metering: MeteringSystem,
        org_id: str,
        period_start: str | None = None,
        period_end: str | None = None,
    ) -> list[QuotaAlert]:
        """Check all quota alert rules and return any alerts."""
        all_alerts: list[QuotaAlert] = []
        for rule in self._quota_alert_rules:
            alerts = rule.check(metering, org_id, period_start, period_end)
            all_alerts.extend(alerts)
        self._alerts.extend(all_alerts)
        self._save()
        return all_alerts

    def get_alerts(
        self,
        org_id: str | None = None,
        level: AlertLevel | None = None,
        unacknowledged_only: bool = False,
    ) -> list[QuotaAlert]:
        """Get alerts, optionally filtered."""
        alerts = self._alerts
        if org_id:
            alerts = [a for a in alerts if a.org_id == org_id]
        if level:
            alerts = [a for a in alerts if a.alert_level == level]
        if unacknowledged_only:
            alerts = [a for a in alerts if not a.acknowledged]
        return sorted(alerts, key=lambda a: a.created_at, reverse=True)

    def acknowledge_alert(self, alert_id: str, acknowledged_by: str) -> bool:
        """Acknowledge an alert."""
        for alert in self._alerts:
            if alert.alert_id == alert_id:
                # Create new acknowledged alert
                acknowledged = QuotaAlert(
                    alert_id=alert.alert_id,
                    org_id=alert.org_id,
                    alert_level=alert.alert_level,
                    trigger=alert.trigger,
                    meter_type=alert.meter_type,
                    provider_type=alert.provider_type,
                    model_id=alert.model_id,
                    current_value=alert.current_value,
                    threshold_value=alert.threshold_value,
                    percentage=alert.percentage,
                    message=alert.message,
                    details=alert.details,
                    acknowledged=True,
                    acknowledged_by=acknowledged_by,
                    acknowledged_at=datetime.now(UTC).isoformat(),
                    created_at=alert.created_at,
                )
                self._alerts = [a for a in self._alerts if a.alert_id != alert_id]
                self._alerts.append(acknowledged)
                self._save()
                return True
        return False


# Predefined provider cost metadata for common providers
DEFAULT_PROVIDER_COSTS: dict[str, ProviderCostMetadata] = {
    "openai:gpt-4": ProviderCostMetadata(
        provider_type=ProviderType.OPENAI_COMPATIBLE,
        provider_name="OpenAI",
        model_id="gpt-4",
        input_token_cost=Decimal("30.00"),  # $30/1M tokens
        output_token_cost=Decimal("60.00"),  # $60/1M tokens
        currency="USD",
    ),
    "openai:gpt-4-turbo": ProviderCostMetadata(
        provider_type=ProviderType.OPENAI_COMPATIBLE,
        provider_name="OpenAI",
        model_id="gpt-4-turbo",
        input_token_cost=Decimal("10.00"),
        output_token_cost=Decimal("30.00"),
        currency="USD",
    ),
    "openai:gpt-3.5-turbo": ProviderCostMetadata(
        provider_type=ProviderType.OPENAI_COMPATIBLE,
        provider_name="OpenAI",
        model_id="gpt-3.5-turbo",
        input_token_cost=Decimal("0.50"),
        output_token_cost=Decimal("1.50"),
        currency="USD",
    ),
    "anthropic:claude-3-opus": ProviderCostMetadata(
        provider_type=ProviderType.HOSTED_API,
        provider_name="Anthropic",
        model_id="claude-3-opus",
        input_token_cost=Decimal("15.00"),
        output_token_cost=Decimal("75.00"),
        currency="USD",
    ),
    "anthropic:claude-3-sonnet": ProviderCostMetadata(
        provider_type=ProviderType.HOSTED_API,
        provider_name="Anthropic",
        model_id="claude-3-sonnet",
        input_token_cost=Decimal("3.00"),
        output_token_cost=Decimal("15.00"),
        currency="USD",
    ),
    "anthropic:claude-3-haiku": ProviderCostMetadata(
        provider_type=ProviderType.HOSTED_API,
        provider_name="Anthropic",
        model_id="claude-3-haiku",
        input_token_cost=Decimal("0.25"),
        output_token_cost=Decimal("1.25"),
        currency="USD",
    ),
    "google:gemini-pro": ProviderCostMetadata(
        provider_type=ProviderType.HOSTED_API,
        provider_name="Google",
        model_id="gemini-pro",
        input_token_cost=Decimal("0.50"),
        output_token_cost=Decimal("1.50"),
        currency="USD",
    ),
}


__all__ = [
    "DEFAULT_PROVIDER_COSTS",
    "AlertLevel",
    "AlertTrigger",
    "CostAlertRule",
    "CostComparison",
    "CostEstimate",
    "CostTracker",
    "CostType",
    "CostUnit",
    "MeasuredCost",
    "ProviderCostMetadata",
    "QuotaAlert",
    "QuotaAlertRule",
]

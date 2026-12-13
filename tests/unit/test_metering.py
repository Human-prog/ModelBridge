"""Unit tests for the billing metering system.

Uses isolated state dirs per test so nothing is written to the real
``~/.modelbridge`` directory.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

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
    current_billing_period,
    get_plan_limits,
)
from modelbridge.persistence.storage import StorageEngine

# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #


@pytest.fixture
def state_dir(tmp_path: Path) -> Path:
    d = tmp_path / "state"
    d.mkdir()
    return d


@pytest.fixture
def metering(state_dir: Path) -> MeteringSystem:
    return MeteringSystem(state_dir=state_dir)


# --------------------------------------------------------------------------- #
# Plan limits
# --------------------------------------------------------------------------- #


def test_get_plan_limits_free() -> None:
    limits = get_plan_limits("free")
    assert limits[METER_API_REQUESTS] == 10_000
    assert limits[METER_INTEGRATIONS] == 3
    assert limits[METER_WORKSPACE_MEMBERS] == 5
    assert limits[METER_STORAGE_GB] == 5
    assert limits[METER_COMPUTE_MINUTES] == 600


def test_get_plan_limits_pro() -> None:
    limits = get_plan_limits("pro")
    assert limits[METER_API_REQUESTS] == 100_000
    assert limits[METER_INTEGRATIONS] == 25


def test_get_plan_limits_team() -> None:
    limits = get_plan_limits("team")
    assert limits[METER_API_REQUESTS] == 1_000_000
    assert limits[METER_INTEGRATIONS] == 100


def test_get_plan_limits_enterprise_unlimited() -> None:
    limits = get_plan_limits("enterprise")
    assert all(v == -1 for v in limits.values())


def test_get_plan_limits_unknown_falls_back_to_free() -> None:
    assert get_plan_limits("bogus") == get_plan_limits("free")


def test_get_plan_limits_case_insensitive() -> None:
    assert get_plan_limits("PRO") == get_plan_limits("pro")


# --------------------------------------------------------------------------- #
# Period helpers
# --------------------------------------------------------------------------- #


def test_current_billing_period() -> None:
    start, end = current_billing_period()
    now = datetime.now(UTC)
    start_dt = datetime.fromisoformat(start)
    end_dt = datetime.fromisoformat(end)
    assert start_dt.day == 1
    assert start_dt <= now < end_dt
    assert end_dt.month == (now.month % 12) + 1


# --------------------------------------------------------------------------- #
# Recording usage
# --------------------------------------------------------------------------- #


def test_record_usage_returns_record(metering: MeteringSystem) -> None:
    record = metering.record_usage("org-1", METER_API_REQUESTS, 42, feature="chat")
    assert isinstance(record, UsageRecord)
    assert record.org_id == "org-1"
    assert record.meter_type == METER_API_REQUESTS
    assert record.amount == 42.0
    assert record.feature == "chat"
    assert record.id  # stable UUID


def test_record_usage_persists_and_reads_back(metering: MeteringSystem) -> None:
    metering.record_usage("org-1", METER_API_REQUESTS, 10)
    metering.record_usage("org-1", METER_API_REQUESTS, 20)
    assert metering.get_usage("org-1", METER_API_REQUESTS) == 30.0


def test_record_usage_unknown_meter_raises(metering: MeteringSystem) -> None:
    with pytest.raises(UnknownMeterError):
        metering.record_usage("org-1", "bogus_meter", 1)


def test_record_usage_negative_amount_raises(metering: MeteringSystem) -> None:
    with pytest.raises(MeteringError):
        metering.record_usage("org-1", METER_API_REQUESTS, -5)


def test_record_usage_isolated_per_org(metering: MeteringSystem) -> None:
    metering.record_usage("org-a", METER_API_REQUESTS, 100)
    metering.record_usage("org-b", METER_API_REQUESTS, 50)
    assert metering.get_usage("org-a", METER_API_REQUESTS) == 100.0
    assert metering.get_usage("org-b", METER_API_REQUESTS) == 50.0


def test_record_api_request_convenience(metering: MeteringSystem) -> None:
    record = metering.record_api_request("org-1", count=7, feature="embed")
    assert record.meter_type == METER_API_REQUESTS
    assert record.amount == 7.0
    assert record.feature == "embed"
    assert metering.get_usage("org-1", METER_API_REQUESTS) == 7.0


# --------------------------------------------------------------------------- #
# Period filtering
# --------------------------------------------------------------------------- #


def test_get_usage_filters_by_period(metering: MeteringSystem) -> None:
    start, end = current_billing_period()
    # Record inside period
    metering.record_usage("org-1", METER_API_REQUESTS, 10)
    # Record with a timestamp outside the period (last month)
    last_month = (datetime.now(UTC).replace(day=1) - timedelta(days=1)).isoformat()
    storage = metering._storage
    storage.write_record(
        metering._USAGE_COLLECTION,
        "old-record",
        {
            "id": "old-record",
            "org_id": "org-1",
            "meter_type": METER_API_REQUESTS,
            "amount": 999,
            "feature": None,
            "recorded_at": last_month,
            "metadata": {},
        },
    )
    assert metering.get_usage("org-1", METER_API_REQUESTS, start, end) == 10.0


# --------------------------------------------------------------------------- #
# Org usage summary
# --------------------------------------------------------------------------- #


def test_get_org_usage_returns_all_meters(metering: MeteringSystem) -> None:
    metering.record_usage("org-1", METER_API_REQUESTS, 5)
    metering.record_usage("org-1", METER_INTEGRATIONS, 2)
    usage = metering.get_org_usage("org-1")
    assert usage[METER_API_REQUESTS] == 5.0
    assert usage[METER_INTEGRATIONS] == 2.0
    assert usage[METER_WORKSPACE_MEMBERS] == 0.0


# --------------------------------------------------------------------------- #
# Quota checking
# --------------------------------------------------------------------------- #


def test_check_quota_under_limit(metering: MeteringSystem) -> None:
    metering.record_usage("org-1", METER_API_REQUESTS, 100)
    check = metering.check_quota("org-1", METER_API_REQUESTS, 50, plan="free")
    assert check.allowed is True
    assert check.used == 100.0
    assert check.requested == 50.0
    assert check.remaining == 9_900.0


def test_check_quota_at_limit_allowed(metering: MeteringSystem) -> None:
    metering.record_usage("org-1", METER_INTEGRATIONS, 2)
    check = metering.check_quota("org-1", METER_INTEGRATIONS, 1, plan="free")
    # limit is 3, used 2, requested 1 -> exactly at limit -> allowed
    assert check.allowed is True


def test_check_quota_over_limit_not_allowed(metering: MeteringSystem) -> None:
    metering.record_usage("org-1", METER_INTEGRATIONS, 3)
    check = metering.check_quota("org-1", METER_INTEGRATIONS, 1, plan="free")
    # limit is 3, used 3, requested 1 -> not allowed
    assert check.allowed is False
    assert check.remaining == 0.0


def test_check_quota_enterprise_always_allowed(metering: MeteringSystem) -> None:
    metering.record_usage("org-1", METER_API_REQUESTS, 999_999)
    check = metering.check_quota("org-1", METER_API_REQUESTS, 1, plan="enterprise")
    assert check.allowed is True
    assert check.limit is None
    assert check.remaining is None


def test_check_quota_unknown_meter_raises(metering: MeteringSystem) -> None:
    with pytest.raises(UnknownMeterError):
        metering.check_quota("org-1", "bogus", 1, plan="free")


def test_check_quota_negative_requested_raises(metering: MeteringSystem) -> None:
    with pytest.raises(MeteringError):
        metering.check_quota("org-1", METER_API_REQUESTS, -1, plan="free")


# --------------------------------------------------------------------------- #
# Enforcement
# --------------------------------------------------------------------------- #


def test_enforce_allowed_returns_check(metering: MeteringSystem) -> None:
    check = metering.enforce("org-1", METER_API_REQUESTS, 5, plan="free")
    assert isinstance(check, QuotaCheck)
    assert check.allowed is True


def test_enforce_over_limit_raises(metering: MeteringSystem) -> None:
    metering.record_usage("org-1", METER_INTEGRATIONS, 3)
    with pytest.raises(MeteringLimitExceeded):
        metering.enforce("org-1", METER_INTEGRATIONS, 1, plan="free")


def test_enforce_does_not_record_usage(metering: MeteringSystem) -> None:
    # enforce should be a pure check; it must not create usage records
    metering.enforce("org-1", METER_API_REQUESTS, 5, plan="free")
    assert metering.get_usage("org-1", METER_API_REQUESTS) == 0.0


# --------------------------------------------------------------------------- #
# Reuse of an injected StorageEngine
# --------------------------------------------------------------------------- #


def test_injected_storage_engine_reused(tmp_path: Path) -> None:
    storage = StorageEngine(tmp_path / "injected_state")
    ms = MeteringSystem(storage=storage)
    ms.record_usage("org-x", METER_STORAGE_GB, 1.5)
    assert ms.get_usage("org-x", METER_STORAGE_GB) == 1.5


# --------------------------------------------------------------------------- #
# State dir env var
# --------------------------------------------------------------------------- #


def test_state_dir_env_var(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    custom = tmp_path / "custom_state"
    monkeypatch.setenv("MODELBRIDGE_STATE_DIR", str(custom))
    ms = MeteringSystem()
    ms.record_usage("org-1", METER_COMPUTE_MINUTES, 10)
    assert ms.get_usage("org-1", METER_COMPUTE_MINUTES) == 10.0
    assert (custom / "usage.json").exists()


# --------------------------------------------------------------------------- #
# Feature gating delegation
# --------------------------------------------------------------------------- #


def test_can_use_feature_delegates_to_auth() -> None:
    ms = MeteringSystem()
    # Free plan cannot use "integrations" (pro+ feature)
    assert ms.can_use_feature("org-1", "integrations", plan="free") is False
    # Team plan can
    assert ms.can_use_feature("org-1", "integrations", plan="team") is True
    # Enterprise gets everything including single_sign_on
    assert ms.can_use_feature("org-1", "single_sign_on", plan="enterprise") is True

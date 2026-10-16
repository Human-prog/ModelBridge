"""Contract tests for ``modelbridge.contracts.compatibility_v1``."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from modelbridge.contracts.compatibility_v1 import (
    CompatibilityAssessment,
    CompatibilityFinding,
    CompatibilityStatus,
)
from tests.fixtures.factories import (
    DEFAULT_MODEL_ID,
    DEFAULT_PLATFORM_ID,
    DEFAULT_PROVIDER_ID,
)

_NOW = datetime(2026, 1, 1, tzinfo=UTC)


class TestCompatibilityStatus:
    def test_all_six_states_exist_and_are_distinct(self) -> None:
        values = {status.value for status in CompatibilityStatus}
        assert len(values) == 6
        assert "unknown_untested" in values
        assert "unsupported" in values

    def test_unknown_and_unsupported_are_separate(self) -> None:
        distinct = {CompatibilityStatus.UNKNOWN_UNTESTED, CompatibilityStatus.UNSUPPORTED}
        assert len(distinct) == 2


class TestCompatibilityFinding:
    def test_requires_code_message_and_effect(self) -> None:
        with pytest.raises(ValidationError):
            CompatibilityFinding.model_validate({"code": "x", "message": "y"})

    def test_round_trip(self) -> None:
        finding = CompatibilityFinding(
            code="platform.provider_type_unsupported",
            message="platform does not accept local_server providers",
            effect=CompatibilityStatus.UNSUPPORTED,
        )
        restored = CompatibilityFinding.model_validate_json(finding.model_dump_json())
        assert restored == finding


class TestCompatibilityAssessment:
    def test_round_trip(self) -> None:
        assessment = CompatibilityAssessment(
            status=CompatibilityStatus.COMPATIBLE_WITH_LIMITATIONS,
            provider_id=DEFAULT_PROVIDER_ID,
            model_id=DEFAULT_MODEL_ID,
            platform_id=DEFAULT_PLATFORM_ID,
            findings=(
                CompatibilityFinding(
                    code="combination.limitations",
                    message="documented limitations apply",
                    effect=CompatibilityStatus.COMPATIBLE_WITH_LIMITATIONS,
                ),
            ),
            limitations=("no vision support",),
            assessed_at=_NOW,
        )
        restored = CompatibilityAssessment.model_validate_json(assessment.model_dump_json())
        assert restored == assessment
        assert restored.status is CompatibilityStatus.COMPATIBLE_WITH_LIMITATIONS

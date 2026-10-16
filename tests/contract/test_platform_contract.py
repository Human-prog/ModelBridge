"""Contract tests for ``modelbridge.contracts.platform_v1``."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from modelbridge.contracts.platform_v1 import (
    ConfigurationMechanism,
    ConfigurationSummary,
    DetectionStatus,
    PlatformDescriptor,
    PlatformDetection,
    PlatformFeature,
    PlatformInspection,
)
from modelbridge.contracts.provider_v1 import CapabilityState, ModelCapability, ProviderType
from tests.fixtures.factories import make_platform

_NOW = datetime(2026, 1, 1, tzinfo=UTC)


def make_detection(**overrides: Any) -> PlatformDetection:
    defaults: dict[str, Any] = {"status": DetectionStatus.DETECTED, "checked_at": _NOW}
    return PlatformDetection.model_validate({**defaults, **overrides})


class TestPlatformDescriptor:
    def test_minimal_descriptor_is_conservative(self) -> None:
        platform = make_platform()
        assert platform.features == {}
        assert platform.required_model_capabilities == frozenset()
        assert platform.limitations == ()

    def test_accepts_provider_types_and_requirements(self) -> None:
        platform = make_platform(
            accepted_provider_types=frozenset(
                {ProviderType.LOCAL_SERVER, ProviderType.OPENAI_COMPATIBLE}
            ),
            required_model_capabilities=frozenset({ModelCapability.TOOL_CALLING}),
            features={
                PlatformFeature.PROVIDER_SWITCH: CapabilityState.SUPPORTED,
                PlatformFeature.CONNECTION_VERIFY: CapabilityState.UNKNOWN,
            },
            limitations=("local models cannot use hosted-only features",),
        )
        assert ProviderType.OPENAI_COMPATIBLE in platform.accepted_provider_types
        assert platform.features[PlatformFeature.CONNECTION_VERIFY] is CapabilityState.UNKNOWN

    def test_rejects_unknown_fields(self) -> None:
        with pytest.raises(ValidationError):
            PlatformDescriptor.model_validate(
                {
                    "platform_id": "p",
                    "display_name": "P",
                    "config_mechanism": "json_file",
                    "extra": 1,
                }
            )

    def test_round_trip_serialization(self) -> None:
        platform = make_platform(
            version="1.2.3",
            features={PlatformFeature.AUTOMATED_APPLY: CapabilityState.UNSUPPORTED},
        )
        restored = PlatformDescriptor.model_validate_json(platform.model_dump_json())
        assert restored == platform


class TestConfigurationSummary:
    def test_round_trip_and_flags(self) -> None:
        summary = ConfigurationSummary(
            mechanism=ConfigurationMechanism.JSON_FILE,
            primary_path="/home/user/.config/example/config.json",
            exists=True,
            readable=True,
            writable=False,
            last_modified=_NOW,
        )
        restored = ConfigurationSummary.model_validate_json(summary.model_dump_json())
        assert restored == summary
        assert restored.writable is False

    def test_active_model_ref_defaults_to_unknown(self) -> None:
        summary = ConfigurationSummary(
            mechanism=ConfigurationMechanism.JSON_FILE,
            exists=False,
            readable=False,
            writable=True,
        )
        assert summary.active_model_ref is None

    def test_active_model_ref_round_trips(self) -> None:
        summary = ConfigurationSummary(
            mechanism=ConfigurationMechanism.JSON_FILE,
            exists=True,
            readable=True,
            writable=True,
            active_model_ref="ollama/qwen2.5-coder:7b",
        )
        restored = ConfigurationSummary.model_validate_json(summary.model_dump_json())
        assert restored.active_model_ref == "ollama/qwen2.5-coder:7b"


class TestPlatformDetection:
    def test_round_trip(self) -> None:
        detection = make_detection(version="0.9.1", notes=("config found in home",))
        restored = PlatformDetection.model_validate_json(detection.model_dump_json())
        assert restored == detection


class TestPlatformInspection:
    def test_allows_missing_descriptor_and_configuration(self) -> None:
        inspection = PlatformInspection(
            detection=make_detection(status=DetectionStatus.NOT_INSTALLED)
        )
        assert inspection.descriptor is None
        assert inspection.configuration is None

    def test_rejects_blank_descriptor_platform_id(self) -> None:
        payload = make_platform().model_dump(mode="json")
        payload["platform_id"] = "   "
        with pytest.raises(ValidationError, match="platform_id"):
            PlatformInspection.model_validate(
                {"detection": make_detection().model_dump(mode="json"), "descriptor": payload}
            )

    def test_round_trip(self) -> None:
        inspection = PlatformInspection(
            detection=make_detection(),
            descriptor=make_platform(),
            configuration=ConfigurationSummary(
                mechanism=ConfigurationMechanism.JSON_FILE,
                primary_path="C:/config.json",
                exists=True,
                readable=True,
                writable=True,
            ),
        )
        restored = PlatformInspection.model_validate_json(inspection.model_dump_json())
        assert restored == inspection

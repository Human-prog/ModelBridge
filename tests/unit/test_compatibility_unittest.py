"""Unit tests for the Phase 1 compatibility engine (Phase 4).

Each test pins one documented rule so regressions are visible immediately.

Converted from pytest to stdlib unittest so the suite runs without
third-party packages (pytest is not installed in this environment).
"""

from __future__ import annotations

import unittest

from modelbridge.contracts.compatibility_v1 import CompatibilityAssessment, CompatibilityStatus
from modelbridge.contracts.platform_v1 import PlatformDescriptor, ProviderType
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.contracts.provider_v1 import (
    ModelCapability,
    ModelDescriptor,
    ProviderDescriptor,
    ProviderHealth,
)
from modelbridge.core.compatibility import evaluate_compatibility
from tests.fixtures.factories import (
    make_capabilities,
    make_health,
    make_model,
    make_platform,
    make_profile,
    make_provider,
)


def evaluate(
    *,
    provider: ProviderDescriptor | None = None,
    model: ModelDescriptor | None = None,
    platform: PlatformDescriptor | None = None,
    profile: ConnectionProfile | None = None,
    health: ProviderHealth | None = None,
) -> CompatibilityAssessment:
    return evaluate_compatibility(
        provider=provider or make_provider(),
        model=model or make_model(),
        platform=platform or make_platform(),
        profile=profile or make_profile(),
        health=health if health is not None else make_health(),
    )


class TestVerifiedCases(unittest.TestCase):
    def test_reachable_provider_with_no_findings_is_verified(self) -> None:
        assessment = evaluate()
        self.assertIs(assessment.status, CompatibilityStatus.VERIFIED_COMPATIBLE)
        self.assertEqual(assessment.findings, ())

    def test_assessment_records_identifiers(self) -> None:
        profile = make_profile()
        assessment = evaluate(profile=profile)
        self.assertEqual(assessment.provider_id, "test-provider")
        self.assertEqual(assessment.model_id, "test-provider/test-model")
        self.assertEqual(assessment.platform_id, "test-platform")
        self.assertEqual(assessment.profile_id, profile.profile_id)


class TestHealthOutcomes(unittest.TestCase):
    def test_missing_health_is_unknown_not_optimistic(self) -> None:
        assessment = evaluate_compatibility(
            provider=make_provider(),
            model=make_model(),
            platform=make_platform(),
            profile=make_profile(),
            health=None,
        )
        self.assertIs(assessment.status, CompatibilityStatus.UNKNOWN_UNTESTED)
        self.assertEqual(
            [finding.code for finding in assessment.findings], ["provider.health_not_checked"]
        )

    def test_unavailable_provider_is_temporarily_unavailable(self) -> None:
        for status in ("unreachable", "timeout"):
            with self.subTest(status=status):
                assessment = evaluate(health=make_health(status=status))
                self.assertIs(
                    assessment.status, CompatibilityStatus.TEMPORARILY_UNAVAILABLE
                )

    def test_auth_or_config_problems_are_misconfigured(self) -> None:
        for status in ("auth_failed", "misconfigured"):
            with self.subTest(status=status):
                assessment = evaluate(health=make_health(status=status))
                self.assertIs(assessment.status, CompatibilityStatus.MISCONFIGURED)

    def test_unknown_health_is_unknown(self) -> None:
        assessment = evaluate(health=make_health(status="unknown"))
        self.assertIs(assessment.status, CompatibilityStatus.UNKNOWN_UNTESTED)

    def test_health_message_is_included_when_present(self) -> None:
        assessment = evaluate(
            health=make_health(
                status="unreachable", message="connection refused at /api/tags"
            )
        )
        self.assertTrue(
            any("connection refused" in finding.message for finding in assessment.findings)
        )


class TestPlatformSupport(unittest.TestCase):
    def test_provider_type_not_accepted_is_unsupported(self) -> None:
        platform = make_platform(accepted_provider_types=frozenset({ProviderType.HOSTED_API}))
        assessment = evaluate(platform=platform)
        self.assertIs(assessment.status, CompatibilityStatus.UNSUPPORTED)
        self.assertTrue(
            any(
                finding.code == "platform.provider_type_unsupported"
                for finding in assessment.findings
            )
        )

    def test_unsupported_beats_unavailable_in_severity(self) -> None:
        platform = make_platform(accepted_provider_types=frozenset({ProviderType.HOSTED_API}))
        assessment = evaluate(platform=platform, health=make_health(status="unreachable"))
        self.assertIs(assessment.status, CompatibilityStatus.UNSUPPORTED)


class TestRequiredCapabilities(unittest.TestCase):
    def test_required_capability_supported_passes(self) -> None:
        platform = make_platform(
            required_model_capabilities=frozenset({ModelCapability.TOOL_CALLING})
        )
        model = make_model(capabilities=make_capabilities(tool_calling="supported"))
        assessment = evaluate(platform=platform, model=model)
        self.assertIs(assessment.status, CompatibilityStatus.VERIFIED_COMPATIBLE)

    def test_required_capability_unsupported_blocks(self) -> None:
        platform = make_platform(
            required_model_capabilities=frozenset({ModelCapability.TOOL_CALLING})
        )
        model = make_model(capabilities=make_capabilities(tool_calling="unsupported"))
        assessment = evaluate(platform=platform, model=model)
        self.assertIs(assessment.status, CompatibilityStatus.UNSUPPORTED)
        self.assertTrue(
            any(
                finding.code == "model.capability_unsupported"
                for finding in assessment.findings
            )
        )

    def test_required_capability_unknown_is_never_assumed(self) -> None:
        profile = make_profile(required_capabilities=frozenset({ModelCapability.VISION}))
        assessment = evaluate(profile=profile)
        self.assertIs(assessment.status, CompatibilityStatus.UNKNOWN_UNTESTED)
        self.assertTrue(
            any(finding.code == "model.capability_unknown" for finding in assessment.findings)
        )

    def test_optional_capability_is_not_evaluated(self) -> None:
        model = make_model(capabilities=make_capabilities(vision="unsupported"))
        assessment = evaluate(model=model)
        self.assertIs(assessment.status, CompatibilityStatus.VERIFIED_COMPATIBLE)


class TestIdentityAndCredentialCoherence(unittest.TestCase):
    def test_model_belonging_to_other_provider_is_misconfigured(self) -> None:
        model = make_model(provider_id="other-provider")
        assessment = evaluate(model=model)
        self.assertIs(assessment.status, CompatibilityStatus.MISCONFIGURED)
        self.assertTrue(
            any(finding.code == "model.provider_mismatch" for finding in assessment.findings)
        )

    def test_profile_referencing_other_model_is_misconfigured(self) -> None:
        profile = make_profile(model_id="some/other-model")
        assessment = evaluate(profile=profile)
        self.assertIs(assessment.status, CompatibilityStatus.MISCONFIGURED)
        self.assertTrue(
            any(finding.code == "profile.model_mismatch" for finding in assessment.findings)
        )

    def test_missing_credential_for_credential_requiring_provider(self) -> None:
        provider = make_provider(credential_required=True)
        assessment = evaluate(provider=provider)
        self.assertIs(assessment.status, CompatibilityStatus.MISCONFIGURED)
        self.assertTrue(
            any(finding.code == "profile.credential_missing" for finding in assessment.findings)
        )

    def test_credential_reference_present_satisfies_requirement(self) -> None:
        provider = make_provider(credential_required=True)
        profile = make_profile(credential_ref="hosted-api-main")
        assessment = evaluate(provider=provider, profile=profile)
        self.assertIs(assessment.status, CompatibilityStatus.VERIFIED_COMPATIBLE)


class TestLimitations(unittest.TestCase):
    def test_declared_limitations_are_surfaced_and_non_blocking(self) -> None:
        provider = make_provider(limitations=("no structured output",))
        platform = make_platform(limitations=("local models lack agent mode",))
        assessment = evaluate(provider=provider, platform=platform)
        self.assertIs(assessment.status, CompatibilityStatus.COMPATIBLE_WITH_LIMITATIONS)
        self.assertEqual(
            assessment.limitations,
            ("no structured output", "local models lack agent mode"),
        )


if __name__ == "__main__":
    unittest.main()

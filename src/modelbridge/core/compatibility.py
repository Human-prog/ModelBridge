"""Compatibility evaluation between a provider, a model and a destination platform.

This is the Phase 0 evaluation core.  It works purely on declared contract data
(descriptors, health, profile) and performs no I/O; adapters supply the facts.

Evaluation rules (v1), in the order they are checked:

1. **Identity coherence** - the model must belong to the provider, and the
   profile must reference the same provider, model and platform.  Any mismatch
   is ``MISCONFIGURED``: the operation does not describe a coherent connection.
2. **Credential coherence** - a provider declaring ``credential_required`` with
   no ``credential_ref`` in the profile is ``MISCONFIGURED``.
3. **Provider type support** - the platform must accept the provider type;
   otherwise ``UNSUPPORTED``.
4. **Required capabilities** - union of the platform's requirements and the
   profile's requirements.  ``UNSUPPORTED`` capability support blocks
   (``UNSUPPORTED``); unknown support is never assumed and yields
   ``UNKNOWN_UNTESTED``.
5. **Availability** - the health result maps to a finding: unreachable/timeout
   are ``TEMPORARILY_UNAVAILABLE``, auth/misconfiguration are ``MISCONFIGURED``,
   never-checked or unknown health is ``UNKNOWN_UNTESTED``.
6. **Limitations** - any declared limitation (provider or platform) yields a
   non-blocking ``COMPATIBLE_WITH_LIMITATIONS`` finding.

The overall status is the most severe effect produced.  ``VERIFIED_COMPATIBLE``
therefore requires a reachable provider and no findings at all; it means
"no declared mismatch was found and the provider responded", not end-to-end
proof that a platform conversation works.  End-to-end proof requires
``VerificationDepth.END_TO_END`` verification recorded per operation.
"""

from __future__ import annotations

from datetime import UTC, datetime

from modelbridge.contracts.compatibility_v1 import (
    CompatibilityAssessment,
    CompatibilityFinding,
    CompatibilityStatus,
)
from modelbridge.contracts.platform_v1 import PlatformDescriptor
from modelbridge.contracts.profile_v1 import ConnectionProfile
from modelbridge.contracts.provider_v1 import (
    CapabilityState,
    HealthStatus,
    ModelDescriptor,
    ProviderDescriptor,
    ProviderHealth,
)

# Lower rank = more severe.  The overall status is the minimum rank produced.
_SEVERITY: dict[CompatibilityStatus, int] = {
    CompatibilityStatus.MISCONFIGURED: 0,
    CompatibilityStatus.UNSUPPORTED: 1,
    CompatibilityStatus.TEMPORARILY_UNAVAILABLE: 2,
    CompatibilityStatus.UNKNOWN_UNTESTED: 3,
    CompatibilityStatus.COMPATIBLE_WITH_LIMITATIONS: 4,
    CompatibilityStatus.VERIFIED_COMPATIBLE: 5,
}

_HEALTH_EFFECTS: dict[HealthStatus, CompatibilityStatus | None] = {
    HealthStatus.REACHABLE: None,
    HealthStatus.UNREACHABLE: CompatibilityStatus.TEMPORARILY_UNAVAILABLE,
    HealthStatus.TIMEOUT: CompatibilityStatus.TEMPORARILY_UNAVAILABLE,
    HealthStatus.AUTH_FAILED: CompatibilityStatus.MISCONFIGURED,
    HealthStatus.MISCONFIGURED: CompatibilityStatus.MISCONFIGURED,
    HealthStatus.UNKNOWN: CompatibilityStatus.UNKNOWN_UNTESTED,
}


def evaluate_compatibility(
    *,
    provider: ProviderDescriptor,
    model: ModelDescriptor,
    platform: PlatformDescriptor,
    profile: ConnectionProfile,
    health: ProviderHealth | None = None,
) -> CompatibilityAssessment:
    """Assess whether *profile* can connect *model* from *provider* to *platform*.

    ``health`` is the result of a recent health check, when one was performed.
    Passing ``None`` is allowed and produces an ``UNKNOWN_UNTESTED`` status
    rather than an optimistic verdict.
    """
    findings: list[CompatibilityFinding] = []

    findings.extend(_identity_findings(provider, model, platform, profile))
    findings.extend(_credential_findings(provider, profile))
    findings.extend(_provider_type_findings(provider, platform))
    findings.extend(_capability_findings(model, platform, profile))
    health_finding = _health_finding(health)
    if health_finding is not None:
        findings.append(health_finding)
    limitations_finding = _limitations_finding(provider, platform)
    if limitations_finding is not None:
        findings.append(limitations_finding)

    status = min(
        (finding.effect for finding in findings),
        key=_SEVERITY.__getitem__,
        default=CompatibilityStatus.VERIFIED_COMPATIBLE,
    )

    limitation_statements: list[str] = []
    if limitations_finding is not None:
        limitation_statements = [*provider.limitations, *platform.limitations]

    return CompatibilityAssessment(
        status=status,
        provider_id=provider.provider_id,
        model_id=model.model_id,
        platform_id=platform.platform_id,
        profile_id=profile.profile_id,
        findings=tuple(findings),
        limitations=tuple(limitation_statements),
        assessed_at=datetime.now(UTC),
    )


def _finding(code: str, message: str, effect: CompatibilityStatus) -> CompatibilityFinding:
    return CompatibilityFinding(code=code, message=message, effect=effect)


def _identity_findings(
    provider: ProviderDescriptor,
    model: ModelDescriptor,
    platform: PlatformDescriptor,
    profile: ConnectionProfile,
) -> list[CompatibilityFinding]:
    findings: list[CompatibilityFinding] = []
    if model.provider_id != provider.provider_id:
        findings.append(
            _finding(
                "model.provider_mismatch",
                f"model {model.model_id!r} belongs to provider {model.provider_id!r}, "
                f"not {provider.provider_id!r}",
                CompatibilityStatus.MISCONFIGURED,
            )
        )
    if profile.provider_id != provider.provider_id:
        findings.append(
            _finding(
                "profile.provider_mismatch",
                f"profile {profile.name!r} references provider {profile.provider_id!r}, "
                f"but {provider.provider_id!r} was evaluated",
                CompatibilityStatus.MISCONFIGURED,
            )
        )
    if profile.model_id != model.model_id:
        findings.append(
            _finding(
                "profile.model_mismatch",
                f"profile {profile.name!r} references model {profile.model_id!r}, "
                f"but {model.model_id!r} was evaluated",
                CompatibilityStatus.MISCONFIGURED,
            )
        )
    if profile.platform_id != platform.platform_id:
        findings.append(
            _finding(
                "profile.platform_mismatch",
                f"profile {profile.name!r} targets platform {profile.platform_id!r}, "
                f"but {platform.platform_id!r} was evaluated",
                CompatibilityStatus.MISCONFIGURED,
            )
        )
    return findings


def _credential_findings(
    provider: ProviderDescriptor,
    profile: ConnectionProfile,
) -> list[CompatibilityFinding]:
    if provider.credential_required and not profile.credential_ref:
        return [
            _finding(
                "profile.credential_missing",
                f"provider {provider.provider_id!r} requires a credential, but profile "
                f"{profile.name!r} has no credential reference",
                CompatibilityStatus.MISCONFIGURED,
            )
        ]
    return []


def _provider_type_findings(
    provider: ProviderDescriptor,
    platform: PlatformDescriptor,
) -> list[CompatibilityFinding]:
    if provider.provider_type in platform.accepted_provider_types:
        return []
    accepted = ", ".join(sorted(t.value for t in platform.accepted_provider_types)) or "(none)"
    return [
        _finding(
            "platform.provider_type_unsupported",
            f"platform {platform.platform_id!r} does not accept provider type "
            f"{provider.provider_type.value!r}; accepted: {accepted}",
            CompatibilityStatus.UNSUPPORTED,
        )
    ]


def _capability_findings(
    model: ModelDescriptor,
    platform: PlatformDescriptor,
    profile: ConnectionProfile,
) -> list[CompatibilityFinding]:
    required = platform.required_model_capabilities | profile.required_capabilities
    findings: list[CompatibilityFinding] = []
    for capability in sorted(required, key=lambda item: item.value):
        state = model.capabilities.state_of(capability)
        if state is CapabilityState.SUPPORTED:
            continue
        if state is CapabilityState.UNSUPPORTED:
            findings.append(
                _finding(
                    "model.capability_unsupported",
                    f"model {model.model_id!r} does not support required capability "
                    f"{capability.value!r}",
                    CompatibilityStatus.UNSUPPORTED,
                )
            )
        else:
            findings.append(
                _finding(
                    "model.capability_unknown",
                    f"support for required capability {capability.value!r} is not known "
                    f"for model {model.model_id!r}; ModelBridge does not assume support",
                    CompatibilityStatus.UNKNOWN_UNTESTED,
                )
            )
    return findings


def _health_finding(health: ProviderHealth | None) -> CompatibilityFinding | None:
    if health is None:
        return _finding(
            "provider.health_not_checked",
            "no health check has been performed for this provider instance",
            CompatibilityStatus.UNKNOWN_UNTESTED,
        )
    if health.status is HealthStatus.REACHABLE:
        return None
    effect = _HEALTH_EFFECTS.get(health.status, CompatibilityStatus.UNKNOWN_UNTESTED)
    if effect is None:  # defensive; REACHABLE is handled above
        return None
    detail = f": {health.message}" if health.message else ""
    return _finding(
        f"provider.health_{health.status.value}",
        f"provider health check reported {health.status.value}{detail}",
        effect,
    )


def _limitations_finding(
    provider: ProviderDescriptor,
    platform: PlatformDescriptor,
) -> CompatibilityFinding | None:
    limitations = [*provider.limitations, *platform.limitations]
    if not limitations:
        return None
    return _finding(
        "combination.limitations",
        "documented limitations apply: " + "; ".join(limitations),
        CompatibilityStatus.COMPATIBLE_WITH_LIMITATIONS,
    )

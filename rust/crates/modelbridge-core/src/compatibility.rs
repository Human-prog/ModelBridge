//! Compatibility evaluation between a provider, a model and a destination platform.
//!
//! Ported from Python `modelbridge.core.compatibility.evaluate_compatibility`.
//!
//! # Evaluation rules (v1), checked in order:
//!
//! 1. **Identity coherence** - the model must belong to the provider, and the
//!    profile must reference the same provider, model and platform.  Any
//!    mismatch is `MISCONFIGURED`.
//! 2. **Credential coherence** - a provider declaring `credential_required`
//!    with no `credential_ref` in the profile is `MISCONFIGURED`.
//! 3. **Provider type support** - the platform must accept the provider type;
//!    otherwise `UNSUPPORTED`.
//! 4. **Required capabilities** - union of the platform's requirements and the
//!    profile's requirements.  `UNSUPPORTED` capability support blocks;
//!    unknown support is never assumed and yields `UNKNOWN_UNTESTED`.
//! 5. **Availability** - the health result maps to a finding: unreachable/timeout
//!    are `TEMPORARILY_UNAVAILABLE`, auth/misconfiguration are `MISCONFIGURED`,
//!    never-checked or unknown health is `UNKNOWN_UNTESTED`.
//! 6. **Limitations** - any declared limitation yields a non-blocking
//!    `COMPATIBLE_WITH_LIMITATIONS` finding.
//!
//! The overall status is the most severe effect produced.

use serde::{Deserialize, Serialize};

/// Overall assessment of a provider/model/platform combination.
///
/// Severity order, most severe first:
/// `MISCONFIGURED` > `UNSUPPORTED` > `TEMPORARILY_UNAVAILABLE` >
/// `UNKNOWN_UNTESTED` > `COMPATIBLE_WITH_LIMITATIONS` > `VERIFIED_COMPATIBLE`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum CompatibilityStatus {
    VerifiedCompatible,
    CompatibleWithLimitations,
    Unsupported,
    UnknownUntested,
    TemporarilyUnavailable,
    Misconfigured,
}

impl CompatibilityStatus {
    /// Severity rank (lower = more severe). Used to compute the overall status.
    fn severity_rank(self) -> u8 {
        match self {
            CompatibilityStatus::Misconfigured => 0,
            CompatibilityStatus::Unsupported => 1,
            CompatibilityStatus::TemporarilyUnavailable => 2,
            CompatibilityStatus::UnknownUntested => 3,
            CompatibilityStatus::CompatibleWithLimitations => 4,
            CompatibilityStatus::VerifiedCompatible => 5,
        }
    }
}

impl std::fmt::Display for CompatibilityStatus {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            CompatibilityStatus::VerifiedCompatible => write!(f, "verified_compatible"),
            CompatibilityStatus::CompatibleWithLimitations => {
                write!(f, "compatible_with_limitations")
            }
            CompatibilityStatus::Unsupported => write!(f, "unsupported"),
            CompatibilityStatus::UnknownUntested => write!(f, "unknown_untested"),
            CompatibilityStatus::TemporarilyUnavailable => write!(f, "temporarily_unavailable"),
            CompatibilityStatus::Misconfigured => write!(f, "misconfigured"),
        }
    }
}

/// One observation about a combination, with the status it implies.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct CompatibilityFinding {
    /// Stable machine-readable identifier (e.g. `platform.provider_type_unsupported`).
    pub code: String,
    /// Human-readable message (must already be redacted).
    pub message: String,
    /// The status this finding implies.
    pub effect: CompatibilityStatus,
}

/// Recorded result of one compatibility evaluation.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct CompatibilityAssessment {
    pub status: CompatibilityStatus,
    pub provider_id: String,
    pub model_id: String,
    pub platform_id: String,
    pub profile_id: Option<String>,
    pub findings: Vec<CompatibilityFinding>,
    pub limitations: Vec<String>,
    /// Timestamp when the assessment was performed (RFC 3339).
    pub assessed_at: String,
}

impl CompatibilityAssessment {
    pub fn new(
        provider_id: String,
        model_id: String,
        platform_id: String,
        profile_id: Option<String>,
        findings: Vec<CompatibilityFinding>,
        limitations: Vec<String>,
    ) -> Self {
        let status = findings
            .iter()
            .map(|f| f.effect.severity_rank())
            .min()
            .map(|rank| match rank {
                0 => CompatibilityStatus::Misconfigured,
                1 => CompatibilityStatus::Unsupported,
                2 => CompatibilityStatus::TemporarilyUnavailable,
                3 => CompatibilityStatus::UnknownUntested,
                4 => CompatibilityStatus::CompatibleWithLimitations,
                _ => CompatibilityStatus::VerifiedCompatible,
            })
            .unwrap_or(CompatibilityStatus::VerifiedCompatible);

        Self {
            status,
            provider_id,
            model_id,
            platform_id,
            profile_id,
            findings,
            limitations,
            assessed_at: chrono::Utc::now().to_rfc3339(),
        }
    }
}

/// Provider type classification used by the compatibility engine.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum ProviderType {
    LocalServer,
    OpenAICompatible,
    HostedApi,
}

impl std::fmt::Display for ProviderType {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            ProviderType::LocalServer => write!(f, "local_server"),
            ProviderType::OpenAICompatible => write!(f, "openai_compatible"),
            ProviderType::HostedApi => write!(f, "hosted_api"),
        }
    }
}

/// Outcome of a provider health check.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum HealthStatus {
    Reachable,
    Unreachable,
    Timeout,
    AuthFailed,
    Misconfigured,
    Unknown,
}

impl std::fmt::Display for HealthStatus {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            HealthStatus::Reachable => write!(f, "reachable"),
            HealthStatus::Unreachable => write!(f, "unreachable"),
            HealthStatus::Timeout => write!(f, "timeout"),
            HealthStatus::AuthFailed => write!(f, "auth_failed"),
            HealthStatus::Misconfigured => write!(f, "misconfigured"),
            HealthStatus::Unknown => write!(f, "unknown"),
        }
    }
}

/// Tri-state capability support.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum CapabilityState {
    Supported,
    Unsupported,
    Unknown,
}

impl std::fmt::Display for CapabilityState {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            CapabilityState::Supported => write!(f, "supported"),
            CapabilityState::Unsupported => write!(f, "unsupported"),
            CapabilityState::Unknown => write!(f, "unknown"),
        }
    }
}

/// Capability states reported for a single model.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct ModelCapabilities {
    pub capabilities: std::collections::HashMap<String, CapabilityState>,
}

impl ModelCapabilities {
    /// Return the reported state, defaulting to `Unknown` when unlisted.
    pub fn state_of(&self, capability: &str) -> CapabilityState {
        self.capabilities
            .get(capability)
            .copied()
            .unwrap_or(CapabilityState::Unknown)
    }
}

/// Identity card of a provider adapter instance.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct ProviderDescriptor {
    pub provider_id: String,
    pub display_name: String,
    pub provider_type: ProviderType,
    pub endpoint: EndpointConfig,
    pub credential_required: bool,
    pub limitations: Vec<String>,
}

/// Non-secret connection metadata for a provider endpoint.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct EndpointConfig {
    pub base_url: String,
    pub timeout_seconds: f64,
    pub tls_verify: bool,
}

/// A model as reported by a provider.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct ModelDescriptor {
    pub model_id: String,
    pub provider_id: String,
    pub display_name: Option<String>,
    pub size_bytes: Option<i64>,
    pub digest: Option<String>,
    pub modified_at: Option<String>,
    pub capabilities: ModelCapabilities,
    pub attributes: std::collections::HashMap<String, String>,
}

/// Result of a provider health check.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct ProviderHealth {
    pub status: HealthStatus,
    pub checked_at: String,
    pub latency_ms: Option<f64>,
    pub message: Option<String>,
}

/// Identity card of a platform adapter instance.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct PlatformDescriptor {
    pub platform_id: String,
    pub display_name: String,
    pub version: Option<String>,
    pub config_mechanism: String,
    pub features: std::collections::HashMap<String, CapabilityState>,
    pub accepted_provider_types: Vec<ProviderType>,
    pub required_model_capabilities: Vec<String>,
    pub limitations: Vec<String>,
}

/// A connection profile reference (lightweight, for compatibility evaluation).
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct CompatibilityProfile {
    pub profile_id: String,
    pub provider_id: String,
    pub model_id: String,
    pub platform_id: String,
    pub credential_ref: Option<String>,
    pub required_capabilities: Vec<String>,
}

/// Assess whether *profile* can connect *model* from *provider* to *platform*.
///
/// `health` is the result of a recent health check, when one was performed.
/// Passing `None` produces an `UnknownUntested` status rather than an
/// optimistic verdict.
pub fn evaluate_compatibility(
    provider: &ProviderDescriptor,
    model: &ModelDescriptor,
    platform: &PlatformDescriptor,
    profile: &CompatibilityProfile,
    health: Option<&ProviderHealth>,
) -> CompatibilityAssessment {
    let mut findings: Vec<CompatibilityFinding> = Vec::new();

    findings.extend(identity_findings(provider, model, platform, profile));
    findings.extend(credential_findings(provider, profile));
    findings.extend(provider_type_findings(provider, platform));
    findings.extend(capability_findings(model, platform, profile));

    if let Some(health_finding) = health_finding(health) {
        findings.push(health_finding);
    }

    if let Some(limitations_finding) = limitations_finding(provider, platform) {
        findings.push(limitations_finding);
    }

    let limitation_statements: Vec<String> = [
        provider.limitations.as_slice(),
        platform.limitations.as_slice(),
    ]
    .concat();

    CompatibilityAssessment::new(
        provider.provider_id.clone(),
        model.model_id.clone(),
        platform.platform_id.clone(),
        Some(profile.profile_id.clone()),
        findings,
        limitation_statements,
    )
}

fn finding(code: &str, message: &str, effect: CompatibilityStatus) -> CompatibilityFinding {
    CompatibilityFinding {
        code: code.to_string(),
        message: message.to_string(),
        effect,
    }
}

fn identity_findings(
    provider: &ProviderDescriptor,
    model: &ModelDescriptor,
    platform: &PlatformDescriptor,
    profile: &CompatibilityProfile,
) -> Vec<CompatibilityFinding> {
    let mut findings = Vec::new();

    if model.provider_id != provider.provider_id {
        findings.push(finding(
            "model.provider_mismatch",
            &format!(
                "model '{}' belongs to provider '{}', not '{}'",
                model.model_id, model.provider_id, provider.provider_id
            ),
            CompatibilityStatus::Misconfigured,
        ));
    }
    if profile.provider_id != provider.provider_id {
        findings.push(finding(
            "profile.provider_mismatch",
            &format!(
                "profile '{}' references provider '{}', but '{}' was evaluated",
                profile.profile_id, profile.provider_id, provider.provider_id
            ),
            CompatibilityStatus::Misconfigured,
        ));
    }
    if profile.model_id != model.model_id {
        findings.push(finding(
            "profile.model_mismatch",
            &format!(
                "profile '{}' references model '{}', but '{}' was evaluated",
                profile.profile_id, profile.model_id, model.model_id
            ),
            CompatibilityStatus::Misconfigured,
        ));
    }
    if profile.platform_id != platform.platform_id {
        findings.push(finding(
            "profile.platform_mismatch",
            &format!(
                "profile '{}' targets platform '{}', but '{}' was evaluated",
                profile.profile_id, profile.platform_id, platform.platform_id
            ),
            CompatibilityStatus::Misconfigured,
        ));
    }

    findings
}

fn credential_findings(
    provider: &ProviderDescriptor,
    profile: &CompatibilityProfile,
) -> Vec<CompatibilityFinding> {
    if provider.credential_required && profile.credential_ref.is_none() {
        return vec![finding(
            "profile.credential_missing",
            &format!(
                "provider '{}' requires a credential, but profile '{}' has no credential reference",
                provider.provider_id, profile.profile_id
            ),
            CompatibilityStatus::Misconfigured,
        )];
    }
    Vec::new()
}

fn provider_type_findings(
    provider: &ProviderDescriptor,
    platform: &PlatformDescriptor,
) -> Vec<CompatibilityFinding> {
    if platform
        .accepted_provider_types
        .iter()
        .any(|t| *t == provider.provider_type)
    {
        return Vec::new();
    }
    let accepted: Vec<String> = platform
        .accepted_provider_types
        .iter()
        .map(|t| t.to_string())
        .collect();
    let accepted_str = if accepted.is_empty() {
        "(none)".to_string()
    } else {
        accepted.join(", ")
    };
    vec![finding(
        "platform.provider_type_unsupported",
        &format!(
            "platform '{}' does not accept provider type '{}'; accepted: {}",
            platform.platform_id, provider.provider_type, accepted_str
        ),
        CompatibilityStatus::Unsupported,
    )]
}

fn capability_findings(
    model: &ModelDescriptor,
    platform: &PlatformDescriptor,
    profile: &CompatibilityProfile,
) -> Vec<CompatibilityFinding> {
    let mut required: std::collections::BTreeSet<String> = platform
        .required_model_capabilities
        .iter()
        .cloned()
        .collect();
    required.extend(profile.required_capabilities.iter().cloned());

    let mut findings = Vec::new();
    for capability in required {
        let state = model.capabilities.state_of(&capability);
        match state {
            CapabilityState::Supported => continue,
            CapabilityState::Unsupported => {
                findings.push(finding(
                    "model.capability_unsupported",
                    &format!(
                        "model '{}' does not support required capability '{}'",
                        model.model_id, capability
                    ),
                    CompatibilityStatus::Unsupported,
                ));
            }
            CapabilityState::Unknown => {
                findings.push(finding(
                    "model.capability_unknown",
                    &format!(
                        "support for required capability '{}' is not known for model '{}'; ModelBridge does not assume support",
                        capability, model.model_id
                    ),
                    CompatibilityStatus::UnknownUntested,
                ));
            }
        }
    }
    findings
}

fn health_finding(health: Option<&ProviderHealth>) -> Option<CompatibilityFinding> {
    let health = match health {
        Some(h) => h,
        None => {
            return Some(finding(
                "provider.health_not_checked",
                "no health check has been performed for this provider instance",
                CompatibilityStatus::UnknownUntested,
            ));
        }
    };

    if health.status == HealthStatus::Reachable {
        return None;
    }

    let effect = match health.status {
        HealthStatus::Unreachable | HealthStatus::Timeout => {
            CompatibilityStatus::TemporarilyUnavailable
        }
        HealthStatus::AuthFailed | HealthStatus::Misconfigured => {
            CompatibilityStatus::Misconfigured
        }
        HealthStatus::Unknown => CompatibilityStatus::UnknownUntested,
        HealthStatus::Reachable => CompatibilityStatus::VerifiedCompatible,
    };

    let detail = health
        .message
        .as_deref()
        .map(|m| format!(": {m}"))
        .unwrap_or_default();

    Some(finding(
        &format!("provider.health_{}", health.status),
        &format!("provider health check reported {}{}", health.status, detail),
        effect,
    ))
}

fn limitations_finding(
    provider: &ProviderDescriptor,
    platform: &PlatformDescriptor,
) -> Option<CompatibilityFinding> {
    let limitations: Vec<&str> = provider
        .limitations
        .iter()
        .map(|s| s.as_str())
        .chain(platform.limitations.iter().map(|s| s.as_str()))
        .collect();

    if limitations.is_empty() {
        return None;
    }

    Some(finding(
        "combination.limitations",
        &format!("documented limitations apply: {}", limitations.join("; ")),
        CompatibilityStatus::CompatibleWithLimitations,
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn test_provider() -> ProviderDescriptor {
        ProviderDescriptor {
            provider_id: "ollama".to_string(),
            display_name: "Ollama".to_string(),
            provider_type: ProviderType::LocalServer,
            endpoint: EndpointConfig {
                base_url: "http://127.0.0.1:11434".to_string(),
                timeout_seconds: 10.0,
                tls_verify: true,
            },
            credential_required: false,
            limitations: vec![],
        }
    }

    fn test_model() -> ModelDescriptor {
        ModelDescriptor {
            model_id: "phi4-mini:latest".to_string(),
            provider_id: "ollama".to_string(),
            display_name: Some("Phi-4 Mini".to_string()),
            size_bytes: None,
            digest: None,
            modified_at: None,
            capabilities: ModelCapabilities::default(),
            attributes: std::collections::HashMap::new(),
        }
    }

    fn test_platform() -> PlatformDescriptor {
        PlatformDescriptor {
            platform_id: "opencode".to_string(),
            display_name: "OpenCode".to_string(),
            version: None,
            config_mechanism: "json_file".to_string(),
            features: std::collections::HashMap::new(),
            accepted_provider_types: vec![ProviderType::LocalServer],
            required_model_capabilities: vec![],
            limitations: vec![],
        }
    }

    fn test_profile() -> CompatibilityProfile {
        CompatibilityProfile {
            profile_id: "test-profile".to_string(),
            provider_id: "ollama".to_string(),
            model_id: "phi4-mini:latest".to_string(),
            platform_id: "opencode".to_string(),
            credential_ref: None,
            required_capabilities: vec![],
        }
    }

    #[test]
    fn verified_compatible_when_all_ok() {
        let assessment = evaluate_compatibility(
            &test_provider(),
            &test_model(),
            &test_platform(),
            &test_profile(),
            Some(&ProviderHealth {
                status: HealthStatus::Reachable,
                checked_at: chrono::Utc::now().to_rfc3339(),
                latency_ms: Some(5.0),
                message: None,
            }),
        );
        assert_eq!(assessment.status, CompatibilityStatus::VerifiedCompatible);
        assert!(assessment.findings.is_empty());
    }

    #[test]
    fn misconfigured_on_provider_mismatch() {
        let mut model = test_model();
        model.provider_id = "different-provider".to_string();
        let assessment = evaluate_compatibility(
            &test_provider(),
            &model,
            &test_platform(),
            &test_profile(),
            Some(&ProviderHealth {
                status: HealthStatus::Reachable,
                checked_at: chrono::Utc::now().to_rfc3339(),
                latency_ms: None,
                message: None,
            }),
        );
        assert_eq!(assessment.status, CompatibilityStatus::Misconfigured);
        assert!(!assessment.findings.is_empty());
    }

    #[test]
    fn misconfigured_on_missing_credential() {
        let mut provider = test_provider();
        provider.credential_required = true;
        let assessment = evaluate_compatibility(
            &provider,
            &test_model(),
            &test_platform(),
            &test_profile(),
            Some(&ProviderHealth {
                status: HealthStatus::Reachable,
                checked_at: chrono::Utc::now().to_rfc3339(),
                latency_ms: None,
                message: None,
            }),
        );
        assert_eq!(assessment.status, CompatibilityStatus::Misconfigured);
        assert!(
            assessment
                .findings
                .iter()
                .any(|f| f.code == "profile.credential_missing")
        );
    }

    #[test]
    fn unsupported_on_provider_type_mismatch() {
        let mut platform = test_platform();
        platform.accepted_provider_types = vec![ProviderType::HostedApi];
        let assessment = evaluate_compatibility(
            &test_provider(),
            &test_model(),
            &platform,
            &test_profile(),
            Some(&ProviderHealth {
                status: HealthStatus::Reachable,
                checked_at: chrono::Utc::now().to_rfc3339(),
                latency_ms: None,
                message: None,
            }),
        );
        assert_eq!(assessment.status, CompatibilityStatus::Unsupported);
    }

    #[test]
    fn unknown_untested_when_no_health() {
        let assessment = evaluate_compatibility(
            &test_provider(),
            &test_model(),
            &test_platform(),
            &test_profile(),
            None,
        );
        assert_eq!(assessment.status, CompatibilityStatus::UnknownUntested);
    }

    #[test]
    fn temporarily_unavailable_on_unreachable() {
        let assessment = evaluate_compatibility(
            &test_provider(),
            &test_model(),
            &test_platform(),
            &test_profile(),
            Some(&ProviderHealth {
                status: HealthStatus::Unreachable,
                checked_at: chrono::Utc::now().to_rfc3339(),
                latency_ms: None,
                message: None,
            }),
        );
        assert_eq!(
            assessment.status,
            CompatibilityStatus::TemporarilyUnavailable
        );
    }

    #[test]
    fn compatible_with_limitations_when_limitations_declared() {
        let mut provider = test_provider();
        provider.limitations = vec!["no structured output for local models".to_string()];
        let assessment = evaluate_compatibility(
            &provider,
            &test_model(),
            &test_platform(),
            &test_profile(),
            Some(&ProviderHealth {
                status: HealthStatus::Reachable,
                checked_at: chrono::Utc::now().to_rfc3339(),
                latency_ms: None,
                message: None,
            }),
        );
        assert_eq!(
            assessment.status,
            CompatibilityStatus::CompatibleWithLimitations
        );
        assert!(!assessment.limitations.is_empty());
    }

    #[test]
    fn capability_unknown_when_not_reported() {
        let mut platform = test_platform();
        platform.required_model_capabilities = vec!["vision".to_string()];
        let assessment = evaluate_compatibility(
            &test_provider(),
            &test_model(),
            &platform,
            &test_profile(),
            Some(&ProviderHealth {
                status: HealthStatus::Reachable,
                checked_at: chrono::Utc::now().to_rfc3339(),
                latency_ms: None,
                message: None,
            }),
        );
        assert_eq!(assessment.status, CompatibilityStatus::UnknownUntested);
        assert!(
            assessment
                .findings
                .iter()
                .any(|f| f.code == "model.capability_unknown")
        );
    }
}

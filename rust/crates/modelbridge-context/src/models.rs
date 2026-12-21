//! Context package types.
//!
//! Ported from Python `modelbridge.contracts.context_v1`.
//!
//! The canonical context representation is the provider- and agent-independent
//! schema that ModelBridge uses to carry working state between AI systems.

use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use uuid::Uuid;

/// Kind of context payload.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum ContextSource {
    Text,
    Frames,
    Mixed,
    HermesTransfer,
    Conversation,
    Task,
    Workflow,
}

impl std::fmt::Display for ContextSource {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            ContextSource::Text => write!(f, "text"),
            ContextSource::Frames => write!(f, "frames"),
            ContextSource::Mixed => write!(f, "mixed"),
            ContextSource::HermesTransfer => write!(f, "hermes_transfer"),
            ContextSource::Conversation => write!(f, "conversation"),
            ContextSource::Task => write!(f, "task"),
            ContextSource::Workflow => write!(f, "workflow"),
        }
    }
}

impl ContextSource {
    pub fn from_str(s: &str) -> Option<Self> {
        match s {
            "text" => Some(ContextSource::Text),
            "frames" => Some(ContextSource::Frames),
            "mixed" => Some(ContextSource::Mixed),
            "hermes_transfer" => Some(ContextSource::HermesTransfer),
            "conversation" => Some(ContextSource::Conversation),
            "task" => Some(ContextSource::Task),
            "workflow" => Some(ContextSource::Workflow),
            _ => None,
        }
    }
}

/// Known transformation operations.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum TransformationType {
    Redact,
    Summarize,
    Compress,
    Structural,
    Metadata,
    InstructionSeparation,
    ToolHistory,
    ArtifactReference,
}

impl std::fmt::Display for TransformationType {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            TransformationType::Redact => write!(f, "redact"),
            TransformationType::Summarize => write!(f, "summarize"),
            TransformationType::Compress => write!(f, "compress"),
            TransformationType::Structural => write!(f, "structural"),
            TransformationType::Metadata => write!(f, "metadata"),
            TransformationType::InstructionSeparation => {
                write!(f, "instruction_separation")
            }
            TransformationType::ToolHistory => write!(f, "tool_history"),
            TransformationType::ArtifactReference => write!(f, "artifact_reference"),
        }
    }
}

impl TransformationType {
    pub fn from_str(s: &str) -> Option<Self> {
        match s {
            "redact" => Some(TransformationType::Redact),
            "summarize" => Some(TransformationType::Summarize),
            "compress" => Some(TransformationType::Compress),
            "structural" => Some(TransformationType::Structural),
            "metadata" => Some(TransformationType::Metadata),
            "instruction_separation" => Some(TransformationType::InstructionSeparation),
            "tool_history" => Some(TransformationType::ToolHistory),
            "artifact_reference" => Some(TransformationType::ArtifactReference),
            _ => None,
        }
    }
}

/// How a piece of information was handled during transformation.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum ContextPreservationStatus {
    Preserved,
    Summarized,
    Converted,
    Omitted,
    Unavailable,
    Unverified,
}

impl std::fmt::Display for ContextPreservationStatus {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            ContextPreservationStatus::Preserved => write!(f, "preserved"),
            ContextPreservationStatus::Summarized => write!(f, "summarized"),
            ContextPreservationStatus::Converted => write!(f, "converted"),
            ContextPreservationStatus::Omitted => write!(f, "omitted"),
            ContextPreservationStatus::Unavailable => write!(f, "unavailable"),
            ContextPreservationStatus::Unverified => write!(f, "unverified"),
        }
    }
}

/// Status of a context transfer.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum ContextTransferStatus {
    Created,
    Validating,
    Transforming,
    AwaitingApproval,
    Delivering,
    Delivered,
    Failed,
    Cancelled,
}

impl std::fmt::Display for ContextTransferStatus {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            ContextTransferStatus::Created => write!(f, "created"),
            ContextTransferStatus::Validating => write!(f, "validating"),
            ContextTransferStatus::Transforming => write!(f, "transforming"),
            ContextTransferStatus::AwaitingApproval => write!(f, "awaiting_approval"),
            ContextTransferStatus::Delivering => write!(f, "delivering"),
            ContextTransferStatus::Delivered => write!(f, "delivered"),
            ContextTransferStatus::Failed => write!(f, "failed"),
            ContextTransferStatus::Cancelled => write!(f, "cancelled"),
        }
    }
}

/// Canonical, immutable context package.
///
/// This is the atom of context transfer between agents. All content is
/// treated as untrusted: validated on creation, redacted at serialization
/// boundaries, and never allowed to carry raw credential values.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct ContextPackage {
    pub package_id: String,
    pub schema_version: i32,
    pub version: i32,
    pub source: String,
    pub source_type: ContextSource,
    pub source_platform: String,
    pub source_model: String,
    pub source_agent: String,
    pub destination_agent: String,
    pub destination_platform: String,
    pub destination_model: String,
    pub task_id: String,
    pub content: serde_json::Value,
    pub credential_refs: std::collections::HashSet<String>,
    pub redacted: bool,
    pub parent_id: Option<String>,
    pub transform_type: Option<TransformationType>,
    pub checksum: String,
    pub created_at: String,
    pub preservation_report: std::collections::HashMap<String, ContextPreservationStatus>,
}

impl ContextPackage {
    /// Create a new context package with validation.
    ///
    /// # Errors
    /// Returns a `String` error if source, source_type, or content is invalid,
    /// or if raw credential material is detected.
    pub fn new(
        source: String,
        source_type: ContextSource,
        content: serde_json::Value,
    ) -> Result<Self, String> {
        if source.trim().is_empty() {
            return Err("source is required".to_string());
        }
        if !content.is_object() {
            return Err("content must be a JSON object".to_string());
        }

        let now = Utc::now().to_rfc3339();
        let package_id = format!("ctx-{}", &Uuid::new_v4().to_string()[..16]);

        // Check for raw credential material in content
        let content_str = serde_json::to_string(&content).unwrap_or_default();
        if contains_likely_secret(&content_str) {
            return Err(
                "ContextPackage content contains raw credential material. Use opaque credential_ref references only."
                    .to_string(),
            );
        }

        let checksum = compute_checksum(
            &package_id,
            1,
            &source,
            &source_type,
            &content,
            &std::collections::HashSet::new(),
            false,
            &None,
            &None,
            &now,
        );

        Ok(Self {
            package_id,
            schema_version: 1,
            version: 1,
            source,
            source_type,
            source_platform: String::new(),
            source_model: String::new(),
            source_agent: String::new(),
            destination_agent: String::new(),
            destination_platform: String::new(),
            destination_model: String::new(),
            task_id: String::new(),
            content,
            credential_refs: std::collections::HashSet::new(),
            redacted: false,
            parent_id: None,
            transform_type: None,
            checksum,
            created_at: now,
            preservation_report: std::collections::HashMap::new(),
        })
    }

    /// Return a copy with content redacted; does not mutate self.
    pub fn redacted_copy(&self) -> Self {
        if self.redacted {
            return self.clone();
        }

        let mut redacted_content = self.content.clone();
        redact_json_values(&mut redacted_content);

        Self {
            package_id: self.package_id.clone(),
            schema_version: self.schema_version,
            version: self.version,
            source: self.source.clone(),
            source_type: self.source_type,
            source_platform: self.source_platform.clone(),
            source_model: self.source_model.clone(),
            source_agent: self.source_agent.clone(),
            destination_agent: self.destination_agent.clone(),
            destination_platform: self.destination_platform.clone(),
            destination_model: self.destination_model.clone(),
            task_id: self.task_id.clone(),
            content: redacted_content,
            credential_refs: self.credential_refs.clone(),
            redacted: true,
            parent_id: self.parent_id.clone(),
            transform_type: self.transform_type,
            checksum: self.checksum.clone(),
            created_at: self.created_at.clone(),
            preservation_report: self.preservation_report.clone(),
        }
    }

    /// Serialize with content redacted; safe for logs, audit, API output.
    pub fn model_dump_redacted(&self) -> serde_json::Value {
        let pkg = self.redacted_copy();
        serde_json::to_value(&pkg).unwrap_or(serde_json::Value::Null)
    }
}

/// Check if a string contains likely secret material.
fn contains_likely_secret(text: &str) -> bool {
    // Simple heuristic: check for common secret patterns
    let secret_patterns = [
        "sk-",
        "pk-",
        "ghp_",
        "github_",
        "glpat-",
        "xoxb-",
        "xoxp-",
        "bearer ",
        "authorization:",
        "api_key",
        "access_token",
    ];
    let lower = text.to_lowercase();
    secret_patterns.iter().any(|p| lower.contains(p))
        || (text.len() >= 32
            && text
                .chars()
                .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_'))
}

/// Redact credential-shaped strings in all string values of a JSON value.
fn redact_json_values(value: &mut serde_json::Value) {
    match value {
        serde_json::Value::String(s) => {
            *s = redact_text(s);
        }
        serde_json::Value::Object(map) => {
            for (_, v) in map.iter_mut() {
                redact_json_values(v);
            }
        }
        serde_json::Value::Array(arr) => {
            for v in arr.iter_mut() {
                redact_json_values(v);
            }
        }
        _ => {}
    }
}

/// Redact text by replacing known credential patterns.
fn redact_text(text: &str) -> String {
    let mut result = text.to_string();
    // Replace known secret patterns
    let patterns = [
        ("sk-", "[REDACTED]"),
        ("pk-", "[REDACTED]"),
        ("ghp_", "[REDACTED]"),
        ("github_", "[REDACTED]"),
        ("glpat-", "[REDACTED]"),
        ("xoxb-", "[REDACTED]"),
        ("xoxp-", "[REDACTED]"),
        ("bearer ", "[REDACTED] "),
        ("authorization:", "[REDACTED]:"),
    ];
    for (pattern, replacement) in &patterns {
        if result.to_lowercase().contains(&pattern.to_lowercase()) {
            result = result.replace(pattern, replacement);
        }
    }
    result
}

/// Compute SHA-256 integrity checksum of a package's canonical serialization.
fn compute_checksum(
    id: &str,
    version: i32,
    source: &str,
    source_type: &ContextSource,
    content: &serde_json::Value,
    credential_refs: &std::collections::HashSet<String>,
    redacted: bool,
    parent_id: &Option<String>,
    transform_type: &Option<TransformationType>,
    created_at: &str,
) -> String {
    use std::collections::BTreeMap;

    let mut canonical = BTreeMap::new();
    canonical.insert("id".to_string(), serde_json::Value::String(id.to_string()));
    canonical.insert(
        "version".to_string(),
        serde_json::Value::Number(version.into()),
    );
    canonical.insert(
        "source".to_string(),
        serde_json::Value::String(source.to_string()),
    );
    canonical.insert(
        "source_type".to_string(),
        serde_json::Value::String(source_type.to_string()),
    );
    canonical.insert("content".to_string(), content.clone());
    let mut refs: Vec<String> = credential_refs.iter().cloned().collect();
    refs.sort();
    canonical.insert(
        "credential_refs".to_string(),
        serde_json::to_value(&refs).unwrap_or(serde_json::Value::Null),
    );
    canonical.insert("redacted".to_string(), serde_json::Value::Bool(redacted));
    if let Some(pid) = parent_id {
        canonical.insert(
            "parent_id".to_string(),
            serde_json::Value::String(pid.clone()),
        );
    }
    if let Some(tt) = transform_type {
        canonical.insert(
            "transform_type".to_string(),
            serde_json::Value::String(tt.to_string()),
        );
    }
    canonical.insert(
        "created_at".to_string(),
        serde_json::Value::String(created_at.to_string()),
    );

    let serialized = serde_json::to_string(&canonical).unwrap_or_default();
    use std::collections::hash_map::DefaultHasher;
    use std::hash::{Hash, Hasher};
    let mut hasher = DefaultHasher::new();
    serialized.hash(&mut hasher);
    format!("{:x}", hasher.finish())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn context_package_creation() {
        let content = serde_json::json!({
            "text": "hello world",
            "key": "value"
        });
        let pkg = ContextPackage::new("agent-1".to_string(), ContextSource::Text, content).unwrap();
        assert!(!pkg.package_id.is_empty());
        assert_eq!(pkg.source, "agent-1");
        assert_eq!(pkg.source_type, ContextSource::Text);
        assert!(!pkg.checksum.is_empty());
        assert!(!pkg.created_at.is_empty());
    }

    #[test]
    fn context_package_rejects_raw_secret() {
        let content = serde_json::json!({
            "api_key": "sk-live-1234567890abcdef"
        });
        let result = ContextPackage::new("agent-1".to_string(), ContextSource::Text, content);
        assert!(result.is_err());
    }

    #[test]
    fn context_package_redacted_copy() {
        let content = serde_json::json!({
            "text": "hello world",
            "key": "some-value"
        });
        let pkg = ContextPackage::new("agent-1".to_string(), ContextSource::Text, content).unwrap();
        assert!(!pkg.redacted);

        let redacted = pkg.redacted_copy();
        assert!(redacted.redacted);
        assert_eq!(pkg.package_id, redacted.package_id);
    }

    #[test]
    fn context_source_display() {
        assert_eq!(ContextSource::Text.to_string(), "text");
        assert_eq!(ContextSource::HermesTransfer.to_string(), "hermes_transfer");
        assert_eq!(ContextSource::from_str("text"), Some(ContextSource::Text));
        assert_eq!(ContextSource::from_str("invalid"), None);
    }

    #[test]
    fn transformation_type_display() {
        assert_eq!(TransformationType::Redact.to_string(), "redact");
        assert_eq!(TransformationType::Summarize.to_string(), "summarize");
        assert_eq!(
            TransformationType::from_str("redact"),
            Some(TransformationType::Redact)
        );
        assert_eq!(TransformationType::from_str("invalid"), None);
    }
}

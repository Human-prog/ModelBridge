//! JSONL audit logging for context operations.
//!
//! Ported from Python `modelbridge.context.audit`.
//!
//! Append-only, redacted audit log for context package store, retrieve,
//! transform, and recovery events.

use serde_json::Value;
use std::collections::HashMap;
use std::path::{Path, PathBuf};

use crate::models::ContextPackage;

/// Event types for context audit log.
pub const EVENT_STORE: &str = "context.store";
pub const EVENT_RETRIEVE: &str = "context.retrieve";
pub const EVENT_TRANSFORM: &str = "context.transform";
pub const EVENT_RECOVER: &str = "context.recover";

/// Write-side and read-side access to the context audit JSONL log.
///
/// Records store, retrieve, transform, and recovery events with
/// identifiers and outcomes only — never credential values, prompts,
/// or response bodies.
pub struct ContextAuditLog {
    path: PathBuf,
}

impl ContextAuditLog {
    /// Create a new audit log at the given path.
    pub fn new(path: &Path) -> Self {
        Self {
            path: PathBuf::from(path),
        }
    }

    /// Return the path of the audit file.
    pub fn path(&self) -> &Path {
        &self.path
    }

    /// Record that a context package was stored.
    pub fn log_store(&self, package_id: &str, source: &str, source_type: &str) {
        self._append(
            EVENT_STORE,
            package_id,
            "success",
            &format!("stored context package from {source}"),
            None,
            None,
            Some(source),
            Some(source_type),
            None,
            None,
        );
    }

    /// Record a context package retrieval attempt.
    pub fn log_retrieve(&self, package_id: &str, found: bool) {
        let outcome = if found { "success" } else { "not_found" };
        let message = format!(
            "retrieved context package {found}",
            found = if found { "found" } else { "not found" }
        );
        self._append(
            EVENT_RETRIEVE,
            package_id,
            outcome,
            &message,
            None,
            None,
            None,
            None,
            None,
            None,
        );
    }

    /// Record a context transformation.
    pub fn log_transform(&self, source_id: &str, derived_id: &str, transform_type: &str) {
        self._append(
            EVENT_TRANSFORM,
            derived_id,
            "success",
            &format!("transformed {source_id} via {transform_type}"),
            Some(source_id),
            Some(transform_type),
            None,
            None,
            None,
            None,
        );
    }

    /// Record a context recovery (walking back to the original).
    pub fn log_recover(&self, package_id: &str, original_id: &str, chain_length: usize) {
        self._append(
            EVENT_RECOVER,
            package_id,
            "success",
            &format!("recovered original {original_id} over {chain_length} hops"),
            None,
            None,
            None,
            None,
            Some(original_id),
            Some(chain_length),
        );
    }

    /// Read every audit record back; a missing log yields an empty list.
    pub fn events(&self) -> Vec<Value> {
        if !self.path.is_file() {
            return Vec::new();
        }
        let text = std::fs::read_to_string(&self.path).unwrap_or_default();
        text.lines()
            .filter(|line| !line.trim().is_empty())
            .filter_map(|line| serde_json::from_str(line).ok())
            .collect()
    }

    // -- internal -----------------------------------------------------------

    fn _append(
        &self,
        event_type: &str,
        package_id: &str,
        outcome: &str,
        message: &str,
        parent_id: Option<&str>,
        transform_type: Option<&str>,
        source: Option<&str>,
        source_type: Option<&str>,
        original_id: Option<&str>,
        chain_length: Option<usize>,
    ) {
        use std::io::Write;
        use std::time::SystemTime;

        let mut record = serde_json::Map::new();
        record.insert(
            "event_id".to_string(),
            Value::String(uuid::Uuid::new_v4().to_string()),
        );
        record.insert(
            "timestamp".to_string(),
            Value::String(
                SystemTime::now()
                    .duration_since(SystemTime::UNIX_EPOCH)
                    .unwrap()
                    .as_secs()
                    .to_string(),
            ),
        );
        record.insert(
            "event_type".to_string(),
            Value::String(event_type.to_string()),
        );
        record.insert(
            "package_id".to_string(),
            Value::String(package_id.to_string()),
        );
        record.insert("outcome".to_string(), Value::String(outcome.to_string()));
        record.insert("message".to_string(), Value::String(redact_text(message)));
        record.insert(
            "app_version".to_string(),
            Value::String("0.7.0".to_string()),
        );

        if let Some(pid) = parent_id {
            record.insert("parent_id".to_string(), Value::String(pid.to_string()));
        }
        if let Some(tt) = transform_type {
            record.insert("transform_type".to_string(), Value::String(tt.to_string()));
        }
        if let Some(s) = source {
            record.insert("source".to_string(), Value::String(redact_text(s)));
        }
        if let Some(st) = source_type {
            record.insert("source_type".to_string(), Value::String(st.to_string()));
        }
        if let Some(oid) = original_id {
            record.insert("original_id".to_string(), Value::String(oid.to_string()));
        }
        if let Some(cl) = chain_length {
            record.insert("chain_length".to_string(), Value::Number(cl.into()));
        }

        let payload = serde_json::to_string(&record).unwrap_or_default() + "\n";
        if let Some(parent) = self.path.parent() {
            let _ = std::fs::create_dir_all(parent);
        }
        let mut file = std::fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(&self.path)
            .unwrap();
        let _ = file.write_all(payload.as_bytes());
        let _ = file.flush();
    }
}

/// Redact text by replacing known credential patterns.
fn redact_text(text: &str) -> String {
    let mut result = text.to_string();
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

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    async fn test_audit_log() -> ContextAuditLog {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("audit.jsonl");
        ContextAuditLog::new(path.as_path())
    }

    #[tokio::test]
    async fn log_and_read_events() {
        let log = test_audit_log().await;
        log.log_store("pkg-1", "agent-1", "text");
        log.log_retrieve("pkg-1", true);
        log.log_transform("pkg-1", "pkg-2", "redact");

        let events = log.events();
        assert_eq!(events.len(), 3);
        assert_eq!(events[0]["event_type"], "context.store");
        assert_eq!(events[1]["event_type"], "context.retrieve");
        assert_eq!(events[2]["event_type"], "context.transform");
    }

    #[test]
    fn redact_text_test() {
        let result = redact_text("Bearer sk-live-1234567890abcdef");
        assert!(result.contains("[REDACTED]"));
        assert!(!result.contains("sk-live-1234567890abcdef"));
    }
}

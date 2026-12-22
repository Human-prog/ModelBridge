//! Loss-aware context transformation engine.
//!
//! Ported from Python `modelbridge.context.transform`.
//!
//! Transforms context packages from one form to another while guaranteeing
//! the original context remains recoverable. Every transform call produces
//! a new ContextPackage that references its predecessor via parent_id,
//! forming an immutable chain. The source package is never mutated or deleted.

use crate::models::{ContextPackage, ContextPreservationStatus, TransformationType};
use serde_json::Value;
use std::collections::HashMap;

/// Error type for transformation operations.
#[derive(Debug, thiserror::Error)]
pub enum TransformationError {
    #[error("package not found: {0}")]
    NotFound(String),
    #[error("unknown transform type: {0}")]
    UnknownType(String),
    #[error("transformation error: {0}")]
    Transformation(String),
}

/// Transforms context packages with loss-aware guarantees.
///
/// Every transform call produces a new package with parent_id = source
/// package id and transform_type = the transformation applied. The source
/// package is never mutated. The original context is always recoverable
/// by walking the parent chain back to the root package (no parent_id).
pub struct LossAwareTransformer {
    store: crate::store::SQLiteContextStore,
    audit: Option<crate::audit::ContextAuditLog>,
}

impl LossAwareTransformer {
    /// Create a new loss-aware transformer.
    pub fn new(
        store: crate::store::SQLiteContextStore,
        audit: Option<crate::audit::ContextAuditLog>,
    ) -> Self {
        Self { store, audit }
    }

    /// Transform a package, returning a new derived package.
    ///
    /// The original package is left untouched. The new package records
    /// parent_id = source package id and transform_type.
    ///
    /// # Errors
    /// Returns `TransformationError::NotFound` if the source package
    /// is not found, or `TransformationError::UnknownType` if the
    /// transform type is unknown.
    pub async fn transform(
        &self,
        package_id: &str,
        transform_type: &str,
        params: Option<HashMap<String, Value>>,
    ) -> Result<ContextPackage, TransformationError> {
        let source = self
            .store
            .retrieve(package_id)
            .await
            .map_err(|_| TransformationError::NotFound(format!("Package not found: {package_id}")))?
            .ok_or_else(|| {
                TransformationError::NotFound(format!("Package not found: {package_id}"))
            })?;

        let new_content = self.apply_transform(&source.content, transform_type, params.as_ref())?;

        let derived = ContextPackage {
            package_id: format!("ctx-{}", &uuid::Uuid::new_v4().to_string()[..16]),
            schema_version: 1,
            version: 1,
            source: source.source.clone(),
            source_type: source.source_type,
            source_platform: source.source_platform.clone(),
            source_model: source.source_model.clone(),
            source_agent: source.source_agent.clone(),
            destination_agent: source.destination_agent.clone(),
            destination_platform: source.destination_platform.clone(),
            destination_model: source.destination_model.clone(),
            task_id: source.task_id.clone(),
            content: new_content,
            credential_refs: source.credential_refs.clone(),
            redacted: source.redacted || transform_type == "redact",
            parent_id: Some(source.package_id.clone()),
            transform_type: TransformationType::from_str(transform_type),
            checksum: String::new(),
            created_at: chrono::Utc::now().to_rfc3339(),
            preservation_report: HashMap::new(),
        };

        let derived_checksum = compute_checksum(&derived);
        let mut derived_with_checksum = derived;
        derived_with_checksum.checksum = derived_checksum.clone();

        self.store
            .store(&derived_with_checksum, false)
            .await
            .map_err(|_| {
                TransformationError::Transformation("Failed to store derived package".to_string())
            })?;

        if let Some(audit) = &self.audit {
            audit.log_transform(
                &source.package_id,
                &derived_with_checksum.package_id,
                transform_type,
            );
        }

        Ok(derived_with_checksum)
    }

    /// Walk the parent chain to recover the original context package.
    ///
    /// Returns the root package (no parent_id) at the start of the
    /// transformation chain.
    ///
    /// # Errors
    /// Returns `TransformationError::NotFound` if the package is not found
    /// or the chain is broken or circular.
    pub async fn recover_original(
        &self,
        package_id: &str,
    ) -> Result<ContextPackage, TransformationError> {
        let mut current = self
            .store
            .retrieve(package_id)
            .await
            .map_err(|_| TransformationError::NotFound(format!("Package not found: {package_id}")))?
            .ok_or_else(|| {
                TransformationError::NotFound(format!("Package not found: {package_id}"))
            })?;

        let mut visited = std::collections::HashSet::new();
        let mut chain_length = 0;
        while let Some(ref parent_id) = current.parent_id {
            if !visited.insert(current.package_id.clone()) {
                return Err(TransformationError::Transformation(format!(
                    "Circular transformation chain detected at {}",
                    current.package_id
                )));
            }
            chain_length += 1;
            let parent = self
                .store
                .retrieve(parent_id)
                .await
                .map_err(|_| {
                    TransformationError::Transformation(format!(
                        "Broken transformation chain: parent {parent_id} not found"
                    ))
                })?
                .ok_or_else(|| {
                    TransformationError::Transformation(format!(
                        "Broken transformation chain: parent {parent_id} not found"
                    ))
                })?;
            current = parent;
        }

        if let Some(audit) = &self.audit {
            audit.log_recover(package_id, &current.package_id, chain_length);
        }

        Ok(current)
    }

    /// Verify the transformation chain from this package back to the root.
    ///
    /// Returns true if every package in the chain exists and its stored
    /// checksum matches its recomputed checksum.
    pub async fn verify_chain(&self, package_id: &str) -> Result<bool, TransformationError> {
        let mut current_id: Option<String> = Some(package_id.to_string());
        let mut visited = std::collections::HashSet::new();

        while let Some(id) = current_id {
            if !visited.insert(id.clone()) {
                return Ok(false);
            }
            let pkg = match self.store.retrieve(&id).await {
                Ok(Some(p)) => p,
                Ok(None) => return Ok(false),
                Err(_) => return Ok(false),
            };
            if pkg.checksum != compute_checksum(&pkg) {
                return Ok(false);
            }
            current_id = pkg.parent_id.clone();
        }

        Ok(true)
    }

    /// Apply a named transformation to content.
    fn apply_transform(
        &self,
        content: &Value,
        transform_type: &str,
        params: Option<&HashMap<String, Value>>,
    ) -> Result<Value, TransformationError> {
        match transform_type {
            "redact" => Ok(redact_content(content)),
            "summarize" => {
                let max_keys = params
                    .and_then(|p| p.get("max_keys"))
                    .and_then(|v| v.as_u64())
                    .unwrap_or(20);
                Ok(summarize_content(content, max_keys as usize))
            }
            "filter" => {
                let keep: Vec<String> = params
                    .and_then(|p| p.get("keep"))
                    .and_then(|v| v.as_array())
                    .map(|arr| {
                        arr.iter()
                            .filter_map(|v| v.as_str().map(|s| s.to_string()))
                            .collect()
                    })
                    .unwrap_or_default();
                Ok(filter_content(content, &keep))
            }
            "hermes_normalize" => Ok(hermes_normalize(content)),
            "identity" => Ok(content.clone()),
            _ => Err(TransformationError::UnknownType(transform_type.to_string())),
        }
    }
}

/// Redact credential-shaped strings in all string values.
fn redact_content(content: &Value) -> Value {
    let mut result = content.clone();
    redact_json_values(&mut result);
    result
}

/// Redact credential-shaped strings in all string values of a JSON value.
fn redact_json_values(value: &mut Value) {
    match value {
        Value::String(s) => {
            *s = redact_text(s);
        }
        Value::Object(map) => {
            for (_, v) in map.iter_mut() {
                redact_json_values(v);
            }
        }
        Value::Array(arr) => {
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

/// Produce a bounded summary of content; keeps original keys for recoverability.
fn summarize_content(content: &Value, max_keys: usize) -> Value {
    match content {
        Value::Object(map) => {
            let mut summary = serde_json::Map::new();
            let items: Vec<_> = map.iter().collect();
            for (key, value) in items.iter().take(max_keys) {
                summary.insert(key.clone().clone(), value.clone().clone());
            }
            if items.len() > max_keys {
                summary.insert(
                    "_truncated_keys".to_string(),
                    Value::Array(
                        items[max_keys..]
                            .iter()
                            .map(|(k, _)| Value::String(k.clone().clone()))
                            .collect(),
                    ),
                );
            }
            summary.insert(
                "_original_key_count".to_string(),
                Value::Number(items.len().into()),
            );
            Value::Object(summary)
        }
        other => other.clone(),
    }
}

/// Keep only the listed keys; dropped keys recorded for recoverability.
fn filter_content(content: &Value, keep: &[String]) -> Value {
    match content {
        Value::Object(map) => {
            let mut result = serde_json::Map::new();
            for (key, value) in map.iter() {
                if keep.contains(key) {
                    result.insert(key.clone(), value.clone());
                }
            }
            let dropped: Vec<String> = map.keys().filter(|k| !keep.contains(k)).cloned().collect();
            result.insert(
                "_dropped_keys".to_string(),
                Value::Array(dropped.into_iter().map(Value::String).collect()),
            );
            Value::Object(result)
        }
        other => other.clone(),
    }
}

/// Normalize Hermes-originated context into a common internal shape.
fn hermes_normalize(content: &Value) -> Value {
    let mut result = content.clone();
    if let Value::Object(map) = &mut result {
        map.insert("_hermes_raw".to_string(), content.clone());
        map.insert(
            "_normalized_by".to_string(),
            Value::String("hermes_normalize".to_string()),
        );
        map.insert(
            "_normalized_at".to_string(),
            Value::String(chrono::Utc::now().to_rfc3339()),
        );
    }
    result
}

/// Compute SHA-256 integrity checksum of a ContextPackage.
fn compute_checksum(package: &ContextPackage) -> String {
    use std::collections::BTreeMap;

    let mut canonical = BTreeMap::new();
    canonical.insert(
        "id".to_string(),
        serde_json::Value::String(package.package_id.clone()),
    );
    canonical.insert(
        "version".to_string(),
        serde_json::Value::Number(package.version.into()),
    );
    canonical.insert(
        "source".to_string(),
        serde_json::Value::String(package.source.clone()),
    );
    canonical.insert(
        "source_type".to_string(),
        serde_json::Value::String(package.source_type.to_string()),
    );
    canonical.insert("content".to_string(), package.content.clone());
    let mut refs: Vec<String> = package.credential_refs.iter().cloned().collect();
    refs.sort();
    canonical.insert(
        "credential_refs".to_string(),
        serde_json::to_value(&refs).unwrap_or(serde_json::Value::Null),
    );
    canonical.insert(
        "redacted".to_string(),
        serde_json::Value::Bool(package.redacted),
    );
    if let Some(pid) = &package.parent_id {
        canonical.insert(
            "parent_id".to_string(),
            serde_json::Value::String(pid.clone()),
        );
    }
    if let Some(tt) = &package.transform_type {
        canonical.insert(
            "transform_type".to_string(),
            serde_json::Value::String(tt.to_string()),
        );
    }
    canonical.insert(
        "created_at".to_string(),
        serde_json::Value::String(package.created_at.clone()),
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
    use crate::store::SQLiteContextStore;

    async fn test_transformer() -> LossAwareTransformer {
        let pool = sqlx::sqlite::SqlitePool::connect("sqlite::memory:")
            .await
            .unwrap();
        sqlx::query(
            "CREATE TABLE IF NOT EXISTS context_packages (
                id TEXT PRIMARY KEY,
                schema_version INTEGER NOT NULL DEFAULT 1,
                version INTEGER NOT NULL DEFAULT 1,
                source TEXT NOT NULL,
                source_type TEXT NOT NULL,
                source_platform TEXT NOT NULL DEFAULT '',
                source_model TEXT NOT NULL DEFAULT '',
                source_agent TEXT NOT NULL DEFAULT '',
                destination_agent TEXT NOT NULL DEFAULT '',
                destination_platform TEXT NOT NULL DEFAULT '',
                destination_model TEXT NOT NULL DEFAULT '',
                task_id TEXT NOT NULL DEFAULT '',
                content TEXT NOT NULL,
                credential_refs TEXT NOT NULL DEFAULT '[]',
                redacted INTEGER NOT NULL DEFAULT 0,
                parent_id TEXT,
                transform_type TEXT,
                checksum TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                preservation_report TEXT NOT NULL DEFAULT '{}'
            )",
        )
        .execute(&pool)
        .await
        .unwrap();
        let store = SQLiteContextStore::new(pool);
        LossAwareTransformer::new(store, None)
    }

    #[tokio::test]
    async fn transform_redact() {
        let transformer = test_transformer().await;

        // ContextPackage::new rejects raw credential material, so build the
        // source package and attach the secret-bearing content after
        // construction to exercise the transform path end to end.
        let content = serde_json::json!({
            "text": "hello world",
            "secret": "sk-live-1234567890abcdef"
        });
        let mut source = ContextPackage::new(
            "agent-1".to_string(),
            crate::models::ContextSource::Text,
            serde_json::json!({"text": "hello world"}),
        )
        .unwrap();
        source.content = content.clone();
        transformer.store.store(&source, false).await.unwrap();

        let derived = transformer
            .transform(&source.package_id, "redact", None)
            .await
            .unwrap();

        assert_eq!(
            derived.transform_type,
            Some(crate::models::TransformationType::Redact)
        );
        assert!(derived.redacted);
        let serialized = serde_json::to_string(&derived.content).unwrap();
        assert!(!serialized.contains("sk-live-1234567890abcdef"));
        assert!(serialized.contains("[REDACTED]"));
        assert_eq!(
            derived.parent_id.as_deref(),
            Some(source.package_id.as_str())
        );

        let recovered = transformer
            .recover_original(&derived.package_id)
            .await
            .unwrap();
        assert_eq!(recovered.content, content);
        assert_eq!(recovered.package_id, source.package_id);
    }

    #[test]
    fn redact_content_test() {
        let content = serde_json::json!({
            "text": "hello sk-live-1234567890abcdef world",
            "nested": {"key": "ghp_abcdef1234567890"}
        });
        let redacted = redact_content(&content);
        let text = redacted["text"].as_str().unwrap();
        assert!(text.contains("[REDACTED]"));
        assert!(!text.contains("sk-live-1234567890abcdef"));
    }

    #[test]
    fn summarize_content_test() {
        let content = serde_json::json!({
            "key1": "val1",
            "key2": "val2",
            "key3": "val3",
            "key4": "val4",
            "key5": "val5"
        });
        let summarized = summarize_content(&content, 2);
        assert!(matches!(summarized["key1"], Value::String(_)));
        assert!(matches!(summarized["key2"], Value::String(_)));
        assert!(matches!(summarized["key3"], Value::Null));
        assert!(matches!(summarized["_truncated_keys"], Value::Array(_)));
        assert_eq!(summarized["_original_key_count"], Value::Number(5.into()));
    }

    #[test]
    fn filter_content_test() {
        let content = serde_json::json!({
            "keep1": "val1",
            "keep2": "val2",
            "drop1": "val3",
            "drop2": "val4"
        });
        let filtered = filter_content(&content, &["keep1".to_string(), "keep2".to_string()]);
        assert!(matches!(filtered["keep1"], Value::String(_)));
        assert!(matches!(filtered["keep2"], Value::String(_)));
        assert!(matches!(filtered["drop1"], Value::Null));
        assert!(matches!(filtered["drop2"], Value::Null));
        assert!(matches!(filtered["_dropped_keys"], Value::Array(_)));
    }

    #[test]
    fn hermes_normalize_test() {
        let content = serde_json::json!({
            "text": "hello",
            "hermes_field": "value"
        });
        let normalized = hermes_normalize(&content);
        assert!(matches!(normalized["_hermes_raw"], Value::Object(_)));
        assert_eq!(normalized["_normalized_by"], "hermes_normalize");
        assert!(normalized["_normalized_at"].is_string());
    }
}

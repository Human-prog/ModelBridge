//! Context normalization.
//!
//! Ported from Python `modelbridge.context.normalization`.
//!
//! Converts supported source formats into the canonical representation.
//! Preserves source information and provenance.

use crate::models::ContextPackage;

/// Error type for normalization operations.
#[derive(Debug, thiserror::Error)]
pub enum NormalizationError {
    #[error("content must be a dict")]
    ContentMustBeDict,
    #[error("normalization error: {0}")]
    Normalization(String),
}

/// Normalizes incoming context into the canonical ContextPackage form.
pub struct ContextNormalizer;

impl ContextNormalizer {
    /// Create a new context normalizer.
    pub fn new() -> Self {
        Self
    }

    /// Return a normalized copy of the package.
    ///
    /// Currently a pass-through that ensures content keys are sorted and
    /// source_type is a valid ContextSource. Extended per source adapter.
    ///
    /// # Errors
    /// Returns `NormalizationError` if content is not a dict.
    pub fn normalize(
        &self,
        package: &ContextPackage,
    ) -> Result<ContextPackage, NormalizationError> {
        if !package.content.is_object() {
            return Err(NormalizationError::ContentMustBeDict);
        }

        // Canonicalize: sort content keys for deterministic checksums
        let normalized_content = sort_json_object(&package.content);

        Ok(ContextPackage {
            package_id: package.package_id.clone(),
            schema_version: package.schema_version,
            version: package.version,
            source: package.source.clone(),
            source_type: package.source_type,
            source_platform: package.source_platform.clone(),
            source_model: package.source_model.clone(),
            source_agent: package.source_agent.clone(),
            destination_agent: package.destination_agent.clone(),
            destination_platform: package.destination_platform.clone(),
            destination_model: package.destination_model.clone(),
            task_id: package.task_id.clone(),
            content: normalized_content,
            credential_refs: package.credential_refs.clone(),
            redacted: package.redacted,
            parent_id: package.parent_id.clone(),
            transform_type: package.transform_type,
            checksum: package.checksum.clone(),
            created_at: package.created_at.clone(),
            preservation_report: package.preservation_report.clone(),
        })
    }
}

impl Default for ContextNormalizer {
    fn default() -> Self {
        Self::new()
    }
}

/// Sort the keys of a JSON object recursively for deterministic serialization.
fn sort_json_object(value: &serde_json::Value) -> serde_json::Value {
    match value {
        serde_json::Value::Object(map) => {
            let mut sorted: serde_json::Map<String, serde_json::Value> = serde_json::Map::new();
            let mut keys: Vec<_> = map.keys().collect();
            keys.sort();
            for key in keys {
                if let Some(v) = map.get(key) {
                    sorted.insert(key.clone(), sort_json_object(v));
                }
            }
            serde_json::Value::Object(sorted)
        }
        serde_json::Value::Array(arr) => {
            serde_json::Value::Array(arr.iter().map(sort_json_object).collect())
        }
        other => other.clone(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn normalize_valid() {
        let normalizer = ContextNormalizer::new();
        let mut content = serde_json::json!({
            "z_key": "last",
            "a_key": "first",
            "m_key": {"nested_z": 1, "nested_a": 2}
        });
        let pkg = ContextPackage::new(
            "agent-1".to_string(),
            crate::models::ContextSource::Text,
            content,
        )
        .unwrap();

        let normalized = normalizer.normalize(&pkg).unwrap();
        // Keys should be sorted
        let content_obj = normalized.content.as_object().unwrap();
        let keys: Vec<_> = content_obj.keys().collect();
        assert_eq!(keys, vec!["a_key", "m_key", "z_key"]);
        // Nested keys should also be sorted
        let nested = content_obj.get("m_key").unwrap().as_object().unwrap();
        let nested_keys: Vec<_> = nested.keys().collect();
        assert_eq!(nested_keys, vec!["nested_a", "nested_z"]);
    }

    #[test]
    fn normalize_non_dict_content() {
        let normalizer = ContextNormalizer::new();
        let content = serde_json::json!([1, 2, 3]);
        let result = ContextPackage::new(
            "agent-1".to_string(),
            crate::models::ContextSource::Text,
            content,
        );
        assert!(result.is_err());
        assert_eq!(result.unwrap_err(), "content must be a JSON object");
    }
}

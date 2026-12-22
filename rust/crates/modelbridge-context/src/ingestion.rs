//! Context ingestion.
//!
//! Ported from Python `modelbridge.context.ingestion`.
//!
//! Validates and wraps incoming context payloads into canonical
//! ContextPackage instances.

use serde_json::Value;
use std::collections::HashSet;

use crate::models::{ContextPackage, ContextSource};

/// Error type for context ingestion operations.
#[derive(Debug, thiserror::Error)]
pub enum ContextIngestionError {
    #[error("source is required")]
    SourceRequired,
    #[error("source_type is required")]
    SourceTypeRequired,
    #[error("content must be a dict")]
    ContentMustBeDict,
    #[error("unknown source type: {0}")]
    UnknownSourceType(String),
    #[error("validation error: {0}")]
    Validation(String),
}

/// Validates and wraps incoming context payloads.
pub struct ContextIngester;

impl ContextIngester {
    /// Create a new context ingester.
    pub fn new() -> Self {
        Self
    }

    /// Validate and create a canonical ContextPackage from raw input.
    ///
    /// # Errors
    /// Returns `ContextIngestionError` if source, source_type, or content
    /// is invalid, or if the source_type is unknown.
    pub fn ingest(
        &self,
        source: &str,
        source_type: &str,
        content: Value,
        source_platform: Option<&str>,
        source_model: Option<&str>,
        source_agent: Option<&str>,
        credential_refs: Option<HashSet<String>>,
    ) -> Result<ContextPackage, ContextIngestionError> {
        if source.trim().is_empty() {
            return Err(ContextIngestionError::SourceRequired);
        }
        if source_type.trim().is_empty() {
            return Err(ContextIngestionError::SourceTypeRequired);
        }
        if !content.is_object() {
            return Err(ContextIngestionError::ContentMustBeDict);
        }

        let src = ContextSource::from_str(source_type)
            .ok_or_else(|| ContextIngestionError::UnknownSourceType(source_type.to_string()))?;

        let mut pkg = ContextPackage::new(source.to_string(), src, content)
            .map_err(|e| ContextIngestionError::Validation(e))?;

        if let Some(platform) = source_platform {
            pkg.source_platform = platform.to_string();
        }
        if let Some(model) = source_model {
            pkg.source_model = model.to_string();
        }
        if let Some(agent) = source_agent {
            pkg.source_agent = agent.to_string();
        }
        if let Some(refs) = credential_refs {
            pkg.credential_refs = refs;
        }

        Ok(pkg)
    }
}

impl Default for ContextIngester {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ingest_valid() {
        let ingester = ContextIngester::new();
        let content = serde_json::json!({"text": "hello"});
        let pkg = ingester
            .ingest(
                "agent-1",
                "text",
                content,
                Some("opencode"),
                Some("model-1"),
                Some("agent-1"),
                None,
            )
            .unwrap();
        assert_eq!(pkg.source, "agent-1");
        assert_eq!(pkg.source_type, ContextSource::Text);
        assert_eq!(pkg.source_platform, "opencode");
        assert_eq!(pkg.source_model, "model-1");
        assert_eq!(pkg.source_agent, "agent-1");
    }

    #[test]
    fn ingest_empty_source() {
        let ingester = ContextIngester::new();
        let content = serde_json::json!({"text": "hello"});
        let result = ingester.ingest("", "text", content, None, None, None, None);
        assert!(result.is_err());
        assert!(matches!(
            result.unwrap_err(),
            ContextIngestionError::SourceRequired
        ));
    }

    #[test]
    fn ingest_empty_source_type() {
        let ingester = ContextIngester::new();
        let content = serde_json::json!({"text": "hello"});
        let result = ingester.ingest("agent-1", "", content, None, None, None, None);
        assert!(result.is_err());
        assert!(matches!(
            result.unwrap_err(),
            ContextIngestionError::SourceTypeRequired
        ));
    }

    #[test]
    fn ingest_non_dict_content() {
        let ingester = ContextIngester::new();
        let content = serde_json::json!([1, 2, 3]);
        let result = ingester.ingest("agent-1", "text", content, None, None, None, None);
        assert!(result.is_err());
        assert!(matches!(
            result.unwrap_err(),
            ContextIngestionError::ContentMustBeDict
        ));
    }

    #[test]
    fn ingest_unknown_source_type() {
        let ingester = ContextIngester::new();
        let content = serde_json::json!({"text": "hello"});
        let result = ingester.ingest("agent-1", "unknown_type", content, None, None, None, None);
        assert!(result.is_err());
        assert!(matches!(
            result.unwrap_err(),
            ContextIngestionError::UnknownSourceType(_)
        ));
    }

    #[test]
    fn ingest_with_credential_refs() {
        let ingester = ContextIngester::new();
        let content = serde_json::json!({"text": "hello"});
        let mut refs = HashSet::new();
        refs.insert("cred-ref-1".to_string());
        let pkg = ingester
            .ingest("agent-1", "text", content, None, None, None, Some(refs))
            .unwrap();
        assert!(pkg.credential_refs.contains("cred-ref-1"));
    }
}

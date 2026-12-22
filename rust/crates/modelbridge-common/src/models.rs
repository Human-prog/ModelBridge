//! Shared domain models for ModelBridge.
//!
//! Types that are used across multiple crates are defined here to avoid
//! duplication.

use serde::{Deserialize, Serialize};

/// Project stage enum — shared between business and projects domains.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum ProjectStage {
    Planning,
    Active,
    OnHold,
    Completed,
    Cancelled,
}

impl std::fmt::Display for ProjectStage {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            ProjectStage::Planning => write!(f, "planning"),
            ProjectStage::Active => write!(f, "active"),
            ProjectStage::OnHold => write!(f, "on_hold"),
            ProjectStage::Completed => write!(f, "completed"),
            ProjectStage::Cancelled => write!(f, "cancelled"),
        }
    }
}

impl ProjectStage {
    /// Parse a string into a ProjectStage.
    pub fn from_str(stage: &str) -> Option<Self> {
        match stage {
            "planning" => Some(ProjectStage::Planning),
            "active" => Some(ProjectStage::Active),
            "on_hold" => Some(ProjectStage::OnHold),
            "completed" => Some(ProjectStage::Completed),
            "cancelled" => Some(ProjectStage::Cancelled),
            _ => None,
        }
    }
}

/// Redact text by replacing known credential patterns with [REDACTED].
pub fn redact_text(text: &str) -> String {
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

//! Project domain models.
//!
//! Ported from Python `modelbridge.persistence.services`.

use serde::{Deserialize, Serialize};
use uuid::Uuid;

/// Project stage enum.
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

/// Parse a string into a ProjectStage.
impl ProjectStage {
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

/// A project.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Project {
    pub id: String,
    pub name: String,
    pub stage: ProjectStage,
    pub created_at: String,
    pub updated_at: String,
}

impl Project {
    pub fn new(name: &str, stage: ProjectStage) -> Self {
        let now = chrono::Utc::now().to_rfc3339();
        Self {
            id: Uuid::new_v4().to_string(),
            name: name.to_string(),
            stage,
            created_at: now.clone(),
            updated_at: now,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn project_creation() {
        let project = Project::new("test-project", ProjectStage::Planning);
        assert_eq!(project.name, "test-project");
        assert_eq!(project.stage, ProjectStage::Planning);
        assert!(!project.id.is_empty());
    }

    #[test]
    fn project_stage_display() {
        assert_eq!(ProjectStage::Planning.to_string(), "planning");
        assert_eq!(ProjectStage::Active.to_string(), "active");
        assert_eq!(ProjectStage::Completed.to_string(), "completed");
    }

    #[test]
    fn project_stage_from_str() {
        assert_eq!(
            ProjectStage::from_str("planning"),
            Some(ProjectStage::Planning)
        );
        assert_eq!(ProjectStage::from_str("active"), Some(ProjectStage::Active));
        assert_eq!(ProjectStage::from_str("invalid"), None);
    }
}

//! Project domain models.
//!
//! Ported from Python `modelbridge.persistence.services`.

pub use modelbridge_common::ProjectStage;
use serde::{Deserialize, Serialize};
use uuid::Uuid;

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

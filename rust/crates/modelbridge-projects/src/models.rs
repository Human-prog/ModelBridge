//! Project database record types.
//!
//! Ported from Python `modelbridge.persistence.repositories.ProjectRepository`
//! record structure and `modelbridge.business.ProjectStage`.

use chrono::Utc;
use serde::{Deserialize, Serialize};
use sqlx::FromRow;
use uuid::Uuid;

/// Project lifecycle stages.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum ProjectStage {
    Plan,
    Design,
    Develop,
    Validate,
    Deploy,
    Operate,
    Grow,
}

impl std::fmt::Display for ProjectStage {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            ProjectStage::Plan => write!(f, "plan"),
            ProjectStage::Design => write!(f, "design"),
            ProjectStage::Develop => write!(f, "develop"),
            ProjectStage::Validate => write!(f, "validate"),
            ProjectStage::Deploy => write!(f, "deploy"),
            ProjectStage::Operate => write!(f, "operate"),
            ProjectStage::Grow => write!(f, "grow"),
        }
    }
}

impl ProjectStage {
    fn as_str(&self) -> &'static str {
        match self {
            ProjectStage::Plan => "plan",
            ProjectStage::Design => "design",
            ProjectStage::Develop => "develop",
            ProjectStage::Validate => "validate",
            ProjectStage::Deploy => "deploy",
            ProjectStage::Operate => "operate",
            ProjectStage::Grow => "grow",
        }
    }

    fn from_str(stage: &str) -> Option<Self> {
        match stage {
            "plan" => Some(ProjectStage::Plan),
            "design" => Some(ProjectStage::Design),
            "develop" => Some(ProjectStage::Develop),
            "validate" => Some(ProjectStage::Validate),
            "deploy" => Some(ProjectStage::Deploy),
            "operate" => Some(ProjectStage::Operate),
            "grow" => Some(ProjectStage::Grow),
            _ => None,
        }
    }
}

/// A project database record.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, FromRow)]
pub struct Project {
    pub id: String,
    pub name: String,
    pub business_id: String,
    pub tenant_id: String,
    pub workspace_id: String,
    pub stage: String,
    pub description: String,
    pub context_access_policy: String,
    pub status: String,
    pub created_at: String,
    pub updated_at: String,
}

impl Project {
    /// Create a new project record with validation.
    ///
    /// # Errors
    /// Returns a `String` error message if the name is blank.
    pub fn new(
        name: String,
        business_id: String,
        tenant_id: String,
        description: Option<String>,
    ) -> Result<Self, String> {
        if name.trim().is_empty() {
            return Err("Project name must not be blank".to_string());
        }

        let now = Utc::now().to_rfc3339();
        Ok(Self {
            id: Uuid::new_v4().to_string(),
            name: name.trim().to_string(),
            business_id,
            tenant_id,
            workspace_id: String::new(),
            stage: ProjectStage::Plan.as_str().to_string(),
            description: description.unwrap_or_default(),
            context_access_policy: String::new(),
            status: "active".to_string(),
            created_at: now.clone(),
            updated_at: now,
        })
    }

    /// Mark the project as updated (sets `updated_at` to now).
    pub fn touch_updated(&mut self) {
        self.updated_at = Utc::now().to_rfc3339();
    }

    /// Returns `true` if the project is active.
    pub fn is_active(&self) -> bool {
        self.status == "active"
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn project_creation() {
        let project = Project::new(
            "Website Redesign".to_string(),
            "business-1".to_string(),
            "tenant-1".to_string(),
            Some("Redesign the company website".to_string()),
        )
        .unwrap();
        assert!(!project.id.is_empty());
        assert_eq!(project.name, "Website Redesign");
        assert_eq!(project.business_id, "business-1");
        assert_eq!(project.tenant_id, "tenant-1");
        assert_eq!(project.stage, "plan");
        assert_eq!(project.status, "active");
        assert_eq!(project.description, "Redesign the company website");
    }

    #[test]
    fn project_blank_name_rejected() {
        let result = Project::new(
            "   ".to_string(),
            "business-1".to_string(),
            "tenant-1".to_string(),
            None,
        );
        assert!(result.is_err());
    }

    #[test]
    fn project_stage_display() {
        assert_eq!(ProjectStage::Plan.as_str(), "plan");
        assert_eq!(ProjectStage::Deploy.as_str(), "deploy");
        assert_eq!(format!("{}", ProjectStage::Grow), "grow");
        assert_eq!(ProjectStage::from_str("plan"), Some(ProjectStage::Plan));
        assert_eq!(ProjectStage::from_str("invalid"), None);
    }
}

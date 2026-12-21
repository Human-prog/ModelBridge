//! Business domain models.
//!
//! Ported from Python `modelbridge.business.models`.

use serde::{Deserialize, Serialize};
use uuid::Uuid;

/// Business status enum.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum BusinessStatus {
    Active,
    Suspended,
    Closed,
}

impl std::fmt::Display for BusinessStatus {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            BusinessStatus::Active => write!(f, "active"),
            BusinessStatus::Suspended => write!(f, "suspended"),
            BusinessStatus::Closed => write!(f, "closed"),
        }
    }
}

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

/// An organization.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Organization {
    pub id: String,
    pub name: String,
    pub status: BusinessStatus,
    pub created_at: String,
}

impl Organization {
    pub fn new(name: &str) -> Self {
        Self {
            id: Uuid::new_v4().to_string(),
            name: name.to_string(),
            status: BusinessStatus::Active,
            created_at: chrono::Utc::now().to_rfc3339(),
        }
    }
}

/// A business.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Business {
    pub id: String,
    pub organization_id: String,
    pub name: String,
    pub status: BusinessStatus,
    pub created_at: String,
    pub updated_at: String,
}

impl Business {
    pub fn new(organization_id: &str, name: &str) -> Self {
        let now = chrono::Utc::now().to_rfc3339();
        Self {
            id: Uuid::new_v4().to_string(),
            organization_id: organization_id.to_string(),
            name: name.to_string(),
            status: BusinessStatus::Active,
            created_at: now.clone(),
            updated_at: now,
        }
    }
}

/// A project.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Project {
    pub id: String,
    pub business_id: String,
    pub name: String,
    pub stage: ProjectStage,
    pub created_at: String,
    pub updated_at: String,
}

impl Project {
    pub fn new(business_id: &str, name: &str) -> Self {
        let now = chrono::Utc::now().to_rfc3339();
        Self {
            id: Uuid::new_v4().to_string(),
            business_id: business_id.to_string(),
            name: name.to_string(),
            stage: ProjectStage::Planning,
            created_at: now.clone(),
            updated_at: now,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn organization_creation() {
        let org = Organization::new("Test Org");
        assert_eq!(org.name, "Test Org");
        assert_eq!(org.status, BusinessStatus::Active);
        assert!(!org.id.is_empty());
    }

    #[test]
    fn business_creation() {
        let org = Organization::new("Test Org");
        let business = Business::new(&org.id, "Test Business");
        assert_eq!(business.name, "Test Business");
        assert_eq!(business.organization_id, org.id);
        assert_eq!(business.status, BusinessStatus::Active);
    }

    #[test]
    fn project_creation() {
        let org = Organization::new("Test Org");
        let business = Business::new(&org.id, "Test Business");
        let project = Project::new(&business.id, "Test Project");
        assert_eq!(project.name, "Test Project");
        assert_eq!(project.business_id, business.id);
        assert_eq!(project.stage, ProjectStage::Planning);
    }

    #[test]
    fn business_status_display() {
        assert_eq!(BusinessStatus::Active.to_string(), "active");
        assert_eq!(BusinessStatus::Suspended.to_string(), "suspended");
        assert_eq!(BusinessStatus::Closed.to_string(), "closed");
    }

    #[test]
    fn project_stage_display() {
        assert_eq!(ProjectStage::Planning.to_string(), "planning");
        assert_eq!(ProjectStage::Active.to_string(), "active");
        assert_eq!(ProjectStage::Completed.to_string(), "completed");
    }
}

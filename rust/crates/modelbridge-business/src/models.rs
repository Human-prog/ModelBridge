//! Business domain models — Account, Organization, Business, Project.
//!
//! Ported from Python `modelbridge.business`.

use chrono::Utc;
use serde::{Deserialize, Serialize};
use uuid::Uuid;

/// Business status values.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum BusinessStatus {
    Active,
    Archived,
}

impl std::fmt::Display for BusinessStatus {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            BusinessStatus::Active => write!(f, "active"),
            BusinessStatus::Archived => write!(f, "archived"),
        }
    }
}

impl BusinessStatus {
    pub fn as_str(&self) -> &'static str {
        match self {
            BusinessStatus::Active => "active",
            BusinessStatus::Archived => "archived",
        }
    }
}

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
    pub fn as_str(&self) -> &'static str {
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
}

/// Account entity — a user can have multiple organizations.
///
/// An account represents a user identity in the system.
/// Accounts can create, own, manage, or participate in multiple organizations.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Account {
    pub id: String,
    pub name: String,
    pub owner: String,
    pub created_at: String,
    pub updated_at: String,
    pub status: String,
}

impl Account {
    pub fn new(name: String, owner: String) -> Self {
        let now = Utc::now().to_rfc3339();
        Self {
            id: format!("account-{}", &Uuid::new_v4().to_string()[..12]),
            name,
            owner,
            created_at: now.clone(),
            updated_at: now,
            status: "active".to_string(),
        }
    }
}

/// Organization entity with business scoping.
///
/// An account can create, own, manage, or participate in multiple organizations.
/// Organizations represent ownership and membership boundaries.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Organization {
    pub id: String,
    pub name: String,
    pub owner: String,
    pub created_at: String,
    pub updated_at: String,
    pub status: String,
}

impl Organization {
    pub fn new(name: String, owner: String) -> Self {
        let now = Utc::now().to_rfc3339();
        Self {
            id: format!("org-{}", &Uuid::new_v4().to_string()[..12]),
            name,
            owner,
            created_at: now.clone(),
            updated_at: now,
            status: BusinessStatus::Active.as_str().to_string(),
        }
    }
}

/// Business entity within an organization.
///
/// A user may own multiple organizations and participate in organizations
/// owned by other users. Business workspaces represent operational environments.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Business {
    pub id: String,
    pub name: String,
    pub organization_id: String,
    pub instructions: String,
    pub created_at: String,
    pub updated_at: String,
    pub status: String,
}

impl Business {
    pub fn new(name: String, organization_id: String) -> Self {
        let now = Utc::now().to_rfc3339();
        Self {
            id: format!("business-{}", &Uuid::new_v4().to_string()[..12]),
            name,
            organization_id,
            instructions: String::new(),
            created_at: now.clone(),
            updated_at: now,
            status: BusinessStatus::Active.as_str().to_string(),
        }
    }

    /// Mark the business as updated (sets `updated_at` to now).
    pub fn touch_updated(&mut self) {
        self.updated_at = Utc::now().to_rfc3339();
    }
}

/// Project entity within a business.
///
/// Each project supports a configurable lifecycle (plan → design → develop →
/// validate → deploy → operate → grow).
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Project {
    pub id: String,
    pub name: String,
    pub business_id: String,
    pub workspace_id: String,
    pub stage: String,
    pub description: String,
    pub context_access_policy: String,
    pub created_at: String,
    pub updated_at: String,
    pub status: String,
}

impl Project {
    pub fn new(name: String, business_id: String) -> Self {
        let now = Utc::now().to_rfc3339();
        Self {
            id: format!("project-{}", &Uuid::new_v4().to_string()[..12]),
            name,
            business_id,
            workspace_id: String::new(),
            stage: ProjectStage::Plan.as_str().to_string(),
            description: String::new(),
            context_access_policy: String::new(),
            created_at: now.clone(),
            updated_at: now,
            status: BusinessStatus::Active.as_str().to_string(),
        }
    }

    /// Mark the project as updated (sets `updated_at` to now).
    pub fn touch_updated(&mut self) {
        self.updated_at = Utc::now().to_rfc3339();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn account_creation() {
        let account = Account::new("alice".to_string(), "user-1".to_string());
        assert!(!account.id.is_empty());
        assert_eq!(account.name, "alice");
        assert_eq!(account.owner, "user-1");
        assert_eq!(account.status, "active");
        assert!(!account.created_at.is_empty());
    }

    #[test]
    fn organization_creation() {
        let org = Organization::new("Acme Corp".to_string(), "user-1".to_string());
        assert!(!org.id.is_empty());
        assert_eq!(org.name, "Acme Corp");
        assert_eq!(org.owner, "user-1");
        assert_eq!(org.status, "active");
    }

    #[test]
    fn business_creation() {
        let org = Organization::new("Acme Corp".to_string(), "user-1".to_string());
        let org_id = org.id.clone();
        let business = Business::new("Engineering".to_string(), org.id);
        assert!(!business.id.is_empty());
        assert_eq!(business.name, "Engineering");
        assert_eq!(business.organization_id, org_id);
        assert_eq!(business.status, "active");
    }

    #[test]
    fn project_creation() {
        let org = Organization::new("Acme Corp".to_string(), "user-1".to_string());
        let business = Business::new("Engineering".to_string(), org.id.clone());
        let business_id = business.id.clone();
        let project = Project::new("Website Redesign".to_string(), business.id);
        assert!(!project.id.is_empty());
        assert_eq!(project.name, "Website Redesign");
        assert_eq!(project.business_id, business_id);
        assert_eq!(project.stage, "plan");
        assert_eq!(project.status, "active");
    }

    #[test]
    fn business_status_display() {
        assert_eq!(BusinessStatus::Active.as_str(), "active");
        assert_eq!(BusinessStatus::Archived.as_str(), "archived");
        assert_eq!(format!("{}", BusinessStatus::Active), "active");
        assert_eq!(format!("{}", BusinessStatus::Archived), "archived");
    }

    #[test]
    fn project_stage_display() {
        assert_eq!(ProjectStage::Plan.as_str(), "plan");
        assert_eq!(ProjectStage::Deploy.as_str(), "deploy");
        assert_eq!(format!("{}", ProjectStage::Grow), "grow");
    }
}

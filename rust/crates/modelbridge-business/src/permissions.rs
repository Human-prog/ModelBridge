//! Agent business/project permission checks.
//!
//! Ported from Python `modelbridge.business` agent permission functions.
//!
//! # Design
//!
//! - **Default deny**: if an agent has no permitted businesses/projects set,
//!   they have no access
//! - **Project access requires business access**: an agent must be permitted
//!   for the project's business to access the project

use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet};

/// Error type for agent permission operations.
#[derive(Debug, thiserror::Error)]
pub enum AgentBusinessPermissionError {
    #[error("agent '{agent_id}' is not permitted for business '{business_id}'")]
    AgentNotPermittedForBusiness {
        agent_id: String,
        business_id: String,
    },
    #[error("agent '{agent_id}' is not permitted for project '{project_id}'")]
    AgentNotPermittedForProject {
        agent_id: String,
        project_id: String,
    },
}

/// Marker trait for default-deny permission semantics.
///
/// Implementing types guarantee that access is denied unless explicitly
/// permitted — no implicit access is ever granted.
pub trait DefaultDeny {
    /// Returns `true` if the entity has any permissions at all.
    fn has_any_permissions(&self) -> bool;
}

/// Agent business/project permissions.
///
/// Format: {agent_id: {"permitted_businesses": Set<String>, "permitted_projects": Set<String>}}
/// Default: empty sets = no business access (mandatory: default deny)
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct AgentPermissions {
    /// agent_id → (permitted_businesses, permitted_projects)
    permissions: HashMap<String, AgentPermissionSet>,
}

/// Permission set for a single agent.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
struct AgentPermissionSet {
    permitted_businesses: HashSet<String>,
    permitted_projects: HashSet<String>,
}

impl DefaultDeny for AgentPermissions {
    fn has_any_permissions(&self) -> bool {
        self.permissions
            .values()
            .any(|ps| !ps.permitted_businesses.is_empty() || !ps.permitted_projects.is_empty())
    }
}

impl AgentPermissions {
    /// Create a new empty agent permissions store.
    pub fn new() -> Self {
        Self {
            permissions: HashMap::new(),
        }
    }

    /// Grant an agent access to a business.
    pub fn permit_business(&mut self, agent_id: &str, business_id: &str) {
        self.permissions
            .entry(agent_id.to_string())
            .or_default()
            .permitted_businesses
            .insert(business_id.to_string());
    }

    /// Grant an agent access to a project.
    pub fn permit_project(&mut self, agent_id: &str, project_id: &str) {
        self.permissions
            .entry(agent_id.to_string())
            .or_default()
            .permitted_projects
            .insert(project_id.to_string());
    }

    /// Revoke an agent's access to a business.
    pub fn revoke_business(&mut self, agent_id: &str, business_id: &str) {
        if let Some(ps) = self.permissions.get_mut(agent_id) {
            ps.permitted_businesses.remove(business_id);
        }
    }

    /// Revoke an agent's access to a project.
    pub fn revoke_project(&mut self, agent_id: &str, project_id: &str) {
        if let Some(ps) = self.permissions.get_mut(agent_id) {
            ps.permitted_projects.remove(project_id);
        }
    }

    /// Check if an agent is permitted to access a business.
    ///
    /// Default deny: if the agent has no permitted businesses set, they have no access.
    pub fn is_agent_permitted_for_business(&self, agent_id: &str, business_id: &str) -> bool {
        let permissions = self.permissions.get(agent_id);
        let permitted_businesses = match permissions {
            Some(ps) => &ps.permitted_businesses,
            None => &HashSet::new(),
        };
        // Default deny: if agent has no permitted businesses specified, they have no access
        if permitted_businesses.is_empty() {
            return false;
        }
        permitted_businesses.contains(business_id)
    }

    /// Check if an agent is permitted to access a project.
    ///
    /// The agent must also be permitted for the project's business.
    pub fn is_agent_permitted_for_project(
        &self,
        agent_id: &str,
        project_id: &str,
        business_id: &str,
    ) -> bool {
        // First check business access
        if !self.is_agent_permitted_for_business(agent_id, business_id) {
            return false;
        }
        // Then check project access
        let permissions = self.permissions.get(agent_id);
        let permitted_projects = match permissions {
            Some(ps) => &ps.permitted_projects,
            None => &HashSet::new(),
        };
        // Default deny: if agent has no permitted projects specified, they have no access
        if permitted_projects.is_empty() {
            return false;
        }
        permitted_projects.contains(project_id)
    }

    /// Get all permitted business IDs for an agent.
    pub fn permitted_businesses(&self, agent_id: &str) -> Vec<String> {
        self.permissions
            .get(agent_id)
            .map(|ps| ps.permitted_businesses.iter().cloned().collect())
            .unwrap_or_default()
    }

    /// Get all permitted project IDs for an agent.
    pub fn permitted_projects(&self, agent_id: &str) -> Vec<String> {
        self.permissions
            .get(agent_id)
            .map(|ps| ps.permitted_projects.iter().cloned().collect())
            .unwrap_or_default()
    }

    /// Remove all permissions for an agent.
    pub fn clear_agent_permissions(&mut self, agent_id: &str) {
        self.permissions.remove(agent_id);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn default_deny_no_permissions() {
        let perms = AgentPermissions::new();
        assert!(!perms.is_agent_permitted_for_business("agent-1", "biz-1"));
        assert!(!perms.is_agent_permitted_for_project("agent-1", "proj-1", "biz-1"));
    }

    #[test]
    fn permit_business_grants_access() {
        let mut perms = AgentPermissions::new();
        perms.permit_business("agent-1", "biz-1");
        assert!(perms.is_agent_permitted_for_business("agent-1", "biz-1"));
        assert!(!perms.is_agent_permitted_for_business("agent-1", "biz-2"));
        // Other agents still have no access
        assert!(!perms.is_agent_permitted_for_business("agent-2", "biz-1"));
    }

    #[test]
    fn permit_project_requires_business_access() {
        let mut perms = AgentPermissions::new();
        perms.permit_business("agent-1", "biz-1");
        perms.permit_project("agent-1", "proj-1");

        // Project access requires business access
        assert!(perms.is_agent_permitted_for_project("agent-1", "proj-1", "biz-1"));
        // Wrong business → denied even if project is permitted
        assert!(!perms.is_agent_permitted_for_project("agent-1", "proj-1", "biz-2"));
    }

    #[test]
    fn permit_project_without_business_is_denied() {
        let mut perms = AgentPermissions::new();
        perms.permit_project("agent-1", "proj-1");
        // No business access → project access denied
        assert!(!perms.is_agent_permitted_for_project("agent-1", "proj-1", "biz-1"));
    }

    #[test]
    fn revoke_business_denies_access() {
        let mut perms = AgentPermissions::new();
        perms.permit_business("agent-1", "biz-1");
        assert!(perms.is_agent_permitted_for_business("agent-1", "biz-1"));
        perms.revoke_business("agent-1", "biz-1");
        assert!(!perms.is_agent_permitted_for_business("agent-1", "biz-1"));
    }

    #[test]
    fn empty_permitted_sets_mean_deny() {
        let mut perms = AgentPermissions::new();
        perms.permit_business("agent-1", "biz-1");
        perms.revoke_business("agent-1", "biz-1");
        // Now the set is empty → default deny
        assert!(!perms.is_agent_permitted_for_business("agent-1", "biz-1"));
    }

    #[test]
    fn default_deny_trait() {
        let mut perms = AgentPermissions::new();
        assert!(!perms.has_any_permissions());
        perms.permit_business("agent-1", "biz-1");
        assert!(perms.has_any_permissions());
    }
}

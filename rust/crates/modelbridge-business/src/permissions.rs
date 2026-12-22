//! Agent permissions for ModelBridge business layer.
//!
//! Ported from Python `modelbridge.business.permissions`.

use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, HashSet};

/// Agent permissions with default-deny model.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct AgentPermissions {
    pub agent_id: String,
    pub permissions: HashSet<String>,
    pub roles: HashSet<String>,
    pub default_deny: bool,
}

impl AgentPermissions {
    /// Create new agent permissions with default-deny.
    pub fn new(agent_id: &str) -> Self {
        Self {
            agent_id: agent_id.to_string(),
            permissions: HashSet::new(),
            roles: HashSet::new(),
            default_deny: true,
        }
    }

    /// Add a permission.
    pub fn add_permission(&mut self, permission: &str) {
        self.permissions.insert(permission.to_string());
    }

    /// Add a role.
    pub fn add_role(&mut self, role: &str) {
        self.roles.insert(role.to_string());
    }

    /// Check if the agent has a permission.
    pub fn has_permission(&self, permission: &str) -> bool {
        self.permissions.contains(permission)
    }

    /// Check if the agent has a role.
    pub fn has_role(&self, role: &str) -> bool {
        self.roles.contains(role)
    }

    /// Check access with default-deny model.
    pub fn check_access(&self, required: &str) -> bool {
        if self.default_deny {
            self.has_permission(required)
        } else {
            !self.permissions.is_empty() || self.has_permission(required)
        }
    }
}

/// Permission rule for matching.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct PermissionRule {
    pub pattern: String,
    pub allowed: bool,
}

/// Permission evaluator with rule-based matching.
pub struct PermissionEvaluator {
    rules: BTreeMap<String, PermissionRule>,
}

impl PermissionEvaluator {
    pub fn new() -> Self {
        Self {
            rules: BTreeMap::new(),
        }
    }

    pub fn add_rule(&mut self, name: &str, pattern: &str, allowed: bool) {
        self.rules.insert(
            name.to_string(),
            PermissionRule {
                pattern: pattern.to_string(),
                allowed,
            },
        );
    }

    pub fn evaluate(&self, permission: &str) -> bool {
        // Check exact match first
        if let Some(rule) = self.rules.get(permission) {
            return rule.allowed;
        }
        // Check prefix matches
        for (_, rule) in &self.rules {
            if permission.starts_with(&rule.pattern) {
                return rule.allowed;
            }
        }
        false
    }
}

impl Default for PermissionEvaluator {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn agent_permissions_default_deny() {
        let perms = AgentPermissions::new("agent-1");
        assert!(perms.default_deny);
        assert!(!perms.check_access("read"));
    }

    #[test]
    fn agent_permissions_add_and_check() {
        let mut perms = AgentPermissions::new("agent-1");
        perms.add_permission("read");
        perms.add_permission("write");
        assert!(perms.has_permission("read"));
        assert!(perms.has_permission("write"));
        assert!(!perms.has_permission("delete"));
        assert!(perms.check_access("read"));
        assert!(!perms.check_access("delete"));
    }

    #[test]
    fn agent_permissions_add_role() {
        let mut perms = AgentPermissions::new("agent-1");
        perms.add_role("admin");
        assert!(perms.has_role("admin"));
        assert!(!perms.has_role("user"));
    }

    #[test]
    fn permission_evaluator_exact_match() {
        let mut evaluator = PermissionEvaluator::new();
        evaluator.add_rule("read", "resources.read", true);
        evaluator.add_rule("write", "resources.write", false);
        assert!(evaluator.evaluate("resources.read"));
        assert!(!evaluator.evaluate("resources.write"));
        assert!(!evaluator.evaluate("resources.delete"));
    }

    #[test]
    fn permission_evaluator_prefix_match() {
        let mut evaluator = PermissionEvaluator::new();
        evaluator.add_rule("prefix", "resources.", true);
        assert!(evaluator.evaluate("resources.read"));
        assert!(evaluator.evaluate("resources.write"));
        assert!(!evaluator.evaluate("other.read"));
    }

    #[test]
    fn agent_permissions_default_deny_false() {
        let mut perms = AgentPermissions::new("agent-1");
        perms.default_deny = false;
        perms.add_permission("read");
        assert!(perms.check_access("read"));
    }
}

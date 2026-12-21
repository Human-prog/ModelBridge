//! Principal model for ModelBridge authentication.
//!
//! Ported from Python `modelbridge.auth.principal`.

use serde::{Deserialize, Serialize};
use std::collections::HashSet;

/// A security principal with scopes and roles.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Principal {
    pub id: String,
    pub scopes: HashSet<String>,
    pub roles: HashSet<String>,
    pub tenant_id: Option<String>,
}

impl Principal {
    /// Create a new principal with the given ID.
    pub fn new(id: &str) -> Self {
        Self {
            id: id.to_string(),
            scopes: HashSet::new(),
            roles: HashSet::new(),
            tenant_id: None,
        }
    }

    /// Add a scope to the principal.
    pub fn with_scope(mut self, scope: &str) -> Self {
        self.scopes.insert(scope.to_string());
        self
    }

    /// Add a role to the principal.
    pub fn with_role(mut self, role: &str) -> Self {
        self.roles.insert(role.to_string());
        self
    }

    /// Set the tenant ID for the principal.
    pub fn with_tenant(mut self, tenant_id: &str) -> Self {
        self.tenant_id = Some(tenant_id.to_string());
        self
    }

    /// Check if the principal has a given scope.
    pub fn has_scope(&self, scope: &str) -> bool {
        self.scopes.contains(scope)
    }

    /// Check if the principal has a given role.
    pub fn has_role(&self, role: &str) -> bool {
        self.roles.contains(role)
    }

    /// Check if the principal has any of the given scopes.
    pub fn has_any_scope(&self, scopes: &[&str]) -> bool {
        scopes.iter().any(|s| self.has_scope(s))
    }

    /// Check if the principal has all of the given scopes.
    pub fn has_all_scopes(&self, scopes: &[&str]) -> bool {
        scopes.iter().all(|s| self.has_scope(s))
    }
}

impl Default for Principal {
    fn default() -> Self {
        Self::new("anonymous")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn principal_creation() {
        let principal = Principal::new("user-1");
        assert_eq!(principal.id, "user-1");
        assert!(!principal.has_scope("read"));
        assert!(!principal.has_role("admin"));
    }

    #[test]
    fn principal_with_scope() {
        let principal = Principal::new("user-1").with_scope("read");
        assert!(principal.has_scope("read"));
        assert!(!principal.has_scope("write"));
    }

    #[test]
    fn principal_with_role() {
        let principal = Principal::new("user-1").with_role("admin");
        assert!(principal.has_role("admin"));
        assert!(!principal.has_role("reader"));
    }

    #[test]
    fn principal_with_tenant() {
        let principal = Principal::new("user-1").with_tenant("tenant-1");
        assert_eq!(principal.tenant_id, Some("tenant-1".to_string()));
    }

    #[test]
    fn principal_has_any_scope() {
        let principal = Principal::new("user-1")
            .with_scope("read")
            .with_scope("write");
        assert!(principal.has_any_scope(&["read", "execute"]));
        assert!(!principal.has_any_scope(&["delete", "execute"]));
    }

    #[test]
    fn principal_has_all_scopes() {
        let principal = Principal::new("user-1")
            .with_scope("read")
            .with_scope("write");
        assert!(principal.has_all_scopes(&["read", "write"]));
        assert!(!principal.has_all_scopes(&["read", "delete"]));
    }

    #[test]
    fn principal_default() {
        let principal = Principal::default();
        assert_eq!(principal.id, "anonymous");
        assert!(principal.scopes.is_empty());
        assert!(principal.roles.is_empty());
        assert!(principal.tenant_id.is_none());
    }
}

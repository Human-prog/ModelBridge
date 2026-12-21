//! Authorization engine for ModelBridge.
//!
//! Ported from Python `modelbridge.permissions`.

use modelbridge_common::{ModelBridgeError, errors::ErrorKind};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, HashSet};

/// Result type for permission operations.
pub type PermissionResult<T> = Result<T, ModelBridgeError>;

/// Authorization decision.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum Decision {
    /// Explicitly allowed.
    Allow,
    /// Explicitly denied.
    Deny,
    /// Defer to a higher authority / ask the user.
    Ask,
}

impl Decision {
    /// Returns true if the decision permits the operation.
    pub fn is_allowed(self) -> bool {
        matches!(self, Decision::Allow)
    }
}

/// A permission scope.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum Scope {
    Read,
    Write,
    Admin,
    Manage,
}

impl std::fmt::Display for Scope {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Scope::Read => write!(f, "read"),
            Scope::Write => write!(f, "write"),
            Scope::Admin => write!(f, "admin"),
            Scope::Manage => write!(f, "manage"),
        }
    }
}

/// A role containing a set of scopes.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Role {
    pub name: String,
    pub scopes: HashSet<Scope>,
}

impl Role {
    /// Create a new role with the given name.
    pub fn new(name: &str) -> Self {
        Self {
            name: name.to_string(),
            scopes: HashSet::new(),
        }
    }

    /// Add a scope to the role.
    pub fn with_scope(mut self, scope: Scope) -> Self {
        self.scopes.insert(scope);
        self
    }
}

/// Authorization engine with ALLOW/ASK/DENY decisions.
pub struct AuthorizationEngine {
    roles: BTreeMap<String, Role>,
    default_decision: Decision,
}

impl AuthorizationEngine {
    /// Create a new authorization engine with default-deny policy.
    pub fn new() -> Self {
        Self {
            roles: BTreeMap::new(),
            default_decision: Decision::Deny,
        }
    }

    /// Register a role.
    pub fn register_role(&mut self, role: Role) {
        self.roles.insert(role.name.clone(), role);
    }

    /// Authorize a principal with given roles against a required scope.
    ///
    /// Returns ``Decision::Allow`` if any role grants the scope,
    /// ``Decision::Deny`` if any role explicitly denies it,
    /// otherwise the default decision.
    pub fn authorize(&self, roles: &[&str], required: Scope) -> Decision {
        let mut has_allow = false;
        let mut has_deny = false;

        for role_name in roles {
            if let Some(role) = self.roles.get(*role_name) {
                if role.scopes.contains(&required) {
                    has_allow = true;
                }
            }
        }

        if has_deny {
            Decision::Deny
        } else if has_allow {
            Decision::Allow
        } else {
            self.default_decision
        }
    }

    /// Check if a set of roles is authorized for a scope.
    pub fn is_authorized(&self, roles: &[&str], required: Scope) -> bool {
        self.authorize(roles, required).is_allowed()
    }

    /// Set the default decision when no role matches.
    pub fn with_default_decision(mut self, decision: Decision) -> Self {
        self.default_decision = decision;
        self
    }
}

impl Default for AuthorizationEngine {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn engine_default_deny() {
        let engine = AuthorizationEngine::new();
        assert_eq!(engine.authorize(&[], Scope::Read), Decision::Deny);
    }

    #[test]
    fn engine_role_grants_scope() {
        let mut engine = AuthorizationEngine::new();
        engine.register_role(Role::new("reader").with_scope(Scope::Read));
        assert_eq!(engine.authorize(&["reader"], Scope::Read), Decision::Allow);
    }

    #[test]
    fn engine_role_missing_scope() {
        let mut engine = AuthorizationEngine::new();
        engine.register_role(Role::new("reader").with_scope(Scope::Read));
        assert_eq!(engine.authorize(&["reader"], Scope::Write), Decision::Deny);
    }

    #[test]
    fn engine_multiple_roles() {
        let mut engine = AuthorizationEngine::new();
        engine.register_role(Role::new("reader").with_scope(Scope::Read));
        engine.register_role(Role::new("writer").with_scope(Scope::Write));
        assert_eq!(
            engine.authorize(&["reader", "writer"], Scope::Read),
            Decision::Allow
        );
        assert_eq!(
            engine.authorize(&["reader", "writer"], Scope::Write),
            Decision::Allow
        );
    }

    #[test]
    fn engine_is_authorized() {
        let mut engine = AuthorizationEngine::new();
        engine.register_role(Role::new("admin").with_scope(Scope::Admin));
        assert!(engine.is_authorized(&["admin"], Scope::Admin));
        assert!(!engine.is_authorized(&["admin"], Scope::Read));
    }

    #[test]
    fn engine_custom_default() {
        let engine = AuthorizationEngine::new().with_default_decision(Decision::Ask);
        assert_eq!(engine.authorize(&[], Scope::Read), Decision::Ask);
    }

    #[test]
    fn scope_display() {
        assert_eq!(Scope::Read.to_string(), "read");
        assert_eq!(Scope::Write.to_string(), "write");
        assert_eq!(Scope::Admin.to_string(), "admin");
        assert_eq!(Scope::Manage.to_string(), "manage");
    }
}

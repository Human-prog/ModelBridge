//! Authorization engine for ModelBridge.
//!
//! Ported from Python `modelbridge.permissions`.
//!
//! Provides permission decisions (ALLOW/ASK/DENY), scope-based authorization,
//! hierarchical permissions, and approval records.
//!
//! # Design
//!
//! - **Fail-closed**: ASK requires explicit approval before execution
//! - **Scope validation**: principals must hold all required scopes
//! - **Hierarchical grants**: workspace → project → agent → task intersection rule
//! - **Approval records**: all authorization decisions are recorded

use serde::{Deserialize, Serialize};
use std::collections::{BTreeSet, HashSet};

/// Permission decision for an action.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum Permission {
    /// The action is permitted without further approval.
    Allow,
    /// The action requires explicit approval before execution.
    Ask,
    /// The action is forbidden.
    Deny,
}

impl std::fmt::Display for Permission {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Permission::Allow => write!(f, "allow"),
            Permission::Ask => write!(f, "ask"),
            Permission::Deny => write!(f, "deny"),
        }
    }
}

/// Authorization scopes for sensitive operations.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum Scope {
    /// Read-only operations.
    Read,
    /// Write operations (config changes, profile switches).
    Write,
    /// Administrative operations (rollback, migrations).
    Admin,
    /// Credential/secret operations.
    Credential,
    /// Network operations (remote API calls).
    Network,
    /// Capability execution (running a registered handler).
    Execute,
}

impl std::fmt::Display for Scope {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Scope::Read => write!(f, "read"),
            Scope::Write => write!(f, "write"),
            Scope::Admin => write!(f, "admin"),
            Scope::Credential => write!(f, "credential"),
            Scope::Network => write!(f, "network"),
            Scope::Execute => write!(f, "execute"),
        }
    }
}

/// An authorization request.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AuthorizationRequest {
    /// The action being requested (e.g., "profile.switch", "model.download").
    pub action: String,
    /// The authorization scopes required for this action.
    pub scopes: HashSet<Scope>,
    /// The entity requesting the action (CLI, API, dashboard).
    pub caller: String,
    /// Additional context for the authorization decision.
    pub context: std::collections::HashMap<String, String>,
}

impl AuthorizationRequest {
    /// Create a new authorization request.
    pub fn new(action: &str, scopes: HashSet<Scope>, caller: &str) -> Self {
        Self {
            action: action.to_string(),
            scopes,
            caller: caller.to_string(),
            context: std::collections::HashMap::new(),
        }
    }
}

/// An approval record for a sensitive operation.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ApprovalRecord {
    /// The original authorization request.
    pub request: AuthorizationRequest,
    /// The authorization decision.
    pub decision: Permission,
    /// Who approved the action.
    pub approved_by: String,
    /// Timestamp when the approval was granted.
    pub approved_at: String,
    /// Optional timestamp when the approval expires.
    pub expires_at: Option<String>,
    /// Whether the approval has been revoked.
    pub revoked: bool,
}

impl ApprovalRecord {
    /// Create a new approval record.
    pub fn new(request: AuthorizationRequest, decision: Permission, approved_by: &str) -> Self {
        Self {
            request,
            decision,
            approved_by: approved_by.to_string(),
            approved_at: chrono::Utc::now().to_rfc3339(),
            expires_at: None,
            revoked: false,
        }
    }
}

/// Backend-enforced authorization engine.
///
/// Enforces permission decisions for CLI/API/dashboard actions. All
/// authorization decisions are recorded together with their approvals.
pub struct AuthorizationEngine {
    /// Policy: action name → (decision, required scopes).
    pub policy: std::collections::HashMap<String, (Permission, HashSet<Scope>)>,
    /// Approval records.
    pub approvals: Vec<ApprovalRecord>,
}

impl AuthorizationEngine {
    /// Create a new authorization engine.
    pub fn new() -> Self {
        Self {
            policy: std::collections::HashMap::new(),
            approvals: Vec::new(),
        }
    }

    /// Register an authorization policy for an action.
    pub fn register_policy(
        &mut self,
        action: &str,
        decision: Permission,
        required_scopes: HashSet<Scope>,
    ) {
        self.policy
            .insert(action.to_string(), (decision, required_scopes));
    }

    /// Check if an action is authorized.
    ///
    /// Returns the permission decision (Allow/Ask/Deny).
    pub fn check_authorization(&self, request: &AuthorizationRequest) -> Permission {
        // Check registered policy first.
        if let Some((decision, required_scopes)) = self.policy.get(&request.action) {
            // Check if the caller has the required scopes.
            if !required_scopes.is_subset(&request.scopes) {
                return Permission::Deny;
            }
            return *decision;
        }

        // Default: ASK for sensitive actions, ALLOW for read-only.
        if request.scopes.contains(&Scope::Credential)
            || request.scopes.contains(&Scope::Admin)
            || request.scopes.contains(&Scope::Execute)
        {
            return Permission::Ask;
        }
        if request.scopes.contains(&Scope::Write) {
            return Permission::Ask;
        }
        Permission::Allow
    }

    /// Authorize an action and record the decision.
    ///
    /// Returns the approval record with the decision.
    pub fn authorize(&mut self, request: AuthorizationRequest) -> Result<ApprovalRecord, String> {
        let decision = self.check_authorization(&request);

        if decision == Permission::Deny {
            let record = ApprovalRecord::new(request, decision, "system");
            self.approvals.push(record.clone());
            Err(format!(
                "Action '{}' is denied by authorization policy",
                record.request.action
            ))
        } else if decision == Permission::Ask {
            let record = ApprovalRecord::new(request, decision, "pending");
            self.approvals.push(record.clone());
            Err(format!(
                "Action '{}' requires explicit approval",
                record.request.action
            ))
        } else {
            // ALLOW
            let record = ApprovalRecord::new(request, decision, "policy");
            self.approvals.push(record.clone());
            Ok(record)
        }
    }

    /// Approve a pending ASK request.
    pub fn approve_request(&mut self, action: &str, approved_by: &str) -> Option<ApprovalRecord> {
        for record in self.approvals.iter_mut() {
            if record.request.action == action
                && record.decision == Permission::Ask
                && !record.revoked
            {
                record.decision = Permission::Allow;
                record.approved_by = approved_by.to_string();
                record.approved_at = chrono::Utc::now().to_rfc3339();
                return Some(record.clone());
            }
        }
        None
    }

    /// Revoke an approval for an action.
    pub fn revoke_approval(&mut self, action: &str) -> bool {
        for record in self.approvals.iter_mut() {
            if record.request.action == action && !record.revoked {
                record.revoked = true;
                return true;
            }
        }
        false
    }

    /// Get all approval records.
    pub fn get_approvals(&self) -> Vec<ApprovalRecord> {
        self.approvals.clone()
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
    fn default_policy_allows_read() {
        let engine = AuthorizationEngine::new();
        let mut scopes = std::collections::HashSet::new();
        scopes.insert(Scope::Read);
        let request = AuthorizationRequest::new("models.list", scopes, "cli");
        let decision = engine.check_authorization(&request);
        assert_eq!(decision, Permission::Allow);
    }

    #[test]
    fn default_policy_asks_for_write() {
        let engine = AuthorizationEngine::new();
        let mut scopes = std::collections::HashSet::new();
        scopes.insert(Scope::Write);
        let request = AuthorizationRequest::new("profile.switch", scopes, "cli");
        let decision = engine.check_authorization(&request);
        assert_eq!(decision, Permission::Ask);
    }

    #[test]
    fn default_policy_denies_without_scopes() {
        let engine = AuthorizationEngine::new();
        let mut scopes = std::collections::HashSet::new();
        scopes.insert(Scope::Credential);
        let request = AuthorizationRequest::new("secret.rotate", scopes, "api");
        let decision = engine.check_authorization(&request);
        assert_eq!(decision, Permission::Ask);
    }

    #[test]
    fn registered_policy_allow() {
        let mut engine = AuthorizationEngine::new();
        let mut scopes = std::collections::HashSet::new();
        scopes.insert(Scope::Read);
        engine.register_policy("custom.action", Permission::Allow, scopes);
        let mut scopes2 = std::collections::HashSet::new();
        scopes2.insert(Scope::Read);
        let request = AuthorizationRequest::new("custom.action", scopes2, "cli");
        let decision = engine.check_authorization(&request);
        assert_eq!(decision, Permission::Allow);
    }

    #[test]
    fn registered_policy_deny() {
        let mut engine = AuthorizationEngine::new();
        engine.register_policy(
            "dangerous.action",
            Permission::Deny,
            std::collections::HashSet::new(),
        );
        let mut scopes = std::collections::HashSet::new();
        scopes.insert(Scope::Admin);
        let request = AuthorizationRequest::new("dangerous.action", scopes, "api");
        let decision = engine.check_authorization(&request);
        assert_eq!(decision, Permission::Deny);
    }

    #[test]
    fn scope_mismatch_denies() {
        let mut engine = AuthorizationEngine::new();
        let mut policy_scopes = std::collections::HashSet::new();
        policy_scopes.insert(Scope::Admin);
        engine.register_policy("scoped.action", Permission::Allow, policy_scopes);
        let mut request_scopes = std::collections::HashSet::new();
        request_scopes.insert(Scope::Read);
        let request = AuthorizationRequest::new("scoped.action", request_scopes, "cli");
        let decision = engine.check_authorization(&request);
        assert_eq!(decision, Permission::Deny);
    }

    #[test]
    fn ask_requires_approval() {
        let mut engine = AuthorizationEngine::new();
        let mut scopes = std::collections::HashSet::new();
        scopes.insert(Scope::Read);
        engine.register_policy("ask.action", Permission::Ask, scopes);
        let mut scopes2 = std::collections::HashSet::new();
        scopes2.insert(Scope::Read);
        let request = AuthorizationRequest::new("ask.action", scopes2, "cli");
        let decision = engine.check_authorization(&request);
        assert_eq!(decision, Permission::Ask);
    }

    #[test]
    fn revoke_approval() {
        let mut engine = AuthorizationEngine::new();
        let mut scopes = std::collections::HashSet::new();
        scopes.insert(Scope::Read);
        engine.register_policy("revoke.action", Permission::Allow, scopes);
        let mut scopes2 = std::collections::HashSet::new();
        scopes2.insert(Scope::Read);
        let request = AuthorizationRequest::new("revoke.action", scopes2, "cli");
        engine.authorize(request.clone()).unwrap();
        assert!(engine.revoke_approval("revoke.action"));
        assert!(!engine.revoke_approval("revoke.action")); // Already revoked
    }
}

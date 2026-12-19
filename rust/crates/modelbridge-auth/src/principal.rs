//! Principal — authenticated identity of a single API request.
//!
//! Ported from Python `modelbridge.auth.__init__.Principal`.
//! Carries only identity — never credentials, secrets, or tokens.

use serde::{Deserialize, Serialize};
use std::collections::HashSet;

/// Source of authentication for a principal.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum PrincipalSource {
    /// Direct loopback request (local admin context).
    Loopback,
    /// Remote bearer-token request.
    Remote,
    /// mTLS client certificate request.
    Mtls,
    /// OIDC authenticated request.
    Oidc,
    /// WebAuthn authenticated request.
    WebAuthn,
}

impl std::fmt::Display for PrincipalSource {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            PrincipalSource::Loopback => write!(f, "loopback"),
            PrincipalSource::Remote => write!(f, "remote"),
            PrincipalSource::Mtls => write!(f, "mtls"),
            PrincipalSource::Oidc => write!(f, "oidc"),
            PrincipalSource::WebAuthn => write!(f, "webauthn"),
        }
    }
}

/// Authorization scopes for sensitive operations.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum Scope {
    Read,
    Write,
    Admin,
    Credential,
    Network,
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

/// Authenticated identity of a single API request.
///
/// Carries only identity — never credentials, secrets, or tokens.
/// Resolved per-request; no global mutable principal state.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Principal {
    /// Stable, non-secret identifier derived from validated credentials.
    pub id: String,
    /// How the principal was established.
    pub source: PrincipalSource,
    /// Whether TOTP second factor was validated.
    pub totp_verified: bool,
    /// Additional context (OIDC claims, WebAuthn info, etc.).
    pub metadata: serde_json::Value,
    /// Authorization scopes held by this principal.
    pub scopes: HashSet<Scope>,
    /// Roles assigned to this principal.
    pub roles: HashSet<String>,
}

impl Principal {
    /// Create a new loopback (local admin) principal with all scopes.
    pub fn loopback() -> Self {
        Self {
            id: "local".to_string(),
            source: PrincipalSource::Loopback,
            totp_verified: false,
            metadata: serde_json::Value::Null,
            scopes: HashSet::from([Scope::Read, Scope::Write, Scope::Execute, Scope::Credential]),
            roles: HashSet::new(),
        }
    }

    /// Create a new remote principal with read scope only.
    pub fn remote(id: String) -> Self {
        Self {
            id,
            source: PrincipalSource::Remote,
            totp_verified: false,
            metadata: serde_json::Value::Null,
            scopes: HashSet::from([Scope::Read]),
            roles: HashSet::new(),
        }
    }

    /// Create a new mTLS principal with read and write scopes.
    pub fn mtls(subject_cn: String) -> Self {
        Self {
            id: format!("mtls:{}", subject_cn),
            source: PrincipalSource::Mtls,
            totp_verified: false,
            metadata: serde_json::Value::Null,
            scopes: HashSet::from([Scope::Read, Scope::Write]),
            roles: HashSet::new(),
        }
    }

    /// Return True if the principal holds the given scope.
    pub fn has_scope(&self, scope: Scope) -> bool {
        self.scopes.contains(&scope)
    }

    /// Return True if the principal holds every scope in the given set.
    pub fn has_all_scopes(&self, scopes: &[Scope]) -> bool {
        scopes.iter().all(|s| self.scopes.contains(s))
    }

    /// Add a scope to this principal.
    pub fn add_scope(&mut self, scope: Scope) {
        self.scopes.insert(scope);
    }

    /// Add a role to this principal.
    pub fn add_role(&mut self, role: impl Into<String>) {
        self.roles.insert(role.into());
    }
}

impl Default for Principal {
    fn default() -> Self {
        Self::loopback()
    }
}

impl std::fmt::Display for Principal {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "Principal(id={}, source={}, totp_verified={}, scopes={:?}, roles={:?})",
            self.id, self.source, self.totp_verified, self.scopes, self.roles
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn loopback_has_all_admin_scopes() {
        let p = Principal::loopback();
        assert!(p.has_all_scopes(&[Scope::Read, Scope::Write, Scope::Execute, Scope::Credential]));
        assert_eq!(p.source, PrincipalSource::Loopback);
    }

    #[test]
    fn remote_has_read_only_by_default() {
        let p = Principal::remote("user1".to_string());
        assert!(p.has_scope(Scope::Read));
        assert!(!p.has_scope(Scope::Write));
        assert!(!p.has_scope(Scope::Admin));
    }

    #[test]
    fn mtls_has_read_and_write() {
        let p = Principal::mtls("client-cert".to_string());
        assert!(p.has_scope(Scope::Read));
        assert!(p.has_scope(Scope::Write));
        assert!(!p.has_scope(Scope::Admin));
        assert_eq!(p.id, "mtls:client-cert");
    }

    #[test]
    fn add_scope_and_role() {
        let mut p = Principal::remote("u".to_string());
        p.add_scope(Scope::Write);
        p.add_role("admin");
        assert!(p.has_scope(Scope::Write));
        assert!(p.roles.contains("admin"));
    }
}

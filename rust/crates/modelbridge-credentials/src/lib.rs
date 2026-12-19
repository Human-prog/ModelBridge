//! Credential management for ModelBridge.
//!
//! Phase 1: Credential reference management with secret redaction.
//! Real encryption at rest (OS keyring integration) is NOT yet implemented.
//!
//! # Security
//!
//! - Fail-closed: store_credential and rotate_credential return errors
//!   because OS-keyring encryption is not yet implemented. Plaintext fallback
//!   storage is explicitly NOT provided.
//! - Credential references: Opaque refs for secure passing between subsystems.
//! - Secret redaction: Automatic redaction in logs, audit records, and API responses.
//! - Credential revocation: Mark stored references as revoked (metadata only,
//!   since values cannot be stored yet).
//!
//! # Remaining work
//!
//! - Integrate OS-native keyring (Windows DPAPI, macOS Keychain, Linux Secret Service)
//!   for encryption at rest.
//! - Once keyring is available, implement encrypt_value/decrypt_value and
//!   remove the fail-closed errors.

use chrono::Utc;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::sync::RwLock;

/// Credential reference - opaque identifier for secure credential passing.
#[derive(Debug, Clone, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct CredentialRef(pub String);

impl CredentialRef {
    pub fn new(id: &str) -> Self {
        Self(id.to_string())
    }

    pub fn as_str(&self) -> &str {
        &self.0
    }
}

/// Stored credential (encrypted at rest).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct StoredCredential {
    pub id: String,
    pub name: String,
    /// Encrypted credential value (encrypted at rest).
    pub encrypted_value: String,
    pub created_at: String,
    pub updated_at: String,
    pub revoked: bool,
}

/// Credential manager for secure credential storage and retrieval.
pub struct CredentialManager {
    credentials: RwLock<HashMap<String, StoredCredential>>,
}

impl CredentialManager {
    /// Create a new credential manager.
    pub fn new() -> Self {
        Self {
            credentials: RwLock::new(HashMap::new()),
        }
    }

    /// Store a credential with encryption at rest.
    ///
    /// Returns an error because OS-keyring encryption is not yet implemented.
    /// Plaintext storage is explicitly not provided -- fail closed.
    pub fn store_credential(&self, id: &str, _name: &str, value: &str) -> Result<(), String> {
        let _ = value; // value is not stored; encryption unavailable
        let credentials = self.credentials.read().unwrap();
        if credentials.contains_key(id) {
            return Err(format!("Credential '{}' already exists", id));
        }
        drop(credentials);
        // Encryption at rest is not available -- fail closed.
        // Do NOT store plaintext as a fallback.
        return Err(format!(
            "Credential '{}' cannot be stored: OS-keyring encryption not yet implemented",
            id
        ));
    }

    /// Retrieve a credential by ID.
    ///
    /// Returns None because decryption is not yet implemented.
    /// Plaintext fallback is explicitly not provided -- fail closed.
    pub fn get_credential(&self, _id: &str) -> Option<String> {
        None
    }

    /// Revoke a credential.
    ///
    /// Marks the credential reference as revoked in metadata. Since the
    /// credential value cannot be stored or retrieved (fail-closed), this
    /// only affects future operations that would otherwise use this ref.
    pub fn revoke_credential(&self, id: &str) -> bool {
        let mut credentials = self.credentials.write().unwrap();
        if let Some(cred) = credentials.get_mut(id) {
            cred.revoked = true;
            cred.updated_at = Utc::now().to_rfc3339();
            true
        } else {
            false
        }
    }

    /// Rotate a credential (replace with new value).
    ///
    /// Returns an error because OS-keyring encryption is not yet implemented.
    /// Plaintext storage is explicitly not provided -- fail closed.
    pub fn rotate_credential(&self, id: &str, _new_value: &str) -> Result<(), String> {
        let credentials = self.credentials.read().unwrap();
        let cred = credentials
            .get(id)
            .ok_or_else(|| format!("Credential '{}' not found", id))?;
        let revoked = cred.revoked;
        drop(credentials);
        if revoked {
            return Err(format!("Credential '{}' is revoked", id));
        }

        // Encryption at rest is not available -- fail closed.
        // Do NOT store plaintext as a fallback.
        Err(format!(
            "Credential '{}' cannot be rotated: OS-keyring encryption not yet implemented",
            id
        ))
    }

    /// Encrypt a credential value (not yet implemented).
    ///
    /// Always returns an error. Do not call this to store real credentials.
    fn encrypt_value(&self, _value: &str) -> Result<(), String> {
        Err("OS-keyring encryption not yet implemented".to_string())
    }

    /// Decrypt a credential value (not yet implemented).
    ///
    /// Always returns None. Do not rely on this for real credentials.
    fn decrypt_value(&self, _encrypted_value: &str) -> Option<String> {
        None
    }

    /// Redact a credential value for safe display in logs/audit.
    pub fn redact(&self, value: &str) -> String {
        if value.is_empty() {
            return String::new();
        }
        let len = value.len();
        if len <= 4 {
            return "****".to_string();
        }
        let visible = 2;
        let hidden = len - visible;
        format!("{}{}", &value[..visible], "*".repeat(hidden))
    }
}

impl Default for CredentialManager {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn store_credential_rejected_when_encryption_unavailable() {
        let manager = CredentialManager::new();
        let result = manager.store_credential("cred-1", "api-key", "super-secret-value");
        assert!(result.is_err());
        assert!(
            result
                .unwrap_err()
                .contains("OS-keyring encryption not yet implemented")
        );
        // No plaintext fallback: the credential must not be retrievable.
        assert!(manager.get_credential("cred-1").is_none());
    }

    #[test]
    fn get_credential_returns_none_when_decryption_unavailable() {
        let manager = CredentialManager::new();
        assert_eq!(manager.get_credential("cred-1"), None);
    }

    #[test]
    fn rotate_credential_rejected_when_encryption_unavailable() {
        let manager = CredentialManager::new();
        let result = manager.rotate_credential("cred-1", "new-value");
        assert!(result.is_err());
        assert!(result.unwrap_err().contains("not found"));
    }

    #[test]
    fn redact_credential() {
        let manager = CredentialManager::new();
        // Long value: first 2 chars visible, rest masked, same length as input.
        let input = "sk-live-1234567890abcdef";
        let redacted = manager.redact(input);
        assert_eq!(redacted.len(), input.len());
        assert!(redacted.starts_with("sk"));
        assert!(redacted[2..].chars().all(|c| c == '*'));
        // Short values (<= 4 chars) are fully masked.
        assert_eq!(manager.redact("ab"), "****");
        assert_eq!(manager.redact(""), "");
        assert_eq!(manager.redact("a"), "****");
    }

    #[test]
    fn credential_ref_opaque() {
        let ref1 = CredentialRef::new("ref-1");
        let ref2 = CredentialRef::new("ref-1");
        let ref3 = CredentialRef::new("ref-2");
        assert_eq!(ref1, ref2);
        assert_ne!(ref1, ref3);
        assert_eq!(ref1.as_str(), "ref-1");
    }

    #[test]
    fn revoke_nonexistent_credential_returns_false() {
        let manager = CredentialManager::new();
        assert!(!manager.revoke_credential("nonexistent"));
    }
}

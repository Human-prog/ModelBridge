//! Credential management for ModelBridge.
//!
//! Ported from Python `modelbridge.credentials`.
//!
//! Credentials are stored fail-closed: without OS keyring encryption available,
//! all store/revoke/rotate operations return errors. Raw secrets are never
//! persisted to disk in plaintext.

use async_trait::async_trait;
use chrono::Utc;
use modelbridge_common::{ModelBridgeError, errors::ErrorKind};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use uuid::Uuid;

/// Result type for credential operations.
pub type CredentialResult<T> = Result<T, ModelBridgeError>;

/// A stored credential reference.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct CredentialEntry {
    pub id: String,
    pub name: String,
    pub credential_ref: String,
    pub created_at: String,
    pub updated_at: String,
    pub expires_at: Option<String>,
    pub is_rotated: bool,
}

impl CredentialEntry {
    /// Create a new credential entry.
    pub fn new(name: &str, credential_ref: &str) -> Self {
        let now = Utc::now().to_rfc3339();
        Self {
            id: Uuid::new_v4().to_string(),
            name: name.to_string(),
            credential_ref: credential_ref.to_string(),
            created_at: now.clone(),
            updated_at: now,
            expires_at: None,
            is_rotated: false,
        }
    }
}

/// Credential storage backend trait.
#[async_trait::async_trait]
pub trait CredentialStore: Send + Sync {
    /// Store a credential and return its reference.
    async fn store(&self, name: &str, value: &str) -> CredentialResult<String>;

    /// Retrieve a credential value by reference.
    async fn get(&self, credential_ref: &str) -> CredentialResult<String>;

    /// Rotate a credential value.
    async fn rotate(&self, credential_ref: &str, new_value: &str) -> CredentialResult<String>;

    /// Revoke a credential.
    async fn revoke(&self, credential_ref: &str) -> CredentialResult<()>;

    /// Redact a credential value for logging.
    fn redact(&self, value: &str) -> String;
}

/// In-memory credential store (fail-closed: operations return errors).
///
/// This store does not persist credentials. Without OS keyring encryption,
/// all mutating operations return ``ErrorKind::Unavailable``.
pub struct FailClosedCredentialStore;

#[async_trait::async_trait]
impl CredentialStore for FailClosedCredentialStore {
    async fn store(&self, _name: &str, _value: &str) -> CredentialResult<String> {
        Err(ModelBridgeError::new(
            ErrorKind::Unavailable,
            "credential storage unavailable: OS keyring encryption not configured".to_string(),
        ))
    }

    async fn get(&self, _credential_ref: &str) -> CredentialResult<String> {
        Err(ModelBridgeError::new(
            ErrorKind::NotFound,
            "credential not found: keyring not available".to_string(),
        ))
    }

    async fn rotate(&self, _credential_ref: &str, _new_value: &str) -> CredentialResult<String> {
        Err(ModelBridgeError::new(
            ErrorKind::Unavailable,
            "credential rotation unavailable: OS keyring encryption not configured".to_string(),
        ))
    }

    async fn revoke(&self, _credential_ref: &str) -> CredentialResult<()> {
        Err(ModelBridgeError::new(
            ErrorKind::Unavailable,
            "credential revocation unavailable: OS keyring encryption not configured".to_string(),
        ))
    }

    fn redact(&self, value: &str) -> String {
        if value.len() <= 4 {
            return "****".to_string();
        }
        let visible = &value[..4];
        format!("{}****", visible)
    }
}

/// Credential manager that coordinates credential operations.
pub struct CredentialManager {
    store: Box<dyn CredentialStore>,
    entries: HashMap<String, CredentialEntry>,
}

impl CredentialManager {
    /// Create a new credential manager with the given store.
    pub fn new(store: Box<dyn CredentialStore>) -> Self {
        Self {
            store,
            entries: HashMap::new(),
        }
    }

    /// Store a credential with the given name and value.
    ///
    /// # Errors
    /// Returns an error if the credential store is unavailable (fail-closed).
    pub async fn store_credential(&mut self, name: &str, value: &str) -> CredentialResult<String> {
        let credential_ref = self.store.store(name, value).await?;
        let entry = CredentialEntry::new(name, &credential_ref);
        self.entries.insert(credential_ref.clone(), entry);
        Ok(credential_ref)
    }

    /// Retrieve a credential value by reference.
    ///
    /// # Errors
    /// Returns an error if the credential store is unavailable or not found.
    pub async fn get_credential(&self, credential_ref: &str) -> CredentialResult<String> {
        self.store.get(credential_ref).await
    }

    /// Rotate a credential value.
    ///
    /// # Errors
    /// Returns an error if the credential store is unavailable.
    pub async fn rotate_credential(
        &mut self,
        credential_ref: &str,
        new_value: &str,
    ) -> CredentialResult<String> {
        let new_ref = self.store.rotate(credential_ref, new_value).await?;
        if let Some(mut entry) = self.entries.remove(credential_ref) {
            entry.credential_ref = new_ref.clone();
            entry.updated_at = Utc::now().to_rfc3339();
            entry.is_rotated = true;
            self.entries.insert(new_ref.clone(), entry);
        }
        Ok(new_ref)
    }

    /// Revoke a credential.
    ///
    /// # Errors
    /// Returns an error if the credential store is unavailable.
    pub async fn revoke_credential(&mut self, credential_ref: &str) -> CredentialResult<()> {
        let _ = self.store.revoke(credential_ref).await?;
        self.entries.remove(credential_ref);
        Ok(())
    }

    /// Redact a credential value for safe logging.
    pub fn redact_credential(&self, value: &str) -> String {
        self.store.redact(value)
    }

    /// List all credential entry names.
    pub fn list_entries(&self) -> Vec<String> {
        self.entries.values().map(|e| e.name.clone()).collect()
    }
}

impl Default for CredentialManager {
    fn default() -> Self {
        Self::new(Box::new(FailClosedCredentialStore))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn store_credential_fail_closed() {
        let mut manager = CredentialManager::default();
        let result = manager.store_credential("test-key", "secret-value").await;
        assert!(result.is_err());
    }

    #[tokio::test]
    async fn get_credential_fail_closed() {
        let manager = CredentialManager::default();
        let result = manager.get_credential("nonexistent-ref").await;
        assert!(result.is_err());
    }

    #[tokio::test]
    async fn rotate_credential_fail_closed() {
        let mut manager = CredentialManager::default();
        let result = manager.rotate_credential("ref", "new-value").await;
        assert!(result.is_err());
    }

    #[tokio::test]
    async fn revoke_credential_fail_closed() {
        let mut manager = CredentialManager::default();
        let result = manager.revoke_credential("ref").await;
        assert!(result.is_err());
    }

    #[test]
    fn redact_credential() {
        let manager = CredentialManager::default();
        assert_eq!(manager.redact_credential("sk-live-1234567890"), "sk-l****");
        assert_eq!(manager.redact_credential("abc"), "****");
        assert_eq!(manager.redact_credential("short"), "shor****");
    }

    #[test]
    fn list_entries_empty() {
        let manager = CredentialManager::default();
        assert!(manager.list_entries().is_empty());
    }
}

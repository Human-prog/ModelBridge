//! Profile management for ModelBridge core.
//!
//! Ported from Python `modelbridge.core.profiles`.

use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use uuid::Uuid;

/// Result type for profile operations.
pub type ProfileResult<T> = Result<T, ProfileError>;

/// Profile error type.
#[derive(Debug, thiserror::Error)]
pub enum ProfileError {
    #[error("profile not found: {0}")]
    NotFound(String),
    #[error("profile already exists: {0}")]
    AlreadyExists(String),
    #[error("validation error: {0}")]
    Validation(String),
    #[error("tenant isolation violation")]
    TenantIsolation,
}

/// A connection profile.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct ConnectionProfile {
    pub id: String,
    pub tenant_id: String,
    pub name: String,
    pub config: serde_json::Value,
    pub created_at: String,
    pub updated_at: String,
}

impl ConnectionProfile {
    /// Create a new connection profile.
    pub fn new(tenant_id: &str, name: &str, config: serde_json::Value) -> Self {
        let now = Utc::now().to_rfc3339();
        Self {
            id: Uuid::new_v4().to_string(),
            tenant_id: tenant_id.to_string(),
            name: name.to_string(),
            config,
            created_at: now.clone(),
            updated_at: now,
        }
    }

    /// Validate the profile.
    pub fn validate(&self) -> ProfileResult<()> {
        if self.name.is_empty() {
            return Err(ProfileError::Validation(
                "profile name is required".to_string(),
            ));
        }
        if self.tenant_id.is_empty() {
            return Err(ProfileError::Validation(
                "tenant id is required".to_string(),
            ));
        }
        Ok(())
    }
}

/// Profile manager with CRUD operations and tenant isolation.
pub struct ProfileManager {
    profiles: HashMap<String, ConnectionProfile>,
    by_tenant: HashMap<String, Vec<String>>,
}

impl ProfileManager {
    /// Create a new profile manager.
    pub fn new() -> Self {
        Self {
            profiles: HashMap::new(),
            by_tenant: HashMap::new(),
        }
    }

    /// Create a new profile.
    ///
    /// # Errors
    /// Returns ``ProfileError::AlreadyExists`` if a profile with the same name
    /// already exists in the same tenant.
    pub fn create(
        &mut self,
        tenant_id: &str,
        name: &str,
        config: serde_json::Value,
    ) -> ProfileResult<ConnectionProfile> {
        // Check for duplicate name in tenant
        if let Some(profile_ids) = self.by_tenant.get(tenant_id) {
            for pid in profile_ids {
                if let Some(p) = self.profiles.get(pid) {
                    if p.name == name {
                        return Err(ProfileError::AlreadyExists(name.to_string()));
                    }
                }
            }
        }

        let profile = ConnectionProfile::new(tenant_id, name, config);
        profile.validate()?;
        let id = profile.id.clone();
        self.profiles.insert(id.clone(), profile.clone());
        self.by_tenant
            .entry(tenant_id.to_string())
            .or_default()
            .push(id);
        Ok(profile)
    }

    /// Get a profile by ID.
    ///
    /// # Errors
    /// Returns ``ProfileError::NotFound`` if the profile doesn't exist.
    pub fn get(&self, id: &str) -> ProfileResult<&ConnectionProfile> {
        self.profiles
            .get(id)
            .ok_or_else(|| ProfileError::NotFound(id.to_string()))
    }

    /// Get a profile by ID and tenant (enforces tenant isolation).
    ///
    /// # Errors
    /// Returns ``ProfileError::NotFound`` or ``ProfileError::TenantIsolation``.
    pub fn get_by_tenant(&self, id: &str, tenant_id: &str) -> ProfileResult<&ConnectionProfile> {
        let profile = self.get(id)?;
        if profile.tenant_id != tenant_id {
            return Err(ProfileError::TenantIsolation);
        }
        Ok(profile)
    }

    /// List all profiles for a tenant.
    pub fn list_for_tenant(&self, tenant_id: &str) -> Vec<&ConnectionProfile> {
        self.by_tenant
            .get(tenant_id)
            .map(|ids| ids.iter().filter_map(|id| self.profiles.get(id)).collect())
            .unwrap_or_default()
    }

    /// Update a profile.
    ///
    /// # Errors
    /// Returns ``ProfileError::NotFound`` or ``ProfileError::TenantIsolation``.
    pub fn update(
        &mut self,
        id: &str,
        tenant_id: &str,
        name: Option<&str>,
        config: Option<serde_json::Value>,
    ) -> ProfileResult<ConnectionProfile> {
        let profile = self.get_by_tenant(id, tenant_id)?;
        let mut updated = profile.clone();
        if let Some(name) = name {
            updated.name = name.to_string();
        }
        if let Some(config) = config {
            updated.config = config;
        }
        updated.updated_at = Utc::now().to_rfc3339();
        updated.validate()?;
        self.profiles.insert(id.to_string(), updated.clone());
        Ok(updated)
    }

    /// Delete a profile.
    ///
    /// # Errors
    /// Returns ``ProfileError::NotFound`` or ``ProfileError::TenantIsolation``.
    pub fn delete(&mut self, id: &str, tenant_id: &str) -> ProfileResult<()> {
        self.get_by_tenant(id, tenant_id)?;
        self.profiles.remove(id);
        if let Some(ids) = self.by_tenant.get_mut(tenant_id) {
            ids.retain(|pid| pid != id);
        }
        Ok(())
    }
}

impl Default for ProfileManager {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn profile_create_and_get() {
        let mut manager = ProfileManager::new();
        let profile = manager
            .create("tenant-1", "profile-1", json!({"key": "value"}))
            .unwrap();
        assert_eq!(profile.name, "profile-1");
        assert_eq!(profile.tenant_id, "tenant-1");

        let retrieved = manager.get(&profile.id).unwrap();
        assert_eq!(retrieved.id, profile.id);
    }

    #[test]
    fn profile_tenant_isolation() {
        let mut manager = ProfileManager::new();
        let profile = manager.create("tenant-1", "profile-1", json!({})).unwrap();

        // Accessing from different tenant should fail
        let result = manager.get_by_tenant(&profile.id, "tenant-2");
        assert!(result.is_err());

        // Accessing from correct tenant should succeed
        let retrieved = manager.get_by_tenant(&profile.id, "tenant-1").unwrap();
        assert_eq!(retrieved.id, profile.id);
    }

    #[test]
    fn profile_list_for_tenant() {
        let mut manager = ProfileManager::new();
        manager.create("tenant-1", "p1", json!({})).unwrap();
        manager.create("tenant-1", "p2", json!({})).unwrap();
        manager.create("tenant-2", "p3", json!({})).unwrap();

        let tenant1_profiles = manager.list_for_tenant("tenant-1");
        assert_eq!(tenant1_profiles.len(), 2);

        let tenant2_profiles = manager.list_for_tenant("tenant-2");
        assert_eq!(tenant2_profiles.len(), 1);
    }

    #[test]
    fn profile_update() {
        let mut manager = ProfileManager::new();
        let profile = manager
            .create("tenant-1", "p1", json!({"old": true}))
            .unwrap();

        let updated = manager
            .update(
                &profile.id,
                "tenant-1",
                Some("p1-updated"),
                Some(json!({"new": true})),
            )
            .unwrap();
        assert_eq!(updated.name, "p1-updated");
        assert_eq!(updated.config, json!({"new": true}));
    }

    #[test]
    fn profile_delete() {
        let mut manager = ProfileManager::new();
        let profile = manager.create("tenant-1", "p1", json!({})).unwrap();

        manager.delete(&profile.id, "tenant-1").unwrap();
        let result = manager.get(&profile.id);
        assert!(result.is_err());

        // Deleting from wrong tenant should fail
        let profile2 = manager.create("tenant-2", "p2", json!({})).unwrap();
        let result = manager.delete(&profile2.id, "tenant-1");
        assert!(result.is_err());
    }

    #[test]
    fn profile_duplicate_name() {
        let mut manager = ProfileManager::new();
        manager.create("tenant-1", "p1", json!({})).unwrap();
        let result = manager.create("tenant-1", "p1", json!({}));
        assert!(result.is_err());
    }

    #[test]
    fn profile_validation() {
        let mut manager = ProfileManager::new();
        let result = manager.create("tenant-1", "", json!({}));
        assert!(result.is_err());

        let result = manager.create("", "p1", json!({}));
        assert!(result.is_err());
    }

    #[test]
    fn profile_default() {
        let _: ProfileManager = Default::default();
    }
}

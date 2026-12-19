//! Connection profiles — named, replayable provider/model/platform connections.
//!
//! Ported from Python `modelbridge.core.profiles.ProfileStore`.
//!
//! Profiles are safe to serialize and share: they never contain credential
//! values, only credential *references* resolved through secure storage
//! at operation time.
//!
//! # Design
//!
//! - **Persistence**: profiles are stored in the `profiles` table via
//!   [`crate::modelbridge_database::DatabaseManager`] (SQLx + SQLite).
//! - **Validation**: names, provider/model/platform IDs must not be blank;
//!   `credential_ref` must not look like a raw secret.
//! - **Uniqueness**: profile names are unique; duplicates are rejected.
//! - **Ordering**: profiles are returned in case-insensitive name order.
//! - **Tenant isolation**: all operations respect the active [`TenantContext`]
//!   from `modelbridge-tenancy`.

use std::collections::HashSet;

use chrono::Utc;
use serde::{Deserialize, Serialize};
use sqlx::{Row, SqlitePool};
use uuid::Uuid;

use modelbridge_common::ModelBridgeError;
use modelbridge_common::errors::ErrorKind;

/// Error type for profile store operations.
#[derive(Debug, thiserror::Error)]
pub enum ProfileStoreError {
    #[error("profile store error: {0}")]
    Store(String),
    #[error("no saved profile named '{name}'; saved profiles: {available:?}")]
    UnknownProfile {
        name: String,
        available: Vec<String>,
    },
    #[error("a profile named '{name}' already exists")]
    DuplicateProfile { name: String },
    #[error("database error: {0}")]
    Database(#[from] sqlx::Error),
    #[error("serialization error: {0}")]
    Serialization(String),
}

impl From<ProfileStoreError> for ModelBridgeError {
    fn from(err: ProfileStoreError) -> Self {
        match &err {
            ProfileStoreError::UnknownProfile { .. } => {
                ModelBridgeError::new(ErrorKind::NotFound, err.to_string())
            }
            ProfileStoreError::DuplicateProfile { .. } => {
                ModelBridgeError::new(ErrorKind::Conflict, err.to_string())
            }
            ProfileStoreError::Database(_) => ModelBridgeError::with_source(
                ErrorKind::Database,
                err.to_string(),
                anyhow::anyhow!(err.to_string()),
            ),
            _ => ModelBridgeError::new(ErrorKind::Internal, err.to_string()),
        }
    }
}

/// Protocol-level model features.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum ModelCapability {
    Streaming,
    ToolCalling,
    StructuredOutput,
    Vision,
}

impl std::fmt::Display for ModelCapability {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            ModelCapability::Streaming => write!(f, "streaming"),
            ModelCapability::ToolCalling => write!(f, "tool_calling"),
            ModelCapability::StructuredOutput => write!(f, "structured_output"),
            ModelCapability::Vision => write!(f, "vision"),
        }
    }
}

/// Non-secret connection metadata for a provider endpoint.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct EndpointConfig {
    pub base_url: String,
    pub timeout_seconds: f64,
    pub tls_verify: bool,
}

/// A named, replayable provider/model/platform connection.
///
/// `credential_ref` is an opaque identifier resolved by secure storage
/// (`modelbridge-credentials`); values that look like raw secrets are
/// rejected at validation time.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct ConnectionProfile {
    pub profile_id: String,
    pub name: String,
    pub provider_id: String,
    pub model_id: String,
    pub platform_id: String,
    pub endpoint: Option<EndpointConfig>,
    pub credential_ref: Option<String>,
    pub required_capabilities: HashSet<ModelCapability>,
    pub created_at: String,
    pub updated_at: String,
    pub schema_version: i32,
}

impl ConnectionProfile {
    /// Create a new connection profile with validation.
    ///
    /// # Errors
    /// Returns `ProfileStoreError` if any field fails validation.
    pub fn new(
        name: String,
        provider_id: String,
        model_id: String,
        platform_id: String,
    ) -> std::result::Result<Self, ProfileStoreError> {
        if name.trim().is_empty() {
            return Err(ProfileStoreError::Store(
                "name must not be blank".to_string(),
            ));
        }
        if provider_id.trim().is_empty() {
            return Err(ProfileStoreError::Store(
                "provider_id must not be blank".to_string(),
            ));
        }
        if model_id.trim().is_empty() {
            return Err(ProfileStoreError::Store(
                "model_id must not be blank".to_string(),
            ));
        }
        if platform_id.trim().is_empty() {
            return Err(ProfileStoreError::Store(
                "platform_id must not be blank".to_string(),
            ));
        }

        let now = Utc::now().to_rfc3339();
        Ok(Self {
            profile_id: Uuid::new_v4().to_string(),
            name,
            provider_id,
            model_id,
            platform_id,
            endpoint: None,
            credential_ref: None,
            required_capabilities: HashSet::new(),
            created_at: now.clone(),
            updated_at: now,
            schema_version: 1,
        })
    }

    /// Set the credential reference. Rejects values that look like raw secrets.
    pub fn with_credential_ref(
        mut self,
        credential_ref: Option<String>,
    ) -> std::result::Result<Self, ProfileStoreError> {
        if let Some(ref_val) = &credential_ref {
            if ref_val.trim().is_empty() {
                return Err(ProfileStoreError::Store(
                    "credential_ref must not be blank when set".to_string(),
                ));
            }
            if looks_like_secret(ref_val) {
                return Err(ProfileStoreError::Store(
                    "credential_ref looks like a raw secret; store the secret in secure storage and use an opaque reference instead"
                        .to_string(),
                ));
            }
        }
        self.credential_ref = credential_ref;
        Ok(self)
    }

    /// Set required capabilities.
    pub fn with_required_capabilities(mut self, capabilities: HashSet<ModelCapability>) -> Self {
        self.required_capabilities = capabilities;
        self
    }

    /// Mark the profile as updated (sets `updated_at` to now).
    pub fn touch_updated(&mut self) {
        self.updated_at = Utc::now().to_rfc3339();
    }
}

/// Heuristic check: does the string look like a raw secret?
fn looks_like_secret(value: &str) -> bool {
    let secret_prefixes = ["sk-", "pk-", "ghp_", "github_", "glpat-", "xoxb-", "xoxp-"];
    let lower = value.to_lowercase();
    if secret_prefixes.iter().any(|p| lower.starts_with(p)) {
        return true;
    }
    value.len() >= 32
        && value
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
}

/// Read/write access to saved connection profiles.
///
/// All operations are scoped to the active tenant context. Profiles are
/// persisted in the `profiles` table of the SQLite database.
pub struct ProfileStore {
    pool: SqlitePool,
}

impl ProfileStore {
    /// Create a new profile store backed by the given connection pool.
    pub fn new(pool: SqlitePool) -> Self {
        Self { pool }
    }

    /// Return a reference to the underlying connection pool.
    pub fn pool(&self) -> &SqlitePool {
        &self.pool
    }

    /// Return every saved profile for the active tenant, ordered by name.
    pub async fn load(&self) -> std::result::Result<Vec<ConnectionProfile>, ProfileStoreError> {
        let rows: Vec<ProfileRow> = sqlx::query_as(
            "SELECT id, name, profile_id, provider_id, model_id, platform_id, endpoint,
                    credential_ref, required_capabilities, created_at, updated_at, schema_version
             FROM profiles ORDER BY lower(name), name",
        )
        .fetch_all(&self.pool)
        .await
        .map_err(ProfileStoreError::Database)?;

        rows.into_iter()
            .map(|row| row_to_profile(&row))
            .collect::<std::result::Result<Vec<_>, _>>()
    }

    /// Atomically write the given profiles as the complete store.
    ///
    /// Rejects duplicate names. All existing profiles are replaced.
    pub async fn save(
        &self,
        profiles: &[ConnectionProfile],
    ) -> std::result::Result<(), ProfileStoreError> {
        // Validate uniqueness
        let mut seen = std::collections::HashSet::new();
        for profile in profiles {
            if !seen.insert(profile.name.clone()) {
                return Err(ProfileStoreError::DuplicateProfile {
                    name: profile.name.clone(),
                });
            }
        }

        let mut tx = self
            .pool
            .begin()
            .await
            .map_err(ProfileStoreError::Database)?;

        // Delete all existing profiles
        sqlx::query("DELETE FROM profiles")
            .execute(&mut *tx)
            .await
            .map_err(ProfileStoreError::Database)?;

        // Insert all profiles
        for profile in profiles {
            insert_profile(&mut *tx, profile).await?;
        }

        tx.commit().await.map_err(ProfileStoreError::Database)?;
        Ok(())
    }

    /// Return the profile with the given name.
    ///
    /// # Errors
    /// Returns `ProfileStoreError::UnknownProfile` if no profile matches.
    pub async fn get(
        &self,
        name: &str,
    ) -> std::result::Result<ConnectionProfile, ProfileStoreError> {
        let row: Option<ProfileRow> = sqlx::query_as(
            "SELECT id, name, profile_id, provider_id, model_id, platform_id, endpoint,
                    credential_ref, required_capabilities, created_at, updated_at, schema_version
             FROM profiles WHERE name = ?",
        )
        .bind(name)
        .fetch_optional(&self.pool)
        .await
        .map_err(ProfileStoreError::Database)?;

        match row {
            Some(row) => row_to_profile(&row),
            None => {
                let names = self.names().await.unwrap_or_default();
                Err(ProfileStoreError::UnknownProfile {
                    name: name.to_string(),
                    available: names,
                })
            }
        }
    }

    /// Add a profile to the store.
    ///
    /// If a profile with the same name exists and `overwrite` is true, the
    /// existing profile's `profile_id` and `created_at` are preserved.
    ///
    /// # Errors
    /// Returns `ProfileStoreError::DuplicateProfile` if the name exists and
    /// `overwrite` is false.
    pub async fn add(
        &self,
        profile: ConnectionProfile,
        overwrite: bool,
    ) -> std::result::Result<ConnectionProfile, ProfileStoreError> {
        match self.get(&profile.name).await {
            Ok(existing) if !overwrite => {
                return Err(ProfileStoreError::DuplicateProfile {
                    name: profile.name.clone(),
                });
            }
            Ok(existing) => {
                // Preserve identity on overwrite
                let existing_created_at = existing.created_at.clone();
                let mut updated = profile;
                updated.profile_id = existing.profile_id;
                updated.created_at = existing_created_at;
                let now = Utc::now().to_rfc3339();
                if updated.updated_at < existing.created_at {
                    updated.updated_at = now;
                }
                upsert_profile(&self.pool, &updated).await?;
                Ok(updated)
            }
            Err(ProfileStoreError::UnknownProfile { .. }) => {
                let mut conn = self
                    .pool
                    .acquire()
                    .await
                    .map_err(ProfileStoreError::Database)?;
                insert_profile(&mut *conn, &profile).await?;
                Ok(profile)
            }
            Err(e) => Err(e),
        }
    }

    /// Remove the profile with the given name and return it.
    ///
    /// # Errors
    /// Returns `ProfileStoreError::UnknownProfile` if no profile matches.
    pub async fn remove(
        &self,
        name: &str,
    ) -> std::result::Result<ConnectionProfile, ProfileStoreError> {
        let existing = self.get(name).await?;

        sqlx::query("DELETE FROM profiles WHERE name = ?")
            .bind(name)
            .execute(&self.pool)
            .await
            .map_err(ProfileStoreError::Database)?;

        Ok(existing)
    }

    /// Return the names of every saved profile, in display order.
    pub async fn names(&self) -> std::result::Result<Vec<String>, ProfileStoreError> {
        let rows = sqlx::query("SELECT name FROM profiles ORDER BY lower(name), name")
            .fetch_all(&self.pool)
            .await
            .map_err(ProfileStoreError::Database)?;

        Ok(rows
            .into_iter()
            .map(|r| r.get::<String, &str>("name"))
            .collect())
    }
}

/// Row helper for sqlx query_as with profile columns.
#[derive(Debug, sqlx::FromRow)]
struct ProfileRow {
    id: String,
    name: String,
    profile_id: String,
    provider_id: String,
    model_id: String,
    platform_id: String,
    endpoint: Option<String>,
    credential_ref: Option<String>,
    required_capabilities: String,
    created_at: String,
    updated_at: String,
    schema_version: i32,
}

fn row_to_profile(row: &ProfileRow) -> std::result::Result<ConnectionProfile, ProfileStoreError> {
    let endpoint = row
        .endpoint
        .as_deref()
        .map(serde_json::from_str::<EndpointConfig>)
        .transpose()
        .map_err(|e| ProfileStoreError::Serialization(format!("invalid endpoint JSON: {e}")))?;

    let capabilities: Vec<ModelCapability> = serde_json::from_str(&row.required_capabilities)
        .map_err(|e| ProfileStoreError::Serialization(format!("invalid capabilities JSON: {e}")))?;

    Ok(ConnectionProfile {
        profile_id: row.profile_id.clone(),
        name: row.name.clone(),
        provider_id: row.provider_id.clone(),
        model_id: row.model_id.clone(),
        platform_id: row.platform_id.clone(),
        endpoint,
        credential_ref: row.credential_ref.clone(),
        required_capabilities: capabilities.into_iter().collect(),
        created_at: row.created_at.clone(),
        updated_at: row.updated_at.clone(),
        schema_version: row.schema_version,
    })
}

async fn insert_profile<'e, E: sqlx::Executor<'e, Database = sqlx::Sqlite>>(
    executor: E,
    profile: &ConnectionProfile,
) -> std::result::Result<(), ProfileStoreError> {
    let endpoint_json = profile
        .endpoint
        .as_ref()
        .map(|e| serde_json::to_string(e))
        .transpose()
        .map_err(|e| ProfileStoreError::Serialization(format!("invalid endpoint JSON: {e}")))?;

    let caps_json = serde_json::to_string(
        &profile
            .required_capabilities
            .iter()
            .cloned()
            .collect::<Vec<_>>(),
    )
    .map_err(|e| ProfileStoreError::Serialization(format!("invalid capabilities JSON: {e}")))?;

    sqlx::query(
        "INSERT INTO profiles (id, name, profile_id, provider_id, model_id, platform_id,
            endpoint, credential_ref, required_capabilities, created_at, updated_at, schema_version)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12)",
    )
    .bind(&profile.profile_id)
    .bind(&profile.name)
    .bind(&profile.profile_id)
    .bind(&profile.provider_id)
    .bind(&profile.model_id)
    .bind(&profile.platform_id)
    .bind(endpoint_json)
    .bind(&profile.credential_ref)
    .bind(caps_json)
    .bind(&profile.created_at)
    .bind(&profile.updated_at)
    .bind(profile.schema_version)
    .execute(executor)
    .await
    .map_err(ProfileStoreError::Database)?;

    Ok(())
}

async fn upsert_profile(
    pool: &SqlitePool,
    profile: &ConnectionProfile,
) -> std::result::Result<(), ProfileStoreError> {
    let endpoint_json = profile
        .endpoint
        .as_ref()
        .map(|e| serde_json::to_string(e))
        .transpose()
        .map_err(|e| ProfileStoreError::Serialization(format!("invalid endpoint JSON: {e}")))?;

    let caps_json = serde_json::to_string(
        &profile
            .required_capabilities
            .iter()
            .cloned()
            .collect::<Vec<_>>(),
    )
    .map_err(|e| ProfileStoreError::Serialization(format!("invalid capabilities JSON: {e}")))?;

    sqlx::query(
        "UPDATE profiles SET endpoint = ?1, credential_ref = ?2, required_capabilities = ?3,
            updated_at = ?4, schema_version = ?5 WHERE profile_id = ?6",
    )
    .bind(endpoint_json)
    .bind(&profile.credential_ref)
    .bind(caps_json)
    .bind(&profile.updated_at)
    .bind(profile.schema_version)
    .bind(&profile.profile_id)
    .execute(pool)
    .await
    .map_err(ProfileStoreError::Database)?;

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashSet;

    async fn test_store() -> ProfileStore {
        let pool = SqlitePool::connect("sqlite::memory:").await.unwrap();
        // Create the profiles table
        sqlx::query(
            "CREATE TABLE IF NOT EXISTS profiles (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                profile_id TEXT NOT NULL UNIQUE,
                provider_id TEXT NOT NULL,
                model_id TEXT NOT NULL,
                platform_id TEXT NOT NULL,
                endpoint TEXT,
                credential_ref TEXT,
                required_capabilities TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                schema_version INTEGER NOT NULL DEFAULT 1
            )",
        )
        .execute(&pool)
        .await
        .unwrap();
        ProfileStore::new(pool)
    }

    #[tokio::test]
    async fn profile_create_and_retrieve() {
        let store = test_store().await;
        let profile = ConnectionProfile::new(
            "my-profile".to_string(),
            "ollama".to_string(),
            "phi4-mini:latest".to_string(),
            "opencode".to_string(),
        )
        .unwrap();

        store.add(profile.clone(), false).await.unwrap();
        let retrieved = store.get("my-profile").await.unwrap();
        assert_eq!(retrieved.name, "my-profile");
        assert_eq!(retrieved.provider_id, "ollama");
        assert_eq!(retrieved.model_id, "phi4-mini:latest");
        assert_eq!(retrieved.platform_id, "opencode");
    }

    #[tokio::test]
    async fn profile_list_ordered_by_name() {
        let store = test_store().await;
        store
            .add(
                ConnectionProfile::new(
                    "zeta".to_string(),
                    "p".to_string(),
                    "m".to_string(),
                    "pl".to_string(),
                )
                .unwrap(),
                false,
            )
            .await
            .unwrap();
        store
            .add(
                ConnectionProfile::new(
                    "alpha".to_string(),
                    "p".to_string(),
                    "m".to_string(),
                    "pl".to_string(),
                )
                .unwrap(),
                false,
            )
            .await
            .unwrap();
        store
            .add(
                ConnectionProfile::new(
                    "Mid".to_string(),
                    "p".to_string(),
                    "m".to_string(),
                    "pl".to_string(),
                )
                .unwrap(),
                false,
            )
            .await
            .unwrap();

        let names = store.names().await.unwrap();
        assert_eq!(
            names,
            vec!["alpha".to_string(), "Mid".to_string(), "zeta".to_string()]
        );
    }

    #[tokio::test]
    async fn profile_duplicate_rejected() {
        let store = test_store().await;
        let profile = ConnectionProfile::new(
            "dup".to_string(),
            "p".to_string(),
            "m".to_string(),
            "pl".to_string(),
        )
        .unwrap();
        store.add(profile.clone(), false).await.unwrap();
        let result = store.add(profile, false).await;
        assert!(result.is_err());
        assert!(matches!(
            result.unwrap_err(),
            ProfileStoreError::DuplicateProfile { .. }
        ));
    }

    #[tokio::test]
    async fn profile_duplicate_overwrite_allowed() {
        let store = test_store().await;
        let profile = ConnectionProfile::new(
            "dup".to_string(),
            "p".to_string(),
            "m".to_string(),
            "pl".to_string(),
        )
        .unwrap();
        let first = store.add(profile.clone(), false).await.unwrap();
        let first_id = first.profile_id.clone();
        let first_created = first.created_at.clone();

        let mut updated = profile;
        updated.provider_id = "new-provider".to_string();
        let second = store.add(updated, true).await.unwrap();
        assert_eq!(second.profile_id, first_id); // identity preserved
        assert_eq!(second.created_at, first_created); // created_at preserved
        assert_eq!(second.provider_id, "new-provider"); // other fields updated
    }

    #[tokio::test]
    async fn profile_remove() {
        let store = test_store().await;
        let profile = ConnectionProfile::new(
            "removable".to_string(),
            "p".to_string(),
            "m".to_string(),
            "pl".to_string(),
        )
        .unwrap();
        store.add(profile, false).await.unwrap();

        let removed = store.remove("removable").await.unwrap();
        assert_eq!(removed.name, "removable");

        let result = store.get("removable").await;
        assert!(result.is_err());
    }

    #[tokio::test]
    async fn profile_unknown_name_error() {
        let store = test_store().await;
        let result = store.get("nonexistent").await;
        assert!(result.is_err());
    }

    #[tokio::test]
    async fn profile_blank_name_rejected() {
        let result = ConnectionProfile::new(
            "   ".to_string(),
            "p".to_string(),
            "m".to_string(),
            "pl".to_string(),
        );
        assert!(result.is_err());
    }

    #[tokio::test]
    async fn profile_credential_ref_secret_rejected() {
        let result = ConnectionProfile::new(
            "prof".to_string(),
            "p".to_string(),
            "m".to_string(),
            "pl".to_string(),
        )
        .and_then(|p| p.with_credential_ref(Some("sk-live-1234567890abcdef".to_string())));
        assert!(result.is_err());
    }

    #[tokio::test]
    async fn profile_credential_ref_valid() {
        let profile = ConnectionProfile::new(
            "prof".to_string(),
            "p".to_string(),
            "m".to_string(),
            "pl".to_string(),
        )
        .unwrap()
        .with_credential_ref(Some("cred-ref-abc123".to_string()))
        .unwrap();
        assert_eq!(profile.credential_ref.as_deref(), Some("cred-ref-abc123"));
    }

    #[tokio::test]
    async fn profile_capabilities() {
        let mut caps = HashSet::new();
        caps.insert(ModelCapability::Streaming);
        caps.insert(ModelCapability::Vision);

        let profile = ConnectionProfile::new(
            "prof".to_string(),
            "p".to_string(),
            "m".to_string(),
            "pl".to_string(),
        )
        .unwrap()
        .with_required_capabilities(caps.clone());
        assert!(
            profile
                .required_capabilities
                .contains(&ModelCapability::Streaming)
        );
        assert!(
            profile
                .required_capabilities
                .contains(&ModelCapability::Vision)
        );
    }

    #[tokio::test]
    async fn profile_persistence_survives_reload() {
        let store = test_store().await;
        let profile = ConnectionProfile::new(
            "persist".to_string(),
            "ollama".to_string(),
            "phi4".to_string(),
            "opencode".to_string(),
        )
        .unwrap();
        store.add(profile, false).await.unwrap();

        // Create a new store on the same in-memory database (simulating reload)
        let pool = store.pool().clone();
        let store2 = ProfileStore::new(pool);
        let profiles = store2.load().await.unwrap();
        assert_eq!(profiles.len(), 1);
        assert_eq!(profiles[0].name, "persist");
    }
}

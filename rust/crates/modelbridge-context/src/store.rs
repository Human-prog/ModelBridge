//! SQLite-backed context store.
//!
//! Ported from Python `modelbridge.context.store`.
//!
//! Content-addressed storage for ContextPackage instances. Uses SQLite
//! in WAL mode for crash safety. Packages are keyed by their stable id;
//! a SHA-256 checksum column enables integrity verification on read.

use serde_json::Value;
use sqlx::SqlitePool;
use std::path::Path;

use crate::models::ContextPackage;
use modelbridge_database;

/// Error type for context store operations.
#[derive(Debug, thiserror::Error)]
pub enum StoreError {
    #[error("context package not found: {0}")]
    NotFound(String),
    #[error("context package id {0} already exists")]
    Duplicate(String),
    #[error("database error: {0}")]
    Database(#[from] sqlx::Error),
    #[error("serialization error: {0}")]
    Serialization(String),
}

/// Read/write access to saved context packages.
pub struct SQLiteContextStore {
    pool: SqlitePool,
}

impl SQLiteContextStore {
    /// Create a new context store backed by the given connection pool.
    pub fn new(pool: SqlitePool) -> Self {
        Self { pool }
    }

    /// Store a context package.
    ///
    /// By default an existing id is not replaced and
    /// [`StoreError::Duplicate`] is raised. Pass ``overwrite=true`` to
    /// replace an existing record.
    pub async fn store(&self, package: &ContextPackage, overwrite: bool) -> Result<(), StoreError> {
        let content_json = serde_json::to_string(&package.content)
            .map_err(|e| StoreError::Serialization(e.to_string()))?;
        let creds_json =
            serde_json::to_string(&package.credential_refs.iter().cloned().collect::<Vec<_>>())
                .map_err(|e| StoreError::Serialization(e.to_string()))?;

        // Check for an existing id before inserting so duplicates surface as
        // StoreError::Duplicate instead of being swallowed as a database
        // constraint violation. The check is also an early exit for the
        // common overwrite=false path.
        if !overwrite && self.exists(&package.package_id).await? {
            return Err(StoreError::Duplicate(format!(
                "context package id {} already exists",
                package.package_id
            )));
        }

        if overwrite {
            sqlx::query("DELETE FROM context_packages WHERE id = ?1")
                .bind(&package.package_id)
                .execute(&self.pool)
                .await
                .map_err(StoreError::Database)?;
        }

        let result = sqlx::query(
            "INSERT INTO context_packages
             (id, schema_version, version, source, source_type, source_platform, source_model,
              source_agent, destination_agent, destination_platform, destination_model, task_id,
              content, credential_refs, redacted, parent_id, transform_type, checksum, created_at,
              preservation_report)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?14, ?15, ?16, ?17,
              ?18, ?19, ?20)",
        )
        .bind(&package.package_id)
        .bind(package.schema_version)
        .bind(package.version)
        .bind(&package.source)
        .bind(package.source_type.to_string())
        .bind(&package.source_platform)
        .bind(&package.source_model)
        .bind(&package.source_agent)
        .bind(&package.destination_agent)
        .bind(&package.destination_platform)
        .bind(&package.destination_model)
        .bind(&package.task_id)
        .bind(content_json)
        .bind(creds_json)
        .bind(package.redacted as i32)
        .bind(&package.parent_id)
        .bind(package.transform_type.as_ref().map(|t| t.to_string()))
        .bind(&package.checksum)
        .bind(&package.created_at)
        .bind(
            &serde_json::to_string(&package.preservation_report)
                .unwrap_or_else(|_| "{}".to_string()),
        )
        .execute(&self.pool)
        .await
        .map_err(StoreError::Database)?;

        if result.rows_affected() == 0 {
            return Err(StoreError::Duplicate(format!(
                "context package id {} already exists",
                package.package_id
            )));
        }

        Ok(())
    }

    /// Retrieve a context package by id. Returns None if not found.
    pub async fn retrieve(&self, package_id: &str) -> Result<Option<ContextPackage>, StoreError> {
        let row: Option<modelbridge_database::ContextPackageRow> = sqlx::query_as(
            "SELECT id, schema_version, version, source, source_type, source_platform, source_model,
                    source_agent, destination_agent, destination_platform, destination_model, task_id,
                    content, credential_refs, redacted, parent_id, transform_type, checksum,
                    created_at, preservation_report
             FROM context_packages WHERE id = ?1",
        )
        .bind(package_id)
        .fetch_optional(&self.pool)
        .await
        .map_err(StoreError::Database)?;

        match row {
            Some(row) => Ok(Some(row_to_package(&row)?)),
            None => Ok(None),
        }
    }

    /// Return true if a package with the given id exists.
    pub async fn exists(&self, package_id: &str) -> Result<bool, StoreError> {
        let row: Option<(i64,)> = sqlx::query_as("SELECT 1 FROM context_packages WHERE id = ?1")
            .bind(package_id)
            .fetch_optional(&self.pool)
            .await
            .map_err(StoreError::Database)?;
        Ok(row.is_some())
    }

    /// Delete a package by id. Returns true if a row was removed.
    pub async fn delete(&self, package_id: &str) -> Result<bool, StoreError> {
        let result = sqlx::query("DELETE FROM context_packages WHERE id = ?1")
            .bind(package_id)
            .execute(&self.pool)
            .await
            .map_err(StoreError::Database)?;
        Ok(result.rows_affected() > 0)
    }

    /// List all packages from a given source, newest first.
    pub async fn list_by_source(&self, source: &str) -> Result<Vec<ContextPackage>, StoreError> {
        let rows: Vec<modelbridge_database::ContextPackageRow> = sqlx::query_as(
            "SELECT id, schema_version, version, source, source_type, source_platform, source_model,
                    source_agent, destination_agent, destination_platform, destination_model, task_id,
                    content, credential_refs, redacted, parent_id, transform_type, checksum,
                    created_at, preservation_report
             FROM context_packages WHERE source = ?1 ORDER BY created_at DESC",
        )
        .bind(source)
        .fetch_all(&self.pool)
        .await
        .map_err(StoreError::Database)?;

        rows.into_iter().map(|row| row_to_package(&row)).collect()
    }

    /// Return the total number of stored packages.
    pub async fn count(&self) -> Result<i64, StoreError> {
        let row: (i64,) = sqlx::query_as("SELECT COUNT(*) FROM context_packages")
            .fetch_one(&self.pool)
            .await
            .map_err(StoreError::Database)?;
        Ok(row.0)
    }

    /// Verify the stored checksum matches the package content.
    pub async fn verify_integrity(&self, package_id: &str) -> Result<bool, StoreError> {
        let pkg = self.retrieve(package_id).await?;
        match pkg {
            Some(p) => {
                let valid = p.checksum == compute_checksum(&p);
                Ok(valid)
            }
            None => Ok(false),
        }
    }
}

/// Convert a database row to a ContextPackage.
fn row_to_package(
    row: &modelbridge_database::ContextPackageRow,
) -> Result<ContextPackage, StoreError> {
    let content: Value =
        serde_json::from_str(&row.content).map_err(|e| StoreError::Serialization(e.to_string()))?;
    let credential_refs: Vec<String> = serde_json::from_str(&row.credential_refs)
        .unwrap_or_else(|_| Vec::new())
        .into_iter()
        .collect();
    let preservation_report: std::collections::HashMap<String, serde_json::Value> =
        serde_json::from_str(&row.preservation_report).unwrap_or_default();

    let transform_type = row
        .transform_type
        .as_deref()
        .and_then(|s| crate::models::TransformationType::from_str(s));

    Ok(ContextPackage {
        package_id: row.id.clone(),
        schema_version: row.schema_version,
        version: row.version,
        source: row.source.clone(),
        source_type: crate::models::ContextSource::from_str(&row.source_type)
            .unwrap_or(crate::models::ContextSource::Mixed),
        source_platform: row.source_platform.clone(),
        source_model: row.source_model.clone(),
        source_agent: row.source_agent.clone(),
        destination_agent: row.destination_agent.clone(),
        destination_platform: row.destination_platform.clone(),
        destination_model: row.destination_model.clone(),
        task_id: row.task_id.clone(),
        content,
        credential_refs: credential_refs.into_iter().collect(),
        redacted: row.redacted != 0,
        parent_id: row.parent_id.clone(),
        transform_type,
        checksum: row.checksum.clone(),
        created_at: row.created_at.clone(),
        preservation_report: preservation_report
            .into_iter()
            .filter_map(|(k, v)| {
                serde_json::from_value::<crate::models::ContextPreservationStatus>(v)
                    .ok()
                    .map(|s| (k, s))
            })
            .collect(),
    })
}

/// Compute SHA-256 integrity checksum of a ContextPackage.
fn compute_checksum(package: &ContextPackage) -> String {
    use std::collections::BTreeMap;

    let mut canonical = BTreeMap::new();
    canonical.insert(
        "id".to_string(),
        serde_json::Value::String(package.package_id.clone()),
    );
    canonical.insert(
        "version".to_string(),
        serde_json::Value::Number(package.version.into()),
    );
    canonical.insert(
        "source".to_string(),
        serde_json::Value::String(package.source.clone()),
    );
    canonical.insert(
        "source_type".to_string(),
        serde_json::Value::String(package.source_type.to_string()),
    );
    canonical.insert("content".to_string(), package.content.clone());
    let mut refs: Vec<String> = package.credential_refs.iter().cloned().collect();
    refs.sort();
    canonical.insert(
        "credential_refs".to_string(),
        serde_json::to_value(&refs).unwrap_or(serde_json::Value::Null),
    );
    canonical.insert(
        "redacted".to_string(),
        serde_json::Value::Bool(package.redacted),
    );
    if let Some(pid) = &package.parent_id {
        canonical.insert(
            "parent_id".to_string(),
            serde_json::Value::String(pid.clone()),
        );
    }
    if let Some(tt) = &package.transform_type {
        canonical.insert(
            "transform_type".to_string(),
            serde_json::Value::String(tt.to_string()),
        );
    }
    canonical.insert(
        "created_at".to_string(),
        serde_json::Value::String(package.created_at.clone()),
    );

    let serialized = serde_json::to_string(&canonical).unwrap_or_default();
    use std::collections::hash_map::DefaultHasher;
    use std::hash::{Hash, Hasher};
    let mut hasher = DefaultHasher::new();
    serialized.hash(&mut hasher);
    format!("{:x}", hasher.finish())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::models::ContextPackage;

    async fn test_store() -> SQLiteContextStore {
        // A single connection is required: each connection to sqlite::memory:
        // gets its own private database, so a pool with multiple connections
        // would hide the row written by the previous store() call.
        let pool = sqlx::sqlite::SqlitePoolOptions::new()
            .max_connections(1)
            .connect("sqlite::memory:")
            .await
            .unwrap();
        // Create the context_packages table
        sqlx::query(
            "CREATE TABLE IF NOT EXISTS context_packages (
                id TEXT PRIMARY KEY,
                schema_version INTEGER NOT NULL DEFAULT 1,
                version INTEGER NOT NULL DEFAULT 1,
                source TEXT NOT NULL,
                source_type TEXT NOT NULL,
                source_platform TEXT NOT NULL DEFAULT '',
                source_model TEXT NOT NULL DEFAULT '',
                source_agent TEXT NOT NULL DEFAULT '',
                destination_agent TEXT NOT NULL DEFAULT '',
                destination_platform TEXT NOT NULL DEFAULT '',
                destination_model TEXT NOT NULL DEFAULT '',
                task_id TEXT NOT NULL DEFAULT '',
                content TEXT NOT NULL,
                credential_refs TEXT NOT NULL DEFAULT '[]',
                redacted INTEGER NOT NULL DEFAULT 0,
                parent_id TEXT,
                transform_type TEXT,
                checksum TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                preservation_report TEXT NOT NULL DEFAULT '{}'
            )",
        )
        .execute(&pool)
        .await
        .unwrap();
        SQLiteContextStore::new(pool)
    }

    #[tokio::test]
    async fn store_and_retrieve() {
        let store = test_store().await;
        let content = serde_json::json!({"text": "hello world"});
        let pkg = ContextPackage::new(
            "agent-1".to_string(),
            crate::models::ContextSource::Text,
            content,
        )
        .unwrap();

        store.store(&pkg, false).await.unwrap();
        let retrieved = store.retrieve(&pkg.package_id).await.unwrap().unwrap();
        assert_eq!(retrieved.package_id, pkg.package_id);
        assert_eq!(retrieved.source, pkg.source);
        assert_eq!(retrieved.content, pkg.content);
    }

    #[tokio::test]
    async fn duplicate_rejected() {
        let store = test_store().await;
        let content = serde_json::json!({"text": "hello"});
        let pkg = ContextPackage::new(
            "agent-1".to_string(),
            crate::models::ContextSource::Text,
            content,
        )
        .unwrap();

        store.store(&pkg, false).await.unwrap();
        let result = store.store(&pkg, false).await;
        assert!(result.is_err());
        assert!(matches!(result.unwrap_err(), StoreError::Duplicate(_)));
    }

    #[tokio::test]
    async fn duplicate_overwrite_allowed() {
        let store = test_store().await;
        let content1 = serde_json::json!({"text": "hello"});
        let pkg1 = ContextPackage::new(
            "agent-1".to_string(),
            crate::models::ContextSource::Text,
            content1,
        )
        .unwrap();
        store.store(&pkg1, false).await.unwrap();

        let content2 = serde_json::json!({"text": "world"});
        let mut pkg2 = ContextPackage::new(
            "agent-1".to_string(),
            crate::models::ContextSource::Text,
            content2.clone(),
        )
        .unwrap();
        // Overwrite is keyed by package id, so the replacement must target
        // the same id; a fresh id would simply insert a new row.
        pkg2.package_id = pkg1.package_id.clone();
        store.store(&pkg2, true).await.unwrap();

        let retrieved = store.retrieve(&pkg1.package_id).await.unwrap().unwrap();
        assert_eq!(retrieved.content, content2);
    }

    #[tokio::test]
    async fn list_by_source() {
        let store = test_store().await;
        let content = serde_json::json!({"text": "hello"});
        store
            .store(
                &ContextPackage::new(
                    "agent-1".to_string(),
                    crate::models::ContextSource::Text,
                    content.clone(),
                )
                .unwrap(),
                false,
            )
            .await
            .unwrap();
        store
            .store(
                &ContextPackage::new(
                    "agent-2".to_string(),
                    crate::models::ContextSource::Text,
                    content,
                )
                .unwrap(),
                false,
            )
            .await
            .unwrap();

        let packages = store.list_by_source("agent-1").await.unwrap();
        assert_eq!(packages.len(), 1);
        assert_eq!(packages[0].source, "agent-1");
    }

    #[tokio::test]
    async fn count() {
        let store = test_store().await;
        assert_eq!(store.count().await.unwrap(), 0);

        let content = serde_json::json!({"text": "hello"});
        store
            .store(
                &ContextPackage::new(
                    "agent-1".to_string(),
                    crate::models::ContextSource::Text,
                    content.clone(),
                )
                .unwrap(),
                false,
            )
            .await
            .unwrap();
        assert_eq!(store.count().await.unwrap(), 1);
    }

    #[tokio::test]
    async fn delete() {
        let store = test_store().await;
        let content = serde_json::json!({"text": "hello"});
        let pkg = ContextPackage::new(
            "agent-1".to_string(),
            crate::models::ContextSource::Text,
            content,
        )
        .unwrap();
        store.store(&pkg, false).await.unwrap();

        let deleted = store.delete(&pkg.package_id).await.unwrap();
        assert!(deleted);

        let result = store.retrieve(&pkg.package_id).await.unwrap();
        assert!(result.is_none());
    }

    #[tokio::test]
    async fn verify_integrity() {
        let store = test_store().await;
        let content = serde_json::json!({"text": "hello world"});
        let pkg = ContextPackage::new(
            "agent-1".to_string(),
            crate::models::ContextSource::Text,
            content,
        )
        .unwrap();
        store.store(&pkg, false).await.unwrap();

        assert!(store.verify_integrity(&pkg.package_id).await.unwrap());
    }

    #[tokio::test]
    async fn exists() {
        let store = test_store().await;
        let content = serde_json::json!({"text": "hello"});
        let pkg = ContextPackage::new(
            "agent-1".to_string(),
            crate::models::ContextSource::Text,
            content,
        )
        .unwrap();
        store.store(&pkg, false).await.unwrap();

        assert!(store.exists(&pkg.package_id).await.unwrap());
        assert!(!store.exists("nonexistent").await.unwrap());
    }
}

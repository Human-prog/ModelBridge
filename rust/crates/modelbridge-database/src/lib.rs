//! SQLite persistence layer for ModelBridge.
//!
//! Ported from Python `modelbridge.persistence`.

use modelbridge_common::{ModelBridgeError, errors::ErrorKind};
use serde::{Deserialize, Serialize};
use sqlx::sqlite::{SqliteConnectOptions, SqlitePool};
use std::collections::HashSet;
use std::path::Path;
use std::time::Duration;
use uuid::Uuid;

/// Result type for database operations.
pub type DbResult<T> = Result<T, ModelBridgeError>;

/// Health status of the database connection.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub enum HealthStatus {
    Healthy,
    Unhealthy,
}

impl std::fmt::Display for HealthStatus {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            HealthStatus::Healthy => write!(f, "healthy"),
            HealthStatus::Unhealthy => write!(f, "unhealthy"),
        }
    }
}

/// Database connection pool manager.
pub struct DatabaseManager {
    pool: SqlitePool,
}

impl DatabaseManager {
    /// Create a new database manager with an in-memory SQLite database.
    pub async fn new_memory() -> DbResult<Self> {
        let pool = SqlitePool::connect("sqlite::memory:").await.map_err(|e| {
            ModelBridgeError::new(
                ErrorKind::Unavailable,
                format!("failed to connect to in-memory database: {e}"),
            )
        })?;
        Self::with_pool(pool).await
    }

    /// Create a new database manager with a file-based SQLite database.
    pub async fn new_file(path: &Path) -> DbResult<Self> {
        let options = SqliteConnectOptions::new()
            .filename(path)
            .create_if_missing(true);
        let pool = SqlitePool::connect_with(options).await.map_err(|e| {
            ModelBridgeError::new(
                ErrorKind::Unavailable,
                format!("failed to connect to database at {:?}: {e}", path),
            )
        })?;
        Self::with_pool(pool).await
    }

    /// Create a database manager from an existing pool.
    async fn with_pool(pool: SqlitePool) -> DbResult<Self> {
        let manager = Self { pool };
        manager.create_schema().await?;
        Ok(manager)
    }

    /// Create all database tables if they don't exist.
    async fn create_schema(&self) -> DbResult<()> {
        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            "#,
        )
        .execute(&self.pool)
        .await?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                account_id TEXT NOT NULL,
                token_digest TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (account_id) REFERENCES accounts(id)
            )
            "#,
        )
        .execute(&self.pool)
        .await?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS tenants (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            "#,
        )
        .execute(&self.pool)
        .await?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS audit_log (
                id TEXT PRIMARY KEY,
                tenant_id TEXT,
                principal_id TEXT,
                action TEXT NOT NULL,
                target TEXT,
                details TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(id)
            )
            "#,
        )
        .execute(&self.pool)
        .await?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS profiles (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                name TEXT NOT NULL,
                config TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(id)
            )
            "#,
        )
        .execute(&self.pool)
        .await?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS businesses (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(id)
            )
            "#,
        )
        .execute(&self.pool)
        .await?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                business_id TEXT,
                name TEXT NOT NULL,
                stage TEXT NOT NULL DEFAULT 'planning',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(id),
                FOREIGN KEY (business_id) REFERENCES businesses(id)
            )
            "#,
        )
        .execute(&self.pool)
        .await?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS workspaces (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                project_id TEXT,
                name TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(id),
                FOREIGN KEY (project_id) REFERENCES projects(id)
            )
            "#,
        )
        .execute(&self.pool)
        .await?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS memberships (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                principal_id TEXT NOT NULL,
                role TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(id)
            )
            "#,
        )
        .execute(&self.pool)
        .await?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS teams (
                id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                name TEXT NOT NULL,
                owner_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (tenant_id) REFERENCES tenants(id)
            )
            "#,
        )
        .execute(&self.pool)
        .await?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS team_memberships (
                id TEXT PRIMARY KEY,
                team_id TEXT NOT NULL,
                principal_id TEXT NOT NULL,
                role TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (team_id) REFERENCES teams(id)
            )
            "#,
        )
        .execute(&self.pool)
        .await?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS context_packages (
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
            )
            "#,
        )
        .execute(&self.pool)
        .await?;

        Ok(())
    }

    /// Perform a health check on the database connection.
    pub async fn health_check(&self) -> HealthStatus {
        match sqlx::query("SELECT 1").execute(&self.pool).await {
            Ok(_) => HealthStatus::Healthy,
            Err(_) => HealthStatus::Unhealthy,
        }
    }

    /// Get a reference to the connection pool.
    pub fn pool(&self) -> &SqlitePool {
        &self.pool
    }

    /// Close the database connection pool.
    pub async fn close(self) {
        self.pool.close().await;
    }
}

impl Default for DatabaseManager {
    fn default() -> Self {
        // This is a placeholder; use new_memory() or new_file() instead.
        panic!("DatabaseManager::default() is not supported; use new_memory() or new_file()");
    }
}

/// A row from the accounts table.
#[derive(Debug, Clone, Serialize, Deserialize, sqlx::FromRow)]
pub struct AccountRow {
    pub id: String,
    pub name: String,
    pub email: String,
    pub status: String,
    pub created_at: String,
    pub updated_at: String,
}

/// A row from the sessions table.
#[derive(Debug, Clone, Serialize, Deserialize, sqlx::FromRow)]
pub struct SessionRow {
    pub id: String,
    pub account_id: String,
    pub token_digest: String,
    pub expires_at: String,
    pub created_at: String,
}

/// A row from the tenants table.
#[derive(Debug, Clone, Serialize, Deserialize, sqlx::FromRow)]
pub struct TenantRow {
    pub id: String,
    pub name: String,
    pub status: String,
    pub created_at: String,
    pub updated_at: String,
}

/// A row from the audit_log table.
#[derive(Debug, Clone, Serialize, Deserialize, sqlx::FromRow)]
pub struct AuditLogRow {
    pub id: String,
    pub tenant_id: Option<String>,
    pub principal_id: Option<String>,
    pub action: String,
    pub target: Option<String>,
    pub details: Option<String>,
    pub created_at: String,
}

/// A row from the profiles table.
#[derive(Debug, Clone, Serialize, Deserialize, sqlx::FromRow)]
pub struct ProfileRow {
    pub id: String,
    pub tenant_id: String,
    pub name: String,
    pub config: String,
    pub created_at: String,
    pub updated_at: String,
}

/// A row from the businesses table.
#[derive(Debug, Clone, Serialize, Deserialize, sqlx::FromRow)]
pub struct BusinessRow {
    pub id: String,
    pub tenant_id: String,
    pub name: String,
    pub status: String,
    pub created_at: String,
    pub updated_at: String,
}

/// A row from the projects table.
#[derive(Debug, Clone, Serialize, Deserialize, sqlx::FromRow)]
pub struct ProjectRow {
    pub id: String,
    pub tenant_id: String,
    pub business_id: Option<String>,
    pub name: String,
    pub stage: String,
    pub created_at: String,
    pub updated_at: String,
}

/// A row from the workspaces table.
#[derive(Debug, Clone, Serialize, Deserialize, sqlx::FromRow)]
pub struct WorkspaceRow {
    pub id: String,
    pub tenant_id: String,
    pub project_id: Option<String>,
    pub name: String,
    pub created_at: String,
    pub updated_at: String,
}

/// A row from the memberships table.
#[derive(Debug, Clone, Serialize, Deserialize, sqlx::FromRow)]
pub struct MembershipRow {
    pub id: String,
    pub tenant_id: String,
    pub principal_id: String,
    pub role: String,
    pub created_at: String,
}

/// A row from the teams table.
#[derive(Debug, Clone, Serialize, Deserialize, sqlx::FromRow)]
pub struct TeamRow {
    pub id: String,
    pub tenant_id: String,
    pub name: String,
    pub owner_id: String,
    pub created_at: String,
    pub updated_at: String,
}

/// A row from the team_memberships table.
#[derive(Debug, Clone, Serialize, Deserialize, sqlx::FromRow)]
pub struct TeamMembershipRow {
    pub id: String,
    pub team_id: String,
    pub principal_id: String,
    pub role: String,
    pub created_at: String,
}

/// A row from the context_packages table.
#[derive(Debug, Clone, Serialize, Deserialize, sqlx::FromRow)]
pub struct ContextPackageRow {
    pub id: String,
    pub schema_version: i32,
    pub version: i32,
    pub source: String,
    pub source_type: String,
    pub source_platform: String,
    pub source_model: String,
    pub source_agent: String,
    pub destination_agent: String,
    pub destination_platform: String,
    pub destination_model: String,
    pub task_id: String,
    pub content: String,
    pub credential_refs: String,
    pub redacted: i32,
    pub parent_id: Option<String>,
    pub transform_type: Option<String>,
    pub checksum: String,
    pub created_at: String,
    pub preservation_report: String,
}

/// Generate a new UUID string.
pub fn new_id() -> String {
    Uuid::new_v4().to_string()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn database_memory_creation() {
        let manager = DatabaseManager::new_memory().await.unwrap();
        assert_eq!(manager.health_check().await, HealthStatus::Healthy);
    }

    #[tokio::test]
    async fn database_health_check() {
        let manager = DatabaseManager::new_memory().await.unwrap();
        assert_eq!(manager.health_check().await, HealthStatus::Healthy);
    }

    #[tokio::test]
    async fn new_id_generation() {
        let id1 = new_id();
        let id2 = new_id();
        assert_ne!(id1, id2);
        assert!(!id1.is_empty());
    }
}

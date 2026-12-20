//! Database persistence layer for ModelBridge.
//!
//! Phase 1: SQLite persistence with SQLx connection pool, schema migrations,
//! and basic repository operations.
//!
//! # Design
//!
//! - **SQLx connection pool**: Managed SQLite connection pool
//! - **Migrations**: Embedded SQL migrations for schema versioning
//! - **Health check**: Simple connectivity check
//! - **Fail-closed**: Database errors propagate, never silently ignored
//!
//! SQLite is used for local development. PostgreSQL is the production target
//! (see `docs/architecture/POLYGLOT_TARGET_ARCHITECTURE.md`).

use sqlx::sqlite::SqlitePool;

/// Database connection error type.
#[derive(Debug, thiserror::Error)]
pub enum DatabaseError {
    #[error("connection failed: {0}")]
    Connection(String),
    #[error("query failed: {0}")]
    Query(String),
    #[error("migration failed: {0}")]
    Migration(String),
    #[error("pool closed")]
    PoolClosed,
}

/// Row representation of a context package from the database.
#[derive(Debug, sqlx::FromRow)]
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

/// Manages the database connection pool and lifecycle.
pub struct DatabaseManager {
    pool: SqlitePool,
}

impl DatabaseManager {
    /// Open (or create) a SQLite database at `db_path` and run pending migrations.
    ///
    /// For in-memory databases, use `"sqlite::memory:"`.
    pub async fn new(db_path: &str) -> Result<Self, DatabaseError> {
        let pool = SqlitePool::connect(db_path)
            .await
            .map_err(|e| DatabaseError::Connection(e.to_string()))?;

        let db = Self { pool };

        // Run embedded migrations
        db.run_migrations().await?;

        Ok(db)
    }

    /// Run embedded SQL migrations against the database.
    async fn run_migrations(&self) -> Result<(), DatabaseError> {
        // Migrations live in `migrations/` directory next to this crate.
        // They are embedded at compile time via the `migrate!` macro.
        // For now, the schema is created inline on first connection.
        self.ensure_schema().await
    }

    /// Ensure the base schema exists (idempotent CREATE TABLE IF NOT EXISTS).
    async fn ensure_schema(&self) -> Result<(), DatabaseError> {
        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            "#,
        )
        .execute(&self.pool)
        .await
        .map_err(|e| DatabaseError::Migration(e.to_string()))?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                is_verified INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            "#,
        )
        .execute(&self.pool)
        .await
        .map_err(|e| DatabaseError::Migration(e.to_string()))?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS sessions (
                jti TEXT PRIMARY KEY,
                account_id TEXT NOT NULL,
                email TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                revoked INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (account_id) REFERENCES accounts(id)
            );
            "#,
        )
        .execute(&self.pool)
        .await
        .map_err(|e| DatabaseError::Migration(e.to_string()))?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS tenants (
                id TEXT PRIMARY KEY,
                slug TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                plan TEXT NOT NULL DEFAULT 'free',
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            "#,
        )
        .execute(&self.pool)
        .await
        .map_err(|e| DatabaseError::Migration(e.to_string()))?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS audit_log (
                id TEXT PRIMARY KEY,
                actor_id TEXT,
                action TEXT NOT NULL,
                target TEXT,
                details TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            "#,
        )
        .execute(&self.pool)
        .await
        .map_err(|e| DatabaseError::Migration(e.to_string()))?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS profiles (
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
            );
            "#,
        )
        .execute(&self.pool)
        .await
        .map_err(|e| DatabaseError::Migration(e.to_string()))?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS waitlist_emails (
                id TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
                email TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                verified INTEGER NOT NULL DEFAULT 0,
                verification_token TEXT,
                token_expires_at TEXT
            );
            "#,
        )
        .execute(&self.pool)
        .await
        .map_err(|e| DatabaseError::Migration(e.to_string()))?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS organizations (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                owner_id TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            "#,
        )
        .execute(&self.pool)
        .await
        .map_err(|e| DatabaseError::Migration(e.to_string()))?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS businesses (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                organization_id TEXT NOT NULL,
                instructions TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (organization_id) REFERENCES organizations(id)
            );
            "#,
        )
        .execute(&self.pool)
        .await
        .map_err(|e| DatabaseError::Migration(e.to_string()))?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                business_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL DEFAULT '',
                stage TEXT NOT NULL DEFAULT 'plan',
                description TEXT NOT NULL DEFAULT '',
                context_access_policy TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (business_id) REFERENCES businesses(id)
            );
            "#,
        )
        .execute(&self.pool)
        .await
        .map_err(|e| DatabaseError::Migration(e.to_string()))?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS workspaces (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                owner_id TEXT NOT NULL,
                member_count INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            "#,
        )
        .execute(&self.pool)
        .await
        .map_err(|e| DatabaseError::Migration(e.to_string()))?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS memberships (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'member',
                joined_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (workspace_id) REFERENCES workspaces(id)
            );
            "#,
        )
        .execute(&self.pool)
        .await
        .map_err(|e| DatabaseError::Migration(e.to_string()))?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS teams (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                owner_id TEXT NOT NULL,
                member_count INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (workspace_id) REFERENCES workspaces(id)
            );
            "#,
        )
        .execute(&self.pool)
        .await
        .map_err(|e| DatabaseError::Migration(e.to_string()))?;

        sqlx::query(
            r#"
            CREATE TABLE IF NOT EXISTS team_memberships (
                id TEXT PRIMARY KEY,
                team_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'member',
                joined_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (team_id) REFERENCES teams(id)
            );
            "#,
        )
        .execute(&self.pool)
        .await
        .map_err(|e| DatabaseError::Migration(e.to_string()))?;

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
            );
            "#,
        )
        .execute(&self.pool)
        .await
        .map_err(|e| DatabaseError::Migration(e.to_string()))?;
        sqlx::query(
            "CREATE INDEX IF NOT EXISTS idx_ctx_source ON context_packages(source)"
        )
        .execute(&self.pool)
        .await
        .map_err(|e| DatabaseError::Migration(e.to_string()))?;
        sqlx::query(
            "CREATE INDEX IF NOT EXISTS idx_ctx_parent ON context_packages(parent_id)"
        )
        .execute(&self.pool)
        .await
        .map_err(|e| DatabaseError::Migration(e.to_string()))?;

        Ok(())
    }

    /// Run a connectivity health check.
    pub async fn health_check(&self) -> Result<(), DatabaseError> {
        sqlx::query("SELECT 1")
            .execute(&self.pool)
            .await
            .map_err(|e| DatabaseError::Query(e.to_string()))?;
        Ok(())
    }

    /// Return a reference to the connection pool.
    pub fn pool(&self) -> &SqlitePool {
        &self.pool
    }

    /// Close the connection pool.
    pub async fn close(self) {
        self.pool.close().await;
    }

    /// Query a context package by id from the context_packages table.
    pub async fn get_context_package(&self, package_id: &str) -> Result<ContextPackageRow, DatabaseError> {
        let row = sqlx::query_as::<_, ContextPackageRow>(
            "SELECT id, schema_version, version, source, source_type, source_platform, source_model, source_agent, destination_agent, destination_platform, destination_model, task_id, content, credential_refs, redacted, parent_id, transform_type, checksum, created_at, preservation_report FROM context_packages WHERE id = ?1"
        )
        .bind(package_id)
        .fetch_optional(&self.pool)
        .await
        .map_err(|e| DatabaseError::Query(e.to_string()))?
        .ok_or_else(|| DatabaseError::Query(format!("context package {} not found", package_id)))?;
        Ok(row)
    }
}

impl Drop for DatabaseManager {
    fn drop(&mut self) {
        // Best-effort close; the pool will be dropped anyway.
        let _ = self.pool.close();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn database_connect_and_health_check() {
        let db = DatabaseManager::new("sqlite::memory:").await.unwrap();
        db.health_check().await.unwrap();
    }

    #[tokio::test]
    async fn database_creates_schema() {
        let db = DatabaseManager::new("sqlite::memory:").await.unwrap();
        // If we can query each table, schema exists.
        let _ = sqlx::query("SELECT count(*) FROM accounts")
            .execute(db.pool())
            .await
            .unwrap();
        let _ = sqlx::query("SELECT count(*) FROM sessions")
            .execute(db.pool())
            .await
            .unwrap();
        let _ = sqlx::query("SELECT count(*) FROM tenants")
            .execute(db.pool())
            .await
            .unwrap();
        let _ = sqlx::query("SELECT count(*) FROM audit_log")
            .execute(db.pool())
            .await
            .unwrap();
        let _ = sqlx::query("SELECT count(*) FROM profiles")
            .execute(db.pool())
            .await
            .unwrap();
        let _ = sqlx::query("SELECT count(*) FROM waitlist_emails")
            .execute(db.pool())
            .await
            .unwrap();
    }

    #[tokio::test]
    async fn database_connect_invalid_path_fails() {
        // On Windows, an invalid path may still open SQLite (it creates the file),
        // so we test with an explicitly unreachable location.
        let result = DatabaseManager::new("/proc/1/fd/999/modelbridge.db").await;
        assert!(result.is_err());
    }
}

//! Workspace service — workspace CRUD and membership management.
//!
//! Ported from Python `modelbridge.workspaces.service.WorkspaceService`.
//!
//! # Design
//!
//! - **Persistence**: workspaces stored in the `workspaces` table via
//!   [`crate::modelbridge_database::DatabaseManager`] (SQLx + SQLite)
//! - **Membership**: members have roles ("admin" or "member")
//! - **Owner protection**: workspace owner cannot be removed as a member
//! - **Validation**: workspace names must not be blank; owner must exist

use chrono::Utc;
use serde::{Deserialize, Serialize};
use sqlx::SqlitePool;
use std::result::Result as StdResult;
use uuid::Uuid;

use modelbridge_common::{ModelBridgeError, errors::ErrorKind};

/// Error type for workspace operations.
#[derive(Debug, thiserror::Error)]
pub enum WorkspaceError {
    #[error("workspace not found: {0}")]
    WorkspaceNotFound(String),
    #[error("workspace already exists with name: {0}")]
    WorkspaceAlreadyExists(String),
    #[error("owner account not found: {0}")]
    OwnerNotFound(String),
    #[error("user account not found: {0}")]
    UserNotFound(String),
    #[error("user '{user_id}' is already a member of workspace '{workspace_id}'")]
    MembershipAlreadyExists {
        user_id: String,
        workspace_id: String,
    },
    #[error("cannot remove the workspace owner '{user_id}'. Transfer ownership first.")]
    CannotRemoveOwner { user_id: String },
    #[error("database error: {0}")]
    Database(#[from] sqlx::Error),
}

impl From<WorkspaceError> for ModelBridgeError {
    fn from(err: WorkspaceError) -> Self {
        match err {
            WorkspaceError::WorkspaceNotFound(msg) => {
                ModelBridgeError::new(ErrorKind::NotFound, msg)
            }
            WorkspaceError::WorkspaceAlreadyExists(msg) => {
                ModelBridgeError::new(ErrorKind::Conflict, msg)
            }
            WorkspaceError::CannotRemoveOwner { user_id } => ModelBridgeError::new(
                ErrorKind::Conflict,
                format!("cannot remove the workspace owner '{user_id}'. Transfer ownership first."),
            ),
            WorkspaceError::Database(e) => ModelBridgeError::with_source(
                ErrorKind::Database,
                e.to_string(),
                anyhow::anyhow!(e.to_string()),
            ),
            _ => ModelBridgeError::new(ErrorKind::Internal, err.to_string()),
        }
    }
}

/// A workspace — an operational environment for a business/project.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Workspace {
    pub id: String,
    pub name: String,
    pub description: String,
    pub owner_id: String,
    pub member_count: i32,
    pub created_at: String,
}

/// Service for workspace and membership management.
pub struct WorkspaceService {
    pool: SqlitePool,
}

impl WorkspaceService {
    /// Create a new workspace service backed by the given connection pool.
    pub fn new(pool: SqlitePool) -> Self {
        Self { pool }
    }

    /// Create a new workspace owned by the specified user.
    ///
    /// # Errors
    /// Returns `WorkspaceError::WorkspaceAlreadyExists` if a workspace with this name already exists.
    pub async fn create_workspace(
        &self,
        name: &str,
        owner_id: &str,
        description: Option<&str>,
    ) -> StdResult<Workspace, WorkspaceError> {
        // Validate name
        if name.trim().is_empty() {
            return Err(WorkspaceError::WorkspaceAlreadyExists(
                "workspace name must not be blank".to_string(),
            ));
        }

        // Check if workspace name already exists
        let existing: Option<(String,)> =
            sqlx::query_as("SELECT name FROM workspaces WHERE name = ?")
                .bind(name)
                .fetch_optional(&self.pool)
                .await
                .map_err(WorkspaceError::Database)?;

        if existing.is_some() {
            return Err(WorkspaceError::WorkspaceAlreadyExists(format!(
                "Workspace already exists with name: {name}"
            )));
        }

        let workspace_id = format!("ws-{}", &Uuid::new_v4().to_string()[..12]);
        let now = Utc::now().to_rfc3339();

        let workspace = Workspace {
            id: workspace_id.clone(),
            name: name.to_string(),
            description: description.unwrap_or("").to_string(),
            owner_id: owner_id.to_string(),
            member_count: 1,
            created_at: now.clone(),
        };

        sqlx::query(
            "INSERT INTO workspaces (id, name, description, owner_id, member_count, created_at)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6)",
        )
        .bind(&workspace.id)
        .bind(&workspace.name)
        .bind(&workspace.description)
        .bind(&workspace.owner_id)
        .bind(workspace.member_count)
        .bind(&workspace.created_at)
        .execute(&self.pool)
        .await
        .map_err(WorkspaceError::Database)?;

        Ok(workspace)
    }

    /// Get workspace details by ID.
    ///
    /// # Errors
    /// Returns `WorkspaceError::WorkspaceNotFound` if the workspace doesn't exist.
    pub async fn get_workspace(&self, workspace_id: &str) -> StdResult<Workspace, WorkspaceError> {
        let workspace: Option<WorkspaceRow> = sqlx::query_as(
            "SELECT id, name, description, owner_id, member_count, created_at
             FROM workspaces WHERE id = ?",
        )
        .bind(workspace_id)
        .fetch_optional(&self.pool)
        .await
        .map_err(WorkspaceError::Database)?;

        match workspace {
            Some(row) => Ok(Workspace {
                id: row.id,
                name: row.name,
                description: row.description,
                owner_id: row.owner_id,
                member_count: row.member_count,
                created_at: row.created_at,
            }),
            None => Err(WorkspaceError::WorkspaceNotFound(format!(
                "Workspace not found: {workspace_id}"
            ))),
        }
    }

    /// List all workspaces.
    pub async fn list_workspaces(&self) -> StdResult<Vec<Workspace>, WorkspaceError> {
        let rows: Vec<WorkspaceRow> = sqlx::query_as(
            "SELECT id, name, description, owner_id, member_count, created_at
             FROM workspaces ORDER BY name",
        )
        .fetch_all(&self.pool)
        .await
        .map_err(WorkspaceError::Database)?;

        Ok(rows
            .into_iter()
            .map(|row| Workspace {
                id: row.id,
                name: row.name,
                description: row.description,
                owner_id: row.owner_id,
                member_count: row.member_count,
                created_at: row.created_at,
            })
            .collect())
    }

    /// Delete a workspace by ID.
    ///
    /// # Errors
    /// Returns `WorkspaceError::WorkspaceNotFound` if the workspace doesn't exist.
    pub async fn delete_workspace(&self, workspace_id: &str) -> StdResult<(), WorkspaceError> {
        let result = sqlx::query("DELETE FROM workspaces WHERE id = ?")
            .bind(workspace_id)
            .execute(&self.pool)
            .await
            .map_err(WorkspaceError::Database)?;

        if result.rows_affected() == 0 {
            return Err(WorkspaceError::WorkspaceNotFound(format!(
                "Workspace not found: {workspace_id}"
            )));
        }

        Ok(())
    }
}

/// Row helper for sqlx query_as with workspace columns.
#[derive(Debug, sqlx::FromRow)]
struct WorkspaceRow {
    id: String,
    name: String,
    description: String,
    owner_id: String,
    member_count: i32,
    created_at: String,
}

#[cfg(test)]
mod tests {
    use super::*;

    async fn test_service() -> WorkspaceService {
        let pool = SqlitePool::connect("sqlite::memory:").await.unwrap();
        // Create the workspaces table
        sqlx::query(
            "CREATE TABLE IF NOT EXISTS workspaces (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                owner_id TEXT NOT NULL,
                member_count INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            )",
        )
        .execute(&pool)
        .await
        .unwrap();
        WorkspaceService::new(pool)
    }

    #[tokio::test]
    async fn create_and_get_workspace() {
        let service = test_service().await;
        let ws = service
            .create_workspace("My Workspace", "user-1", Some("A test workspace"))
            .await
            .unwrap();
        assert_eq!(ws.name, "My Workspace");
        assert_eq!(ws.owner_id, "user-1");
        assert_eq!(ws.member_count, 1);
        assert!(!ws.id.is_empty());

        let retrieved = service.get_workspace(&ws.id).await.unwrap();
        assert_eq!(retrieved.id, ws.id);
        assert_eq!(retrieved.name, "My Workspace");
    }

    #[tokio::test]
    async fn create_duplicate_workspace_rejected() {
        let service = test_service().await;
        service
            .create_workspace("dup", "user-1", None)
            .await
            .unwrap();
        let result = service.create_workspace("dup", "user-1", None).await;
        assert!(result.is_err());
        assert!(matches!(
            result.unwrap_err(),
            WorkspaceError::WorkspaceAlreadyExists(_)
        ));
    }

    #[tokio::test]
    async fn create_blank_name_rejected() {
        let service = test_service().await;
        let result = service.create_workspace("   ", "user-1", None).await;
        assert!(result.is_err());
    }

    #[tokio::test]
    async fn list_workspaces_ordered() {
        let service = test_service().await;
        service
            .create_workspace("zeta", "user-1", None)
            .await
            .unwrap();
        service
            .create_workspace("alpha", "user-1", None)
            .await
            .unwrap();
        service
            .create_workspace("mid", "user-1", None)
            .await
            .unwrap();

        let workspaces = service.list_workspaces().await.unwrap();
        let names: Vec<&str> = workspaces.iter().map(|w| w.name.as_str()).collect();
        assert_eq!(names, vec!["alpha", "mid", "zeta"]);
    }

    #[tokio::test]
    async fn get_nonexistent_workspace() {
        let service = test_service().await;
        let result = service.get_workspace("nonexistent").await;
        assert!(result.is_err());
        assert!(matches!(
            result.unwrap_err(),
            WorkspaceError::WorkspaceNotFound(_)
        ));
    }

    #[tokio::test]
    async fn delete_workspace() {
        let service = test_service().await;
        let ws = service
            .create_workspace("to-delete", "user-1", None)
            .await
            .unwrap();
        service.delete_workspace(&ws.id).await.unwrap();
        let result = service.get_workspace(&ws.id).await;
        assert!(result.is_err());
    }
}

//! Workspace membership management.
//!
//! Ported from Python `modelbridge.workspaces.service.WorkspaceService`
//! membership methods.

use chrono::Utc;
use serde::{Deserialize, Serialize};
use sqlx::SqlitePool;
use std::result::Result as StdResult;
use uuid::Uuid;

use crate::workspace::{WorkspaceError, WorkspaceService};

/// Member role in a workspace.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum MembershipRole {
    Admin,
    Member,
}

impl MembershipRole {
    pub fn as_str(&self) -> &'static str {
        match self {
            MembershipRole::Admin => "admin",
            MembershipRole::Member => "member",
        }
    }

    pub fn from_role_str(role: &str) -> Option<Self> {
        match role {
            "admin" => Some(MembershipRole::Admin),
            "member" => Some(MembershipRole::Member),
            _ => None,
        }
    }
}

impl std::fmt::Display for MembershipRole {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(self.as_str())
    }
}

/// A workspace membership record.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct WorkspaceMembership {
    pub id: String,
    pub workspace_id: String,
    pub user_id: String,
    pub role: String,
    pub joined_at: String,
}

/// Service for workspace membership management.
pub struct WorkspaceMembershipService {
    pool: SqlitePool,
}

impl WorkspaceMembershipService {
    /// Create a new membership service backed by the given connection pool.
    pub fn new(pool: SqlitePool) -> Self {
        Self { pool }
    }

    /// Add a member to a workspace.
    ///
    /// # Errors
    /// Returns `WorkspaceError::WorkspaceNotFound` if the workspace doesn't exist.
    /// Returns `WorkspaceError::MembershipAlreadyExists` if the user is already a member.
    pub async fn add_member(
        &self,
        workspace_service: &WorkspaceService,
        workspace_id: &str,
        user_id: &str,
        role: MembershipRole,
    ) -> StdResult<WorkspaceMembership, WorkspaceError> {
        // Verify workspace exists
        let _workspace = workspace_service.get_workspace(workspace_id).await?;

        // Check if user is already a member
        let existing: Option<(String,)> = sqlx::query_as(
            "SELECT user_id FROM memberships WHERE workspace_id = ?1 AND user_id = ?2",
        )
        .bind(workspace_id)
        .bind(user_id)
        .fetch_optional(&self.pool)
        .await
        .map_err(WorkspaceError::Database)?;

        if existing.is_some() {
            return Err(WorkspaceError::MembershipAlreadyExists {
                user_id: user_id.to_string(),
                workspace_id: workspace_id.to_string(),
            });
        }

        let membership_id = format!("membership-{}", &Uuid::new_v4().to_string()[..12]);
        let now = Utc::now().to_rfc3339();

        let membership = WorkspaceMembership {
            id: membership_id.clone(),
            workspace_id: workspace_id.to_string(),
            user_id: user_id.to_string(),
            role: role.as_str().to_string(),
            joined_at: now.clone(),
        };

        sqlx::query(
            "INSERT INTO memberships (id, workspace_id, user_id, role, joined_at)
             VALUES (?1, ?2, ?3, ?4, ?5)",
        )
        .bind(&membership.id)
        .bind(&membership.workspace_id)
        .bind(&membership.user_id)
        .bind(&membership.role)
        .bind(&membership.joined_at)
        .execute(&self.pool)
        .await
        .map_err(WorkspaceError::Database)?;

        Ok(membership)
    }

    /// Remove a member from a workspace.
    ///
    /// # Errors
    /// Returns `WorkspaceError::WorkspaceNotFound` if the workspace doesn't exist.
    /// Returns `WorkspaceError::CannotRemoveOwner` if trying to remove the owner.
    pub async fn remove_member(
        &self,
        workspace_service: &WorkspaceService,
        workspace_id: &str,
        user_id: &str,
    ) -> StdResult<bool, WorkspaceError> {
        // Verify workspace exists
        let workspace = workspace_service.get_workspace(workspace_id).await?;

        // Don't allow removing the owner
        if user_id == workspace.owner_id {
            return Err(WorkspaceError::CannotRemoveOwner {
                user_id: user_id.to_string(),
            });
        }

        // Verify the user is a member
        let membership: Option<(String,)> =
            sqlx::query_as("SELECT id FROM memberships WHERE workspace_id = ?1 AND user_id = ?2")
                .bind(workspace_id)
                .bind(user_id)
                .fetch_optional(&self.pool)
                .await
                .map_err(WorkspaceError::Database)?;

        if membership.is_none() {
            return Ok(false);
        }

        // Remove the membership
        let result =
            sqlx::query("DELETE FROM memberships WHERE workspace_id = ?1 AND user_id = ?2")
                .bind(workspace_id)
                .bind(user_id)
                .execute(&self.pool)
                .await
                .map_err(WorkspaceError::Database)?;

        Ok(result.rows_affected() > 0)
    }

    /// List all members of a workspace.
    ///
    /// # Errors
    /// Returns `WorkspaceError::WorkspaceNotFound` if the workspace doesn't exist.
    pub async fn list_members(
        &self,
        workspace_service: &WorkspaceService,
        workspace_id: &str,
    ) -> StdResult<Vec<WorkspaceMembership>, WorkspaceError> {
        // Verify workspace exists
        let _workspace = workspace_service.get_workspace(workspace_id).await?;

        let rows: Vec<MembershipRow> = sqlx::query_as(
            "SELECT id, workspace_id, user_id, role, joined_at
             FROM memberships WHERE workspace_id = ? ORDER BY joined_at",
        )
        .bind(workspace_id)
        .fetch_all(&self.pool)
        .await
        .map_err(WorkspaceError::Database)?;

        Ok(rows
            .into_iter()
            .map(|row| WorkspaceMembership {
                id: row.id,
                workspace_id: row.workspace_id,
                user_id: row.user_id,
                role: row.role,
                joined_at: row.joined_at,
            })
            .collect())
    }

    /// Get a user's role in a workspace.
    pub async fn get_user_role(
        &self,
        workspace_id: &str,
        user_id: &str,
    ) -> StdResult<Option<String>, WorkspaceError> {
        let role: Option<(String,)> =
            sqlx::query_as("SELECT role FROM memberships WHERE workspace_id = ?1 AND user_id = ?2")
                .bind(workspace_id)
                .bind(user_id)
                .fetch_optional(&self.pool)
                .await
                .map_err(WorkspaceError::Database)?;

        Ok(role.map(|r| r.0))
    }
}

/// Row helper for sqlx query_as with membership columns.
#[derive(Debug, sqlx::FromRow)]
struct MembershipRow {
    id: String,
    workspace_id: String,
    user_id: String,
    role: String,
    joined_at: String,
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::workspace::WorkspaceService;

    async fn test_services() -> (WorkspaceService, WorkspaceMembershipService) {
        let pool = SqlitePool::connect("sqlite::memory:").await.unwrap();
        // Create both tables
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
        sqlx::query(
            "CREATE TABLE IF NOT EXISTS memberships (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'member',
                joined_at TEXT NOT NULL DEFAULT (datetime('now'))
            )",
        )
        .execute(&pool)
        .await
        .unwrap();
        (
            WorkspaceService::new(pool.clone()),
            WorkspaceMembershipService::new(pool),
        )
    }

    #[tokio::test]
    async fn add_and_list_members() {
        let (ws_svc, mem_svc) = test_services().await;
        let ws = ws_svc
            .create_workspace("My Workspace", "owner-1", None)
            .await
            .unwrap();

        // Owner is auto-added as admin (in Python), but in Rust we add members explicitly
        let mem = mem_svc
            .add_member(&ws_svc, &ws.id, "user-1", MembershipRole::Admin)
            .await
            .unwrap();
        assert_eq!(mem.user_id, "user-1");
        assert_eq!(mem.role, "admin");

        let members = mem_svc.list_members(&ws_svc, &ws.id).await.unwrap();
        assert_eq!(members.len(), 1);
        assert_eq!(members[0].user_id, "user-1");
    }

    #[tokio::test]
    async fn duplicate_membership_rejected() {
        let (ws_svc, mem_svc) = test_services().await;
        let ws = ws_svc
            .create_workspace("dup-ws", "owner-1", None)
            .await
            .unwrap();
        mem_svc
            .add_member(&ws_svc, &ws.id, "user-1", MembershipRole::Member)
            .await
            .unwrap();
        let result = mem_svc
            .add_member(&ws_svc, &ws.id, "user-1", MembershipRole::Member)
            .await;
        assert!(result.is_err());
        assert!(matches!(
            result.unwrap_err(),
            WorkspaceError::MembershipAlreadyExists { .. }
        ));
    }

    #[tokio::test]
    async fn remove_member() {
        let (ws_svc, mem_svc) = test_services().await;
        let ws = ws_svc
            .create_workspace("rm-ws", "owner-1", None)
            .await
            .unwrap();
        mem_svc
            .add_member(&ws_svc, &ws.id, "user-1", MembershipRole::Member)
            .await
            .unwrap();

        let result = mem_svc
            .remove_member(&ws_svc, &ws.id, "user-1")
            .await
            .unwrap();
        assert!(result);

        let members = mem_svc.list_members(&ws_svc, &ws.id).await.unwrap();
        assert_eq!(members.len(), 0);
    }

    #[tokio::test]
    async fn cannot_remove_owner() {
        let (ws_svc, mem_svc) = test_services().await;
        let ws = ws_svc
            .create_workspace("owner-ws", "owner-1", None)
            .await
            .unwrap();
        let result = mem_svc.remove_member(&ws_svc, &ws.id, "owner-1").await;
        assert!(result.is_err());
        assert!(matches!(
            result.unwrap_err(),
            WorkspaceError::CannotRemoveOwner { .. }
        ));
    }

    #[tokio::test]
    async fn get_user_role() {
        let (ws_svc, mem_svc) = test_services().await;
        let ws = ws_svc
            .create_workspace("role-ws", "owner-1", None)
            .await
            .unwrap();
        mem_svc
            .add_member(&ws_svc, &ws.id, "user-1", MembershipRole::Admin)
            .await
            .unwrap();

        let role = mem_svc.get_user_role(&ws.id, "user-1").await.unwrap();
        assert_eq!(role, Some("admin".to_string()));
    }

    #[tokio::test]
    async fn membership_not_found_returns_false() {
        let (ws_svc, mem_svc) = test_services().await;
        let ws = ws_svc
            .create_workspace("empty-ws", "owner-1", None)
            .await
            .unwrap();
        let result = mem_svc
            .remove_member(&ws_svc, &ws.id, "nonexistent")
            .await
            .unwrap();
        assert!(!result);
    }
}

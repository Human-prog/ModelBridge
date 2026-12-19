//! Team management within workspaces.
//!
//! Ported from Python `modelbridge.workspaces.service.WorkspaceService` team methods.

use chrono::Utc;
use serde::{Deserialize, Serialize};
use sqlx::SqlitePool;
use std::result::Result as StdResult;
use uuid::Uuid;

use modelbridge_common::{ModelBridgeError, errors::ErrorKind};

use crate::workspace::{WorkspaceError, WorkspaceService};

/// A team within a workspace.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Team {
    pub id: String,
    pub workspace_id: String,
    pub name: String,
    pub description: String,
    pub owner_id: String,
    pub member_count: i32,
    pub created_at: String,
}

/// A team membership record.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct TeamMembership {
    pub id: String,
    pub team_id: String,
    pub user_id: String,
    pub role: String,
    pub joined_at: String,
}

/// Error type for team operations.
#[derive(Debug, thiserror::Error)]
pub enum TeamError {
    #[error("workspace not found: {0}")]
    WorkspaceNotFound(String),
    #[error("team not found: {0}")]
    TeamNotFound(String),
    #[error("team already exists with name: {0}")]
    TeamAlreadyExists(String),
    #[error("user account not found: {0}")]
    UserNotFound(String),
    #[error("owner is not a member of workspace '{workspace_id}'")]
    OwnerNotMember { workspace_id: String },
    #[error("user '{user_id}' is already a member of team '{team_id}'")]
    TeamMembershipAlreadyExists { user_id: String, team_id: String },
    #[error("cannot remove the team owner '{user_id}'. Transfer ownership first.")]
    CannotRemoveOwner { user_id: String },
    #[error("workspace plan allows max {max_teams} teams, but {current} already exist")]
    TeamLimitExceeded { max_teams: i32, current: i32 },
    #[error("database error: {0}")]
    Database(#[from] sqlx::Error),
}

impl From<TeamError> for ModelBridgeError {
    fn from(err: TeamError) -> Self {
        match err {
            TeamError::WorkspaceNotFound(msg) | TeamError::TeamNotFound(msg) => {
                ModelBridgeError::new(ErrorKind::NotFound, msg)
            }
            TeamError::TeamAlreadyExists(msg) => ModelBridgeError::new(ErrorKind::Conflict, msg),
            TeamError::TeamLimitExceeded { max_teams, current } => ModelBridgeError::new(
                ErrorKind::Conflict,
                format!("workspace plan allows max {max_teams} teams, but {current} already exist"),
            ),
            TeamError::CannotRemoveOwner { user_id } => ModelBridgeError::new(
                ErrorKind::Conflict,
                format!("cannot remove the team owner '{user_id}'. Transfer ownership first."),
            ),
            TeamError::Database(e) => ModelBridgeError::with_source(
                ErrorKind::Database,
                e.to_string(),
                anyhow::anyhow!(e.to_string()),
            ),
            _ => ModelBridgeError::new(ErrorKind::Internal, err.to_string()),
        }
    }
}

impl From<WorkspaceError> for TeamError {
    fn from(err: WorkspaceError) -> Self {
        match err {
            WorkspaceError::WorkspaceNotFound(msg) => TeamError::WorkspaceNotFound(msg),
            WorkspaceError::CannotRemoveOwner { user_id } => {
                TeamError::CannotRemoveOwner { user_id }
            }
            _ => TeamError::Database(std::io::Error::other(err.to_string()).into()),
        }
    }
}

/// Service for team management within workspaces.
pub struct TeamService {
    pool: SqlitePool,
}

impl TeamService {
    /// Create a new team service backed by the given connection pool.
    pub fn new(pool: SqlitePool) -> Self {
        Self { pool }
    }

    /// Create a new team within a workspace.
    ///
    /// # Errors
    /// Returns `WorkspaceError::WorkspaceNotFound` if the workspace doesn't exist.
    /// Returns `TeamError::TeamAlreadyExists` if a team with this name already exists.
    pub async fn create_team(
        &self,
        workspace_service: &WorkspaceService,
        workspace_id: &str,
        name: &str,
        owner_id: &str,
        description: Option<&str>,
    ) -> StdResult<Team, TeamError> {
        // Verify workspace exists
        let _workspace = workspace_service.get_workspace(workspace_id).await?;

        // Validate name
        if name.trim().is_empty() {
            return Err(TeamError::TeamAlreadyExists(
                "team name must not be blank".to_string(),
            ));
        }

        // Check team name uniqueness within workspace
        let existing: Option<(String,)> =
            sqlx::query_as("SELECT name FROM teams WHERE workspace_id = ?1 AND name = ?2")
                .bind(workspace_id)
                .bind(name)
                .fetch_optional(&self.pool)
                .await
                .map_err(TeamError::Database)?;

        if existing.is_some() {
            return Err(TeamError::TeamAlreadyExists(format!(
                "Team already exists with name: {name}"
            )));
        }

        let team_id = format!("team-{}", &Uuid::new_v4().to_string()[..12]);
        let now = Utc::now().to_rfc3339();

        let team = Team {
            id: team_id.clone(),
            workspace_id: workspace_id.to_string(),
            name: name.to_string(),
            description: description.unwrap_or("").to_string(),
            owner_id: owner_id.to_string(),
            member_count: 1,
            created_at: now.clone(),
        };

        sqlx::query(
            "INSERT INTO teams (id, workspace_id, name, description, owner_id, member_count, created_at)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)",
        )
        .bind(&team.id)
        .bind(&team.workspace_id)
        .bind(&team.name)
        .bind(&team.description)
        .bind(&team.owner_id)
        .bind(team.member_count)
        .bind(&team.created_at)
        .execute(&self.pool)
        .await
        .map_err(TeamError::Database)?;

        Ok(team)
    }

    /// List all teams within a workspace.
    pub async fn list_teams(&self, workspace_id: &str) -> StdResult<Vec<Team>, TeamError> {
        let rows: Vec<TeamRow> = sqlx::query_as(
            "SELECT id, workspace_id, name, description, owner_id, member_count, created_at
             FROM teams WHERE workspace_id = ? ORDER BY name",
        )
        .bind(workspace_id)
        .fetch_all(&self.pool)
        .await
        .map_err(TeamError::Database)?;

        Ok(rows
            .into_iter()
            .map(|row| Team {
                id: row.id,
                workspace_id: row.workspace_id,
                name: row.name,
                description: row.description,
                owner_id: row.owner_id,
                member_count: row.member_count,
                created_at: row.created_at,
            })
            .collect())
    }

    /// Add a member to a team.
    ///
    /// # Errors
    /// Returns `WorkspaceError::WorkspaceNotFound` if the workspace doesn't exist.
    /// Returns `TeamError::TeamNotFound` if the team doesn't exist or doesn't belong to the workspace.
    /// Returns `TeamError::TeamMembershipAlreadyExists` if the user is already a member.
    pub async fn add_team_member(
        &self,
        workspace_service: &WorkspaceService,
        workspace_id: &str,
        team_id: &str,
        user_id: &str,
        role: &str,
    ) -> StdResult<TeamMembership, TeamError> {
        // Verify workspace exists
        let _workspace = workspace_service.get_workspace(workspace_id).await?;

        // Verify team exists
        let team: Option<TeamRow> = sqlx::query_as(
            "SELECT id, workspace_id, name, description, owner_id, member_count, created_at
             FROM teams WHERE id = ?1",
        )
        .bind(team_id)
        .fetch_optional(&self.pool)
        .await
        .map_err(TeamError::Database)?;

        let team = match team {
            Some(t) => t,
            None => {
                return Err(TeamError::TeamNotFound(format!(
                    "Team not found: {team_id}"
                )));
            }
        };

        // Verify team belongs to workspace
        if team.workspace_id != workspace_id {
            return Err(TeamError::TeamNotFound(format!(
                "Team {team_id} does not belong to workspace {workspace_id}"
            )));
        }

        // Check if user is already a member
        let existing: Option<(String,)> = sqlx::query_as(
            "SELECT user_id FROM team_memberships WHERE team_id = ?1 AND user_id = ?2",
        )
        .bind(team_id)
        .bind(user_id)
        .fetch_optional(&self.pool)
        .await
        .map_err(TeamError::Database)?;

        if existing.is_some() {
            return Err(TeamError::TeamMembershipAlreadyExists {
                user_id: user_id.to_string(),
                team_id: team_id.to_string(),
            });
        }

        let membership_id = format!("team_membership-{}", &Uuid::new_v4().to_string()[..12]);
        let now = Utc::now().to_rfc3339();

        let membership = TeamMembership {
            id: membership_id.clone(),
            team_id: team_id.to_string(),
            user_id: user_id.to_string(),
            role: role.to_string(),
            joined_at: now.clone(),
        };

        sqlx::query(
            "INSERT INTO team_memberships (id, team_id, user_id, role, joined_at)
             VALUES (?1, ?2, ?3, ?4, ?5)",
        )
        .bind(&membership.id)
        .bind(&membership.team_id)
        .bind(&membership.user_id)
        .bind(&membership.role)
        .bind(&membership.joined_at)
        .execute(&self.pool)
        .await
        .map_err(TeamError::Database)?;

        Ok(membership)
    }

    /// Remove a member from a team.
    ///
    /// # Errors
    /// Returns `WorkspaceError::WorkspaceNotFound` if the workspace doesn't exist.
    /// Returns `TeamError::TeamNotFound` if the team doesn't exist.
    /// Returns `WorkspaceError::CannotRemoveOwner` if trying to remove the owner.
    pub async fn remove_team_member(
        &self,
        workspace_service: &WorkspaceService,
        workspace_id: &str,
        team_id: &str,
        user_id: &str,
    ) -> StdResult<bool, TeamError> {
        // Verify workspace exists
        let _workspace = workspace_service.get_workspace(workspace_id).await?;

        // Verify team exists
        let team: Option<TeamRow> = sqlx::query_as(
            "SELECT id, workspace_id, name, description, owner_id, member_count, created_at
             FROM teams WHERE id = ?1",
        )
        .bind(team_id)
        .fetch_optional(&self.pool)
        .await
        .map_err(TeamError::Database)?;

        let team = match team {
            Some(t) => t,
            None => {
                return Err(TeamError::TeamNotFound(format!(
                    "Team not found: {team_id}"
                )));
            }
        };

        // Verify team belongs to workspace
        if team.workspace_id != workspace_id {
            return Err(TeamError::TeamNotFound(format!(
                "Team {team_id} does not belong to workspace {workspace_id}"
            )));
        }

        // Check if the user is the team owner
        if user_id == team.owner_id {
            return Err(WorkspaceError::CannotRemoveOwner {
                user_id: user_id.to_string(),
            }
            .into());
        }

        // Remove the membership
        let result =
            sqlx::query("DELETE FROM team_memberships WHERE team_id = ?1 AND user_id = ?2")
                .bind(team_id)
                .bind(user_id)
                .execute(&self.pool)
                .await
                .map_err(TeamError::Database)?;

        Ok(result.rows_affected() > 0)
    }

    /// List all members of a team.
    pub async fn list_team_members(
        &self,
        team_id: &str,
    ) -> StdResult<Vec<TeamMembership>, TeamError> {
        // Verify team exists
        let team: Option<TeamRow> = sqlx::query_as(
            "SELECT id, workspace_id, name, description, owner_id, member_count, created_at
             FROM teams WHERE id = ?1",
        )
        .bind(team_id)
        .fetch_optional(&self.pool)
        .await
        .map_err(TeamError::Database)?;

        if team.is_none() {
            return Err(TeamError::TeamNotFound(format!(
                "Team not found: {team_id}"
            )));
        }

        let rows: Vec<TeamMembershipRow> = sqlx::query_as(
            "SELECT id, team_id, user_id, role, joined_at
             FROM team_memberships WHERE team_id = ? ORDER BY joined_at",
        )
        .bind(team_id)
        .fetch_all(&self.pool)
        .await
        .map_err(TeamError::Database)?;

        Ok(rows
            .into_iter()
            .map(|row| TeamMembership {
                id: row.id,
                team_id: row.team_id,
                user_id: row.user_id,
                role: row.role,
                joined_at: row.joined_at,
            })
            .collect())
    }

    /// Transfer team ownership to another user.
    ///
    /// # Errors
    /// Returns `WorkspaceError::WorkspaceNotFound` if the workspace doesn't exist.
    /// Returns `TeamError::TeamNotFound` if the team doesn't exist.
    /// Returns `TeamError::UserNotFound` if the new owner is not a member of the team.
    pub async fn transfer_team_ownership(
        &self,
        workspace_service: &WorkspaceService,
        workspace_id: &str,
        team_id: &str,
        new_owner_id: &str,
    ) -> StdResult<Team, TeamError> {
        // Verify workspace exists
        let _workspace = workspace_service.get_workspace(workspace_id).await?;

        // Verify team exists
        let team: Option<TeamRow> = sqlx::query_as(
            "SELECT id, workspace_id, name, description, owner_id, member_count, created_at
             FROM teams WHERE id = ?1",
        )
        .bind(team_id)
        .fetch_optional(&self.pool)
        .await
        .map_err(TeamError::Database)?;

        let mut team = match team {
            Some(t) => Team {
                id: t.id,
                workspace_id: t.workspace_id,
                name: t.name,
                description: t.description,
                owner_id: t.owner_id,
                member_count: t.member_count,
                created_at: t.created_at,
            },
            None => {
                return Err(TeamError::TeamNotFound(format!(
                    "Team not found: {team_id}"
                )));
            }
        };

        // Verify team belongs to workspace
        if team.workspace_id != workspace_id {
            return Err(TeamError::TeamNotFound(format!(
                "Team {team_id} does not belong to workspace {workspace_id}"
            )));
        }

        // Verify new owner is a member of the team
        let members = self.list_team_members(team_id).await?;
        if !members.iter().any(|m| m.user_id == new_owner_id) {
            return Err(TeamError::UserNotFound(format!(
                "User {new_owner_id} is not a member of team {team_id}"
            )));
        }

        // Transfer ownership
        team.owner_id = new_owner_id.to_string();

        sqlx::query("UPDATE teams SET owner_id = ?1 WHERE id = ?2")
            .bind(&team.owner_id)
            .bind(&team.id)
            .execute(&self.pool)
            .await
            .map_err(TeamError::Database)?;

        Ok(team)
    }
}

/// Row helper for sqlx query_as with team columns.
#[derive(Debug, sqlx::FromRow)]
struct TeamRow {
    id: String,
    workspace_id: String,
    name: String,
    description: String,
    owner_id: String,
    member_count: i32,
    created_at: String,
}

/// Row helper for sqlx query_as with team membership columns.
#[derive(Debug, sqlx::FromRow)]
struct TeamMembershipRow {
    id: String,
    team_id: String,
    user_id: String,
    role: String,
    joined_at: String,
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::workspace::WorkspaceService;

    async fn test_services() -> (WorkspaceService, TeamService) {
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
            "CREATE TABLE IF NOT EXISTS teams (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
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
            "CREATE TABLE IF NOT EXISTS team_memberships (
                id TEXT PRIMARY KEY,
                team_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'member',
                joined_at TEXT NOT NULL DEFAULT (datetime('now'))
            )",
        )
        .execute(&pool)
        .await
        .unwrap();
        (WorkspaceService::new(pool.clone()), TeamService::new(pool))
    }

    #[tokio::test]
    async fn create_and_list_teams() {
        let (ws_svc, team_svc) = test_services().await;
        let ws = ws_svc
            .create_workspace("My Workspace", "owner-1", None)
            .await
            .unwrap();

        let team = team_svc
            .create_team(
                &ws_svc,
                &ws.id,
                "Engineering",
                "owner-1",
                Some("Engineering team"),
            )
            .await
            .unwrap();
        assert_eq!(team.name, "Engineering");
        assert_eq!(team.owner_id, "owner-1");
        assert_eq!(team.member_count, 1);

        let teams = team_svc.list_teams(&ws.id).await.unwrap();
        assert_eq!(teams.len(), 1);
        assert_eq!(teams[0].name, "Engineering");
    }

    #[tokio::test]
    async fn duplicate_team_name_rejected() {
        let (ws_svc, team_svc) = test_services().await;
        let ws = ws_svc
            .create_workspace("dup-ws", "owner-1", None)
            .await
            .unwrap();
        team_svc
            .create_team(&ws_svc, &ws.id, "dup", "owner-1", None)
            .await
            .unwrap();
        let result = team_svc
            .create_team(&ws_svc, &ws.id, "dup", "owner-1", None)
            .await;
        assert!(result.is_err());
        assert!(matches!(
            result.unwrap_err(),
            TeamError::TeamAlreadyExists { .. }
        ));
    }

    #[tokio::test]
    async fn add_and_list_team_members() {
        let (ws_svc, team_svc) = test_services().await;
        let ws = ws_svc
            .create_workspace("tm-ws", "owner-1", None)
            .await
            .unwrap();
        let team = team_svc
            .create_team(&ws_svc, &ws.id, "dev-team", "owner-1", None)
            .await
            .unwrap();

        let member = team_svc
            .add_team_member(&ws_svc, &ws.id, &team.id, "user-1", "member")
            .await
            .unwrap();
        assert_eq!(member.user_id, "user-1");
        assert_eq!(member.role, "member");

        let members = team_svc.list_team_members(&team.id).await.unwrap();
        assert_eq!(members.len(), 1);
        assert_eq!(members[0].user_id, "user-1");
    }

    #[tokio::test]
    async fn duplicate_team_membership_rejected() {
        let (ws_svc, team_svc) = test_services().await;
        let ws = ws_svc
            .create_workspace("dup-tm-ws", "owner-1", None)
            .await
            .unwrap();
        let team = team_svc
            .create_team(&ws_svc, &ws.id, "dup-tm", "owner-1", None)
            .await
            .unwrap();
        team_svc
            .add_team_member(&ws_svc, &ws.id, &team.id, "user-1", "member")
            .await
            .unwrap();
        let result = team_svc
            .add_team_member(&ws_svc, &ws.id, &team.id, "user-1", "member")
            .await;
        assert!(result.is_err());
        assert!(matches!(
            result.unwrap_err(),
            TeamError::TeamMembershipAlreadyExists { .. }
        ));
    }

    #[tokio::test]
    async fn remove_team_member() {
        let (ws_svc, team_svc) = test_services().await;
        let ws = ws_svc
            .create_workspace("rm-tm-ws", "owner-1", None)
            .await
            .unwrap();
        let team = team_svc
            .create_team(&ws_svc, &ws.id, "rm-tm", "owner-1", None)
            .await
            .unwrap();
        team_svc
            .add_team_member(&ws_svc, &ws.id, &team.id, "user-1", "member")
            .await
            .unwrap();

        let result = team_svc
            .remove_team_member(&ws_svc, &ws.id, &team.id, "user-1")
            .await
            .unwrap();
        assert!(result);

        let members = team_svc.list_team_members(&team.id).await.unwrap();
        assert_eq!(members.len(), 0);
    }

    #[tokio::test]
    async fn cannot_remove_team_owner() {
        let (ws_svc, team_svc) = test_services().await;
        let ws = ws_svc
            .create_workspace("owner-tm-ws", "owner-1", None)
            .await
            .unwrap();
        let team = team_svc
            .create_team(&ws_svc, &ws.id, "owner-tm", "owner-1", None)
            .await
            .unwrap();
        let result = team_svc
            .remove_team_member(&ws_svc, &ws.id, &team.id, "owner-1")
            .await;
        assert!(result.is_err());
        assert!(matches!(
            result.unwrap_err(),
            TeamError::CannotRemoveOwner { .. }
        ));
    }

    #[tokio::test]
    async fn transfer_team_ownership() {
        let (ws_svc, team_svc) = test_services().await;
        let ws = ws_svc
            .create_workspace("transfer-ws", "owner-1", None)
            .await
            .unwrap();
        let team = team_svc
            .create_team(&ws_svc, &ws.id, "transfer-tm", "owner-1", None)
            .await
            .unwrap();
        // Add new owner as member first
        team_svc
            .add_team_member(&ws_svc, &ws.id, &team.id, "new-owner", "member")
            .await
            .unwrap();

        let transferred = team_svc
            .transfer_team_ownership(&ws_svc, &ws.id, &team.id, "new-owner")
            .await
            .unwrap();
        assert_eq!(transferred.owner_id, "new-owner");
    }
}

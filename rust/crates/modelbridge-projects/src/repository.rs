//! Project repository — persistence layer for project records.
//!
//! Ported from Python `modelbridge.persistence.repositories.ProjectRepository`.
//!
//! Provides CRUD operations with tenant-scoped filtering and delete-guard
//! queries (agents/workflows referencing a project).

use crate::models::Project;
use modelbridge_common::{ModelBridgeError, errors::ErrorKind};
use sqlx::SqlitePool;
use std::result::Result as StdResult;

/// Error type for project repository operations.
#[derive(Debug, thiserror::Error)]
pub enum ProjectRepositoryError {
    #[error("project not found: {0}")]
    NotFound(String),
    #[error("database error: {0}")]
    Database(#[from] sqlx::Error),
}

impl From<ProjectRepositoryError> for ModelBridgeError {
    fn from(err: ProjectRepositoryError) -> Self {
        match &err {
            ProjectRepositoryError::NotFound(_) => {
                ModelBridgeError::new(ErrorKind::NotFound, err.to_string())
            }
            ProjectRepositoryError::Database(_) => ModelBridgeError::with_source(
                ErrorKind::Database,
                err.to_string(),
                anyhow::Error::msg(err.to_string()),
            ),
        }
    }
}

/// Repository for Project records.
///
/// All operations use the `projects` table. Tenant-scoped operations filter
/// by the `tenant_id` column.
pub struct ProjectRepository {
    pool: SqlitePool,
}

impl ProjectRepository {
    /// Create a new project repository backed by the given connection pool.
    pub fn new(pool: SqlitePool) -> Self {
        Self { pool }
    }

    /// Create a new project record.
    pub async fn create_project(
        &self,
        project: &Project,
    ) -> StdResult<Project, ProjectRepositoryError> {
        sqlx::query(
            "INSERT INTO projects (id, name, business_id, tenant_id, workspace_id, stage,
                description, context_access_policy, status, created_at, updated_at)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11)",
        )
        .bind(&project.id)
        .bind(&project.name)
        .bind(&project.business_id)
        .bind(&project.tenant_id)
        .bind(&project.workspace_id)
        .bind(&project.stage)
        .bind(&project.description)
        .bind(&project.context_access_policy)
        .bind(&project.status)
        .bind(&project.created_at)
        .bind(&project.updated_at)
        .execute(&self.pool)
        .await
        .map_err(ProjectRepositoryError::Database)?;

        Ok(project.clone())
    }

    /// Get a project by ID.
    ///
    /// # Errors
    /// Returns `ProjectRepositoryError::NotFound` if no project matches.
    pub async fn get_project(
        &self,
        project_id: &str,
    ) -> StdResult<Project, ProjectRepositoryError> {
        let row: Option<ProjectRow> = sqlx::query_as(
            "SELECT id, name, business_id, tenant_id, workspace_id, stage, description,
                    context_access_policy, status, created_at, updated_at
             FROM projects WHERE id = ?",
        )
        .bind(project_id)
        .fetch_optional(&self.pool)
        .await
        .map_err(ProjectRepositoryError::Database)?;

        match row {
            Some(row) => Ok(row.into()),
            None => Err(ProjectRepositoryError::NotFound(format!(
                "Project {project_id} not found"
            ))),
        }
    }

    /// List all projects, optionally filtered by tenant ID.
    pub async fn list_projects(
        &self,
        tenant_id: Option<&str>,
    ) -> StdResult<Vec<Project>, ProjectRepositoryError> {
        let rows: Vec<ProjectRow> = match tenant_id {
            Some(tid) => sqlx::query_as(
                "SELECT id, name, business_id, tenant_id, workspace_id, stage, description,
                            context_access_policy, status, created_at, updated_at
                     FROM projects WHERE tenant_id = ? ORDER BY name",
            )
            .bind(tid)
            .fetch_all(&self.pool)
            .await
            .map_err(ProjectRepositoryError::Database)?,
            None => sqlx::query_as(
                "SELECT id, name, business_id, tenant_id, workspace_id, stage, description,
                            context_access_policy, status, created_at, updated_at
                     FROM projects ORDER BY name",
            )
            .fetch_all(&self.pool)
            .await
            .map_err(ProjectRepositoryError::Database)?,
        };

        Ok(rows.into_iter().map(|row| row.into()).collect())
    }

    /// Count projects for a given tenant ID.
    pub async fn count_projects(
        &self,
        tenant_id: &str,
    ) -> StdResult<usize, ProjectRepositoryError> {
        let count: (i64,) = sqlx::query_as("SELECT COUNT(*) FROM projects WHERE tenant_id = ?")
            .bind(tenant_id)
            .fetch_one(&self.pool)
            .await
            .map_err(ProjectRepositoryError::Database)?;

        Ok(count.0 as usize)
    }

    /// Delete a project by ID. Returns true if deleted.
    pub async fn delete_project(
        &self,
        project_id: &str,
    ) -> StdResult<bool, ProjectRepositoryError> {
        let result = sqlx::query("DELETE FROM projects WHERE id = ?")
            .bind(project_id)
            .execute(&self.pool)
            .await
            .map_err(ProjectRepositoryError::Database)?;

        Ok(result.rows_affected() > 0)
    }

    /// List agent IDs referencing a project (for delete guards).
    pub async fn list_agents_for_project(
        &self,
        project_id: &str,
    ) -> StdResult<Vec<String>, ProjectRepositoryError> {
        let rows: Vec<(String,)> = sqlx::query_as("SELECT id FROM agents WHERE project_id = ?")
            .bind(project_id)
            .fetch_all(&self.pool)
            .await
            .map_err(ProjectRepositoryError::Database)?;

        Ok(rows.into_iter().map(|(id,)| id).collect())
    }

    /// List workflow IDs referencing a project (for delete guards).
    pub async fn list_workflows_for_project(
        &self,
        project_id: &str,
    ) -> StdResult<Vec<String>, ProjectRepositoryError> {
        let rows: Vec<(String,)> = sqlx::query_as("SELECT id FROM workflows WHERE project_id = ?")
            .bind(project_id)
            .fetch_all(&self.pool)
            .await
            .map_err(ProjectRepositoryError::Database)?;

        Ok(rows.into_iter().map(|(id,)| id).collect())
    }
}

/// Row helper for sqlx query_as with project columns.
#[derive(Debug, sqlx::FromRow)]
struct ProjectRow {
    id: String,
    name: String,
    business_id: String,
    tenant_id: String,
    workspace_id: String,
    stage: String,
    description: String,
    context_access_policy: String,
    status: String,
    created_at: String,
    updated_at: String,
}

impl From<ProjectRow> for Project {
    fn from(row: ProjectRow) -> Self {
        Self {
            id: row.id,
            name: row.name,
            business_id: row.business_id,
            tenant_id: row.tenant_id,
            workspace_id: row.workspace_id,
            stage: row.stage,
            description: row.description,
            context_access_policy: row.context_access_policy,
            status: row.status,
            created_at: row.created_at,
            updated_at: row.updated_at,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    async fn test_repo() -> ProjectRepository {
        let pool = SqlitePool::connect("sqlite::memory:").await.unwrap();
        // Create all needed tables
        sqlx::query(
            "CREATE TABLE IF NOT EXISTS businesses (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                organization_id TEXT NOT NULL,
                instructions TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            )",
        )
        .execute(&pool)
        .await
        .unwrap();
        sqlx::query(
            "CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                business_id TEXT NOT NULL DEFAULT '',
                tenant_id TEXT,
                workspace_id TEXT NOT NULL DEFAULT '',
                stage TEXT NOT NULL DEFAULT 'plan',
                description TEXT NOT NULL DEFAULT '',
                context_access_policy TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            )",
        )
        .execute(&pool)
        .await
        .unwrap();
        sqlx::query(
            "CREATE TABLE IF NOT EXISTS agents (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                agent_type TEXT NOT NULL,
                project_id TEXT,
                owner_id TEXT,
                status TEXT NOT NULL DEFAULT 'created',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            )",
        )
        .execute(&pool)
        .await
        .unwrap();
        sqlx::query(
            "CREATE TABLE IF NOT EXISTS workflows (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                project_id TEXT,
                status TEXT NOT NULL DEFAULT 'draft',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            )",
        )
        .execute(&pool)
        .await
        .unwrap();
        ProjectRepository::new(pool)
    }

    #[tokio::test]
    async fn create_and_get_project() {
        let repo = test_repo().await;
        let project = Project::new(
            "Website Redesign".to_string(),
            "business-1".to_string(),
            "tenant-1".to_string(),
            Some("Redesign the website".to_string()),
        )
        .unwrap();

        let created = repo.create_project(&project).await.unwrap();
        assert_eq!(created.name, "Website Redesign");
        assert_eq!(created.business_id, "business-1");
        assert_eq!(created.tenant_id, "tenant-1");

        let retrieved = repo.get_project(&created.id).await.unwrap();
        assert_eq!(retrieved.id, created.id);
        assert_eq!(retrieved.name, "Website Redesign");
    }

    #[tokio::test]
    async fn get_nonexistent_project() {
        let repo = test_repo().await;
        let result = repo.get_project("nonexistent").await;
        assert!(result.is_err());
        assert!(matches!(
            result.unwrap_err(),
            ProjectRepositoryError::NotFound(_)
        ));
    }

    #[tokio::test]
    async fn list_projects_by_tenant() {
        let repo = test_repo().await;
        repo.create_project(
            &Project::new(
                "proj-a".to_string(),
                "biz-1".to_string(),
                "tenant-1".to_string(),
                None,
            )
            .unwrap(),
        )
        .await
        .unwrap();
        repo.create_project(
            &Project::new(
                "proj-b".to_string(),
                "biz-1".to_string(),
                "tenant-1".to_string(),
                None,
            )
            .unwrap(),
        )
        .await
        .unwrap();
        repo.create_project(
            &Project::new(
                "proj-c".to_string(),
                "biz-1".to_string(),
                "tenant-2".to_string(),
                None,
            )
            .unwrap(),
        )
        .await
        .unwrap();

        let t1_projects = repo.list_projects(Some("tenant-1")).await.unwrap();
        assert_eq!(t1_projects.len(), 2);

        let t2_projects = repo.list_projects(Some("tenant-2")).await.unwrap();
        assert_eq!(t2_projects.len(), 1);

        let all_projects = repo.list_projects(None).await.unwrap();
        assert_eq!(all_projects.len(), 3);
    }

    #[tokio::test]
    async fn count_projects_by_tenant() {
        let repo = test_repo().await;
        repo.create_project(
            &Project::new(
                "proj-a".to_string(),
                "biz-1".to_string(),
                "tenant-1".to_string(),
                None,
            )
            .unwrap(),
        )
        .await
        .unwrap();
        repo.create_project(
            &Project::new(
                "proj-b".to_string(),
                "biz-1".to_string(),
                "tenant-1".to_string(),
                None,
            )
            .unwrap(),
        )
        .await
        .unwrap();

        let count = repo.count_projects("tenant-1").await.unwrap();
        assert_eq!(count, 2);

        let count = repo.count_projects("tenant-2").await.unwrap();
        assert_eq!(count, 0);
    }

    #[tokio::test]
    async fn delete_project() {
        let repo = test_repo().await;
        let project = repo
            .create_project(
                &Project::new(
                    "to-delete".to_string(),
                    "biz-1".to_string(),
                    "tenant-1".to_string(),
                    None,
                )
                .unwrap(),
            )
            .await
            .unwrap();

        let deleted = repo.delete_project(&project.id).await.unwrap();
        assert!(deleted);

        let result = repo.get_project(&project.id).await;
        assert!(result.is_err());
    }

    #[tokio::test]
    async fn delete_nonexistent_project() {
        let repo = test_repo().await;
        let deleted = repo.delete_project("nonexistent").await.unwrap();
        assert!(!deleted);
    }

    #[tokio::test]
    async fn list_agents_for_project() {
        let repo = test_repo().await;
        let project = repo
            .create_project(
                &Project::new(
                    "proj-with-agents".to_string(),
                    "biz-1".to_string(),
                    "tenant-1".to_string(),
                    None,
                )
                .unwrap(),
            )
            .await
            .unwrap();

        // No agents yet
        let agents = repo.list_agents_for_project(&project.id).await.unwrap();
        assert_eq!(agents.len(), 0);

        // Add an agent
        sqlx::query(
            "INSERT INTO agents (id, name, agent_type, project_id, owner_id, status, created_at, updated_at)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8)",
        )
        .bind("agent-1")
        .bind("Agent One")
        .bind("assistant")
        .bind(&project.id)
        .bind("owner-1")
        .bind("created")
        .bind(chrono::Utc::now().to_rfc3339())
        .bind(chrono::Utc::now().to_rfc3339())
        .execute(&repo.pool)
        .await
        .unwrap();

        let agents = repo.list_agents_for_project(&project.id).await.unwrap();
        assert_eq!(agents.len(), 1);
        assert_eq!(agents[0], "agent-1");
    }

    #[tokio::test]
    async fn list_workflows_for_project() {
        let repo = test_repo().await;
        let project = repo
            .create_project(
                &Project::new(
                    "proj-with-workflows".to_string(),
                    "biz-1".to_string(),
                    "tenant-1".to_string(),
                    None,
                )
                .unwrap(),
            )
            .await
            .unwrap();

        // No workflows yet
        let workflows = repo.list_workflows_for_project(&project.id).await.unwrap();
        assert_eq!(workflows.len(), 0);

        // Add a workflow
        sqlx::query(
            "INSERT INTO workflows (id, name, project_id, status, created_at, updated_at)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6)",
        )
        .bind("workflow-1")
        .bind("Workflow One")
        .bind(&project.id)
        .bind("draft")
        .bind(chrono::Utc::now().to_rfc3339())
        .bind(chrono::Utc::now().to_rfc3339())
        .execute(&repo.pool)
        .await
        .unwrap();

        let workflows = repo.list_workflows_for_project(&project.id).await.unwrap();
        assert_eq!(workflows.len(), 1);
        assert_eq!(workflows[0], "workflow-1");
    }
}

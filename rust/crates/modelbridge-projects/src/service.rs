//! Project service — validation, tenant isolation, and delete guards.
//!
//! Ported from Python `modelbridge.persistence.services.ProjectService`.

use modelbridge_common::{ModelBridgeError, errors::ErrorKind};
use sqlx::SqlitePool;
use std::result::Result as StdResult;

use crate::models::Project;
use crate::repository::ProjectRepository;

/// Error type for project service operations.
#[derive(Debug, thiserror::Error)]
pub enum ProjectServiceError {
    #[error("project not found: {0}")]
    NotFound(String),
    #[error("validation error: {0}")]
    ValidationError(String),
    #[error("cannot delete project '{project_id}': {agents_count} agent(s) reference it")]
    AgentsReference {
        project_id: String,
        agents_count: usize,
    },
    #[error("cannot delete project '{project_id}': {workflows_count} workflow(s) reference it")]
    WorkflowsReference {
        project_id: String,
        workflows_count: usize,
    },
    #[error("database error: {0}")]
    Database(#[from] sqlx::Error),
}

impl From<ProjectServiceError> for ModelBridgeError {
    fn from(err: ProjectServiceError) -> Self {
        match &err {
            ProjectServiceError::NotFound(_) => {
                ModelBridgeError::new(ErrorKind::NotFound, err.to_string())
            }
            ProjectServiceError::ValidationError(_) => {
                ModelBridgeError::new(ErrorKind::InvalidInput, err.to_string())
            }
            ProjectServiceError::AgentsReference { .. }
            | ProjectServiceError::WorkflowsReference { .. } => {
                ModelBridgeError::new(ErrorKind::Conflict, err.to_string())
            }
            ProjectServiceError::Database(_) => ModelBridgeError::with_source(
                ErrorKind::Database,
                err.to_string(),
                anyhow::Error::msg(err.to_string()),
            ),
        }
    }
}

impl From<crate::repository::ProjectRepositoryError> for ProjectServiceError {
    fn from(err: crate::repository::ProjectRepositoryError) -> Self {
        match err {
            crate::repository::ProjectRepositoryError::NotFound(msg) => {
                ProjectServiceError::NotFound(msg)
            }
            crate::repository::ProjectRepositoryError::Database(e) => {
                ProjectServiceError::Database(e)
            }
        }
    }
}

/// Service for project lifecycle management.
///
/// All operations are scoped to an optional tenant ID. When a tenant ID is
/// provided, project access is restricted to that tenant's projects.
pub struct ProjectService {
    pool: SqlitePool,
}

impl ProjectService {
    /// Create a new project service backed by the given connection pool.
    pub fn new(pool: SqlitePool) -> Self {
        Self { pool }
    }

    /// Create a new project.
    ///
    /// The project is associated with the given tenant ID (if any).
    ///
    /// # Errors
    /// Returns `ProjectServiceError::ValidationError` if the name is blank.
    pub async fn create_project(
        &self,
        tenant_id: Option<&str>,
        name: &str,
        description: Option<&str>,
    ) -> StdResult<Project, ProjectServiceError> {
        let tid = tenant_id.unwrap_or("");

        let project = Project::new(
            name.to_string(),
            tid.to_string(), // business_id = tenant_id (same isolation boundary)
            tid.to_string(), // tenant_id
            description.map(|d| d.to_string()),
        )
        .map_err(ProjectServiceError::ValidationError)?;

        // Persist to database
        let repo = ProjectRepository::new(self.pool.clone());
        repo.create_project(&project).await?;

        Ok(project)
    }

    /// Get a project by ID with tenant isolation check.
    ///
    /// If a tenant ID is provided and the project belongs to a different
    /// tenant, returns `NotFound`.
    ///
    /// # Errors
    /// Returns `ProjectServiceError::NotFound` if the project doesn't exist
    /// or doesn't belong to the current tenant.
    pub async fn get_project(
        &self,
        tenant_id: Option<&str>,
        project_id: &str,
    ) -> StdResult<Project, ProjectServiceError> {
        let repo = ProjectRepository::new(self.pool.clone());
        let project = repo.get_project(project_id).await?;

        // Tenant isolation check
        if let Some(tid) = tenant_id
            && project.tenant_id != tid
            && !project.tenant_id.is_empty()
        {
            return Err(ProjectServiceError::NotFound(format!(
                "Project {project_id} not found"
            )));
        }

        Ok(project)
    }

    /// List all projects for a given tenant.
    ///
    /// If no tenant ID is provided, returns all projects.
    pub async fn list_projects(
        &self,
        tenant_id: Option<&str>,
    ) -> StdResult<Vec<Project>, ProjectServiceError> {
        let repo = ProjectRepository::new(self.pool.clone());
        repo.list_projects(tenant_id)
            .await
            .map_err(ProjectServiceError::from)
    }

    /// Count projects for a given tenant.
    ///
    /// # Errors
    /// Returns `ProjectServiceError::NotFound` if tenant_id is empty.
    pub async fn count_projects(&self, tenant_id: &str) -> StdResult<usize, ProjectServiceError> {
        if tenant_id.is_empty() {
            return Err(ProjectServiceError::NotFound(
                "no active tenant context".to_string(),
            ));
        }
        let repo = ProjectRepository::new(self.pool.clone());
        repo.count_projects(tenant_id)
            .await
            .map_err(ProjectServiceError::from)
    }

    /// Delete a project by ID with tenant isolation and delete guards.
    ///
    /// Refuses deletion if agents or workflows reference the project.
    ///
    /// # Errors
    /// Returns `ProjectServiceError::NotFound` if the project doesn't exist
    /// or doesn't belong to the current tenant.
    /// Returns `ProjectServiceError::AgentsReference` if agents reference the project.
    /// Returns `ProjectServiceError::WorkflowsReference` if workflows reference the project.
    pub async fn delete_project(
        &self,
        tenant_id: Option<&str>,
        project_id: &str,
    ) -> StdResult<(), ProjectServiceError> {
        let repo = ProjectRepository::new(self.pool.clone());

        let project = repo.get_project(project_id).await?;

        // Tenant isolation check
        if let Some(tid) = tenant_id
            && project.tenant_id != tid
            && !project.tenant_id.is_empty()
        {
            return Err(ProjectServiceError::NotFound(format!(
                "Project {project_id} not found"
            )));
        }

        // Guard: refuse deletion if agents reference this project
        let agents = repo.list_agents_for_project(project_id).await?;
        if !agents.is_empty() {
            return Err(ProjectServiceError::AgentsReference {
                project_id: project_id.to_string(),
                agents_count: agents.len(),
            });
        }

        // Guard: refuse deletion if workflows reference this project
        let workflows = repo.list_workflows_for_project(project_id).await?;
        if !workflows.is_empty() {
            return Err(ProjectServiceError::WorkflowsReference {
                project_id: project_id.to_string(),
                workflows_count: workflows.len(),
            });
        }

        repo.delete_project(project_id)
            .await
            .map_err(ProjectServiceError::from)?;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    // Unit tests for error types (integration tests use the full service)
    #[test]
    fn project_service_error_not_found() {
        let err = ProjectServiceError::NotFound("proj-1".to_string());
        assert!(err.to_string().contains("proj-1"));
        assert!(err.to_string().contains("not found"));
    }

    #[test]
    fn project_service_error_validation() {
        let err = ProjectServiceError::ValidationError("name blank".to_string());
        assert!(err.to_string().contains("validation error"));
    }

    #[test]
    fn project_service_error_agents_reference() {
        let err = ProjectServiceError::AgentsReference {
            project_id: "proj-1".to_string(),
            agents_count: 2,
        };
        assert!(err.to_string().contains("proj-1"));
        assert!(err.to_string().contains("2 agent(s) reference it"));
    }

    #[test]
    fn project_service_error_workflows_reference() {
        let err = ProjectServiceError::WorkflowsReference {
            project_id: "proj-1".to_string(),
            workflows_count: 3,
        };
        assert!(err.to_string().contains("proj-1"));
        assert!(err.to_string().contains("3 workflow(s) reference it"));
    }
}

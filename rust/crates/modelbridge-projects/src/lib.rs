//! Project management for ModelBridge.
//!
//! Ported from Python `modelbridge.persistence.services`.

pub mod models;

pub use models::{Project, ProjectStage};

/// Project service for managing projects.
pub struct ProjectService {
    projects: tokio::sync::RwLock<std::collections::HashMap<String, Project>>,
}

impl ProjectService {
    pub fn new() -> Self {
        Self {
            projects: tokio::sync::RwLock::new(std::collections::HashMap::new()),
        }
    }

    pub async fn create(&self, name: &str, stage: ProjectStage) -> Project {
        let project = Project::new(name, stage);
        let id = project.id.clone();
        self.projects
            .write()
            .await
            .insert(id.clone(), project.clone());
        project
    }

    pub async fn get(&self, id: &str) -> Option<Project> {
        self.projects.read().await.get(id).cloned()
    }

    pub async fn list(&self) -> Vec<Project> {
        self.projects.read().await.values().cloned().collect()
    }

    pub async fn update_stage(&self, id: &str, stage: ProjectStage) -> Option<Project> {
        let mut projects = self.projects.write().await;
        let project = projects.get_mut(id)?;
        project.stage = stage;
        project.updated_at = chrono::Utc::now().to_rfc3339();
        Some(project.clone())
    }

    pub async fn delete(&self, id: &str) -> bool {
        self.projects.write().await.remove(id).is_some()
    }
}

impl Default for ProjectService {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn project_create_and_get() {
        let service = ProjectService::new();
        let project = service.create("test-project", ProjectStage::Planning).await;
        assert_eq!(project.name, "test-project");
        assert_eq!(project.stage, ProjectStage::Planning);

        let retrieved = service.get(&project.id).await.unwrap();
        assert_eq!(retrieved.id, project.id);
    }

    #[tokio::test]
    async fn project_list() {
        let service = ProjectService::new();
        service.create("p1", ProjectStage::Planning).await;
        service.create("p2", ProjectStage::Active).await;
        service.create("p3", ProjectStage::Completed).await;

        let all = service.list().await;
        assert_eq!(all.len(), 3);
    }

    #[tokio::test]
    async fn project_update_stage() {
        let service = ProjectService::new();
        let project = service.create("test-project", ProjectStage::Planning).await;
        let updated = service
            .update_stage(&project.id, ProjectStage::Active)
            .await
            .unwrap();
        assert_eq!(updated.stage, ProjectStage::Active);
    }

    #[tokio::test]
    async fn project_delete() {
        let service = ProjectService::new();
        let project = service.create("test-project", ProjectStage::Planning).await;
        assert!(service.delete(&project.id).await);
        assert!(service.get(&project.id).await.is_none());
    }

    #[tokio::test]
    async fn project_default() {
        let _: ProjectService = Default::default();
    }
}

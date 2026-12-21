//! Workspace service for ModelBridge business layer.
//!
//! Ported from Python `modelbridge.workspaces.service`.

use crate::models::{Business, Project};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

/// A workspace within a project.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Workspace {
    pub id: String,
    pub project_id: String,
    pub name: String,
    pub created_at: String,
    pub updated_at: String,
}

impl Workspace {
    pub fn new(project_id: &str, name: &str) -> Self {
        let now = chrono::Utc::now().to_rfc3339();
        Self {
            id: uuid::Uuid::new_v4().to_string(),
            project_id: project_id.to_string(),
            name: name.to_string(),
            created_at: now.clone(),
            updated_at: now,
        }
    }
}

/// Workspace service for CRUD operations on workspaces.
pub struct WorkspaceService {
    workspaces: HashMap<String, Workspace>,
    by_project: HashMap<String, Vec<String>>,
}

impl WorkspaceService {
    pub fn new() -> Self {
        Self {
            workspaces: HashMap::new(),
            by_project: HashMap::new(),
        }
    }

    pub fn create(&mut self, project_id: &str, name: &str) -> Workspace {
        let workspace = Workspace::new(project_id, name);
        let id = workspace.id.clone();
        self.workspaces.insert(id.clone(), workspace.clone());
        self.by_project
            .entry(project_id.to_string())
            .or_default()
            .push(id);
        workspace
    }

    pub fn get(&self, id: &str) -> Option<&Workspace> {
        self.workspaces.get(id)
    }

    pub fn list_for_project(&self, project_id: &str) -> Vec<&Workspace> {
        self.by_project
            .get(project_id)
            .map(|ids| {
                ids.iter()
                    .filter_map(|id| self.workspaces.get(id))
                    .collect()
            })
            .unwrap_or_default()
    }

    pub fn delete(&mut self, id: &str) -> bool {
        if let Some(workspace) = self.workspaces.remove(id) {
            if let Some(ids) = self.by_project.get_mut(&workspace.project_id) {
                ids.retain(|pid| pid != id);
            }
            true
        } else {
            false
        }
    }
}

impl Default for WorkspaceService {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn workspace_create_and_get() {
        let mut service = WorkspaceService::new();
        let workspace = service.create("proj-1", "workspace-1");
        assert_eq!(workspace.name, "workspace-1");
        assert_eq!(workspace.project_id, "proj-1");

        let retrieved = service.get(&workspace.id).unwrap();
        assert_eq!(retrieved.id, workspace.id);
    }

    #[test]
    fn workspace_list_for_project() {
        let mut service = WorkspaceService::new();
        service.create("proj-1", "ws1");
        service.create("proj-1", "ws2");
        service.create("proj-2", "ws3");

        let proj1 = service.list_for_project("proj-1");
        assert_eq!(proj1.len(), 2);

        let proj2 = service.list_for_project("proj-2");
        assert_eq!(proj2.len(), 1);
    }

    #[test]
    fn workspace_delete() {
        let mut service = WorkspaceService::new();
        let workspace = service.create("proj-1", "ws1");
        assert!(service.delete(&workspace.id));
        assert!(service.get(&workspace.id).is_none());
        assert!(!service.delete(&workspace.id));
    }

    #[test]
    fn workspace_default() {
        let _: WorkspaceService = Default::default();
    }
}

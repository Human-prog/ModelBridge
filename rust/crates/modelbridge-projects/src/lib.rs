//! Project management module for ModelBridge.
//!
//! Ported from Python `modelbridge.persistence.repositories.ProjectRepository` and
//! `modelbridge.persistence.services.ProjectService`.
//!
//! Provides project CRUD with tenant-scoped isolation, validation, and delete
//! guards that prevent removing projects referenced by agents or workflows.
//!
//! # Design
//!
//! - **Persistence**: projects stored in the `projects` table via SQLx + SQLite
//! - **Tenant isolation**: all operations respect the active `TenantContext`
//! - **Validation**: project names must not be blank
//! - **Delete guards**: refuse deletion if agents or workflows reference the project
//! - **Fail-closed**: database errors propagate; silent fallbacks are not used

pub mod models;
pub mod repository;
pub mod service;

pub use models::{Project, ProjectStage};
pub use repository::ProjectRepository;
pub use service::{ProjectService, ProjectServiceError};

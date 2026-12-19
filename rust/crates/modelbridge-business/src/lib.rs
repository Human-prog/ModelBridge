//! Business domain module for ModelBridge.
//!
//! Provides organization, business, project, workspace, membership, and team
//! management — ported from Python `modelbridge.business` and
//! `modelbridge.workspaces.service`.
//!
//! # Design
//!
//! - **Hierarchy**: Account → Organization → Business → Project
//! - **Workspace management**: workspaces, memberships, teams, team memberships
//! - **Session-scoped context**: active business/project/organization context
//! - **Default deny**: agents have no business/project access unless explicitly permitted
//! - **Tenant isolation**: all operations respect the active `TenantContext`
//! - **Fail-closed**: database errors propagate; silent fallbacks are not used

pub mod context;
pub mod membership;
pub mod models;
pub mod permissions;
pub mod team;
pub mod workspace;

pub use context::{BusinessContext, SessionContext};
pub use membership::{MembershipRole, WorkspaceMembership, WorkspaceMembershipService};
pub use models::{Account, Business, BusinessStatus, Organization, Project, ProjectStage};
pub use permissions::{AgentBusinessPermissionError, AgentPermissions, DefaultDeny};
pub use team::{Team, TeamError, TeamMembership, TeamService};
pub use workspace::{Workspace, WorkspaceError, WorkspaceService};

//! Session-scoped business/project/organization context.
//!
//! Ported from Python `modelbridge.business` context switching functions.
//!
//! # Design
//!
//! - **Session-scoped**: context lives for the duration of a session/request
//! - **Context invalidation**: always cleared on any switch attempt so a failed
//!   switch never leaves stale context behind
//! - **Default state**: no context active (all IDs are `None`)

use serde::{Deserialize, Serialize};

/// The current active business/project/organization context.
///
/// All fields are `None` when no context is active.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq, Default)]
pub struct SessionContext {
    pub organization_id: Option<String>,
    pub business_id: Option<String>,
    pub project_id: Option<String>,
}

impl SessionContext {
    /// Create a new empty context (nothing active).
    pub fn new() -> Self {
        Self::default()
    }

    /// Returns `true` if any context is active.
    pub fn has_context(&self) -> bool {
        self.business_id.is_some() || self.organization_id.is_some() || self.project_id.is_some()
    }

    /// Returns the current organization context as a serializable map.
    pub fn to_map(&self) -> serde_json::Value {
        serde_json::json!({
            "organization_id": self.organization_id,
            "business_id": self.business_id,
            "project_id": self.project_id,
            "has_context": self.has_context(),
        })
    }
}

/// Session-scoped context manager.
///
/// Provides organization/business/project context switching with mandatory
/// context invalidation on every switch attempt.
pub struct BusinessContext {
    context: SessionContext,
}

impl Default for BusinessContext {
    fn default() -> Self {
        Self::new()
    }
}

impl BusinessContext {
    /// Create a new empty business context.
    pub fn new() -> Self {
        Self {
            context: SessionContext::new(),
        }
    }

    /// Switch to a new business (and optionally project).
    ///
    /// Always clears existing context first (context invalidation) so a failed
    /// switch never leaves stale context behind.
    ///
    /// Returns `false` if `new_business_id` is empty or not a valid string.
    pub fn switch_organization(&mut self, new_business_id: &str, project_id: Option<&str>) -> bool {
        // Always clear existing context first
        self.context.organization_id = None;
        self.context.business_id = None;
        self.context.project_id = None;

        // Validate the business_id is a non-empty string
        if new_business_id.trim().is_empty() {
            return false;
        }

        // Set the new active context
        self.context.business_id = Some(new_business_id.to_string());
        self.context.project_id = project_id.map(|p| p.to_string());
        true
    }

    /// Set the active organization context.
    ///
    /// Clears business and project context when an organization is set.
    pub fn set_organization_context(&mut self, organization_id: &str) {
        self.context.organization_id = Some(organization_id.to_string());
        self.context.business_id = None;
        self.context.project_id = None;
    }

    /// Set the active business/project context directly.
    ///
    /// Must pass permission checks before being allowed (caller responsibility).
    pub fn set_active_context(&mut self, business_id: &str, project_id: Option<&str>) {
        self.context.business_id = Some(business_id.to_string());
        self.context.project_id = project_id.map(|p| p.to_string());
    }

    /// Clear the active business/project context.
    pub fn clear_active_context(&mut self) {
        self.context.business_id = None;
        self.context.project_id = None;
    }

    /// Clear the active organization context.
    pub fn clear_organization_context(&mut self) {
        self.context.organization_id = None;
        self.context.business_id = None;
        self.context.project_id = None;
    }

    /// Force clear all active context and return the previous context for audit.
    pub fn force_clear_context(&mut self) -> SessionContext {
        let previous = self.context.clone();
        self.context = SessionContext::new();
        previous
    }

    /// Get the current context.
    pub fn context(&self) -> &SessionContext {
        &self.context
    }

    /// Returns `true` if any context is active.
    pub fn has_context(&self) -> bool {
        self.context.has_context()
    }

    /// Validate that the current session has access to the specified business.
    ///
    /// Returns `true` if access is permitted, `false` otherwise.
    /// When no business is active, access is permitted (no restriction).
    pub fn validate_business_access(&self, business_id: &str) -> bool {
        let current = self.context.business_id.as_deref();
        match current {
            None => true, // No restriction when no business active
            Some(current_id) => current_id == business_id,
        }
    }

    /// Check if the current session has permission for an organization.
    ///
    /// Default deny: if no organization is active, no organization has permission.
    pub fn is_organization_permitted(&self, organization_id: &str) -> bool {
        match self.context.organization_id.as_deref() {
            None => false,
            Some(current_id) => current_id == organization_id,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn default_context_is_empty() {
        let ctx = SessionContext::new();
        assert!(!ctx.has_context());
        assert!(ctx.organization_id.is_none());
        assert!(ctx.business_id.is_none());
        assert!(ctx.project_id.is_none());
    }

    #[test]
    fn switch_organization_clears_stale_context() {
        let mut ctx = BusinessContext::new();
        // Set some context first
        ctx.set_active_context("old-biz", Some("old-proj"));
        assert!(ctx.has_context());

        // Switch to a new business — old context should be cleared
        assert!(ctx.switch_organization("new-biz", Some("new-proj")));
        assert_eq!(ctx.context().business_id.as_deref(), Some("new-biz"));
        assert_eq!(ctx.context().project_id.as_deref(), Some("new-proj"));
        assert!(ctx.context().organization_id.is_none());
    }

    #[test]
    fn switch_organization_rejects_empty_id() {
        let mut ctx = BusinessContext::new();
        assert!(!ctx.switch_organization("", None));
        assert!(!ctx.switch_organization("   ", None));
        assert!(!ctx.has_context());
    }

    #[test]
    fn set_organization_context_clears_business() {
        let mut ctx = BusinessContext::new();
        ctx.set_active_context("biz-1", Some("proj-1"));
        assert!(ctx.has_context());

        ctx.set_organization_context("org-1");
        assert_eq!(ctx.context().organization_id.as_deref(), Some("org-1"));
        assert!(ctx.context().business_id.is_none());
        assert!(ctx.context().project_id.is_none());
    }

    #[test]
    fn force_clear_returns_previous() {
        let mut ctx = BusinessContext::new();
        ctx.set_active_context("biz-1", Some("proj-1"));
        let previous = ctx.force_clear_context();
        assert_eq!(previous.business_id.as_deref(), Some("biz-1"));
        assert_eq!(previous.project_id.as_deref(), Some("proj-1"));
        assert!(!ctx.has_context());
    }

    #[test]
    fn validate_business_access_no_context_allows() {
        let ctx = BusinessContext::new();
        assert!(ctx.validate_business_access("any-biz"));
    }

    #[test]
    fn validate_business_access_matching_allows() {
        let mut ctx = BusinessContext::new();
        ctx.switch_organization("biz-1", None);
        assert!(ctx.validate_business_access("biz-1"));
        assert!(!ctx.validate_business_access("biz-2"));
    }

    #[test]
    fn is_organization_permitted_default_deny() {
        let ctx = BusinessContext::new();
        assert!(!ctx.is_organization_permitted("org-1"));
    }

    #[test]
    fn is_organization_permitted_matching_allows() {
        let mut ctx = BusinessContext::new();
        ctx.set_organization_context("org-1");
        assert!(ctx.is_organization_permitted("org-1"));
        assert!(!ctx.is_organization_permitted("org-2"));
    }
}

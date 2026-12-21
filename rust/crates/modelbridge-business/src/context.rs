//! Business context management.
//!
//! Ported from Python `modelbridge.business.context`.

use serde::{Deserialize, Serialize};
use std::collections::HashSet;

/// Business context for session management.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct BusinessContext {
    pub current_business_id: Option<String>,
    pub current_project_id: Option<String>,
    pub accessible_businesses: HashSet<String>,
    pub accessible_projects: HashSet<String>,
}

impl BusinessContext {
    /// Create a new empty business context.
    pub fn new() -> Self {
        Self {
            current_business_id: None,
            current_project_id: None,
            accessible_businesses: HashSet::new(),
            accessible_projects: HashSet::new(),
        }
    }

    /// Switch the current business.
    pub fn switch_business(&mut self, business_id: &str) -> bool {
        if self.accessible_businesses.contains(business_id) {
            self.current_business_id = Some(business_id.to_string());
            self.current_project_id = None;
            true
        } else {
            false
        }
    }

    /// Set the current project (must be within current business).
    pub fn set_project(&mut self, project_id: &str) -> bool {
        if self.accessible_projects.contains(project_id) {
            self.current_project_id = Some(project_id.to_string());
            true
        } else {
            false
        }
    }

    /// Clear the current business context.
    pub fn clear(&mut self) {
        self.current_business_id = None;
        self.current_project_id = None;
    }

    /// Force clear all context including accessible sets.
    pub fn force_clear(&mut self) {
        self.clear();
        self.accessible_businesses.clear();
        self.accessible_projects.clear();
    }

    /// Add an accessible business.
    pub fn add_accessible_business(&mut self, business_id: &str) {
        self.accessible_businesses.insert(business_id.to_string());
    }

    /// Add an accessible project.
    pub fn add_accessible_project(&mut self, project_id: &str) {
        self.accessible_projects.insert(project_id.to_string());
    }

    /// Check if a business is accessible.
    pub fn is_business_accessible(&self, business_id: &str) -> bool {
        self.accessible_businesses.contains(business_id)
    }

    /// Check if a project is accessible.
    pub fn is_project_accessible(&self, project_id: &str) -> bool {
        self.accessible_projects.contains(project_id)
    }
}

impl Default for BusinessContext {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn context_switch_business() {
        let mut ctx = BusinessContext::new();
        ctx.add_accessible_business("biz-1");
        assert!(ctx.switch_business("biz-1"));
        assert_eq!(ctx.current_business_id, Some("biz-1".to_string()));
        assert!(!ctx.switch_business("biz-2"));
    }

    #[test]
    fn context_set_project() {
        let mut ctx = BusinessContext::new();
        ctx.add_accessible_project("proj-1");
        assert!(ctx.set_project("proj-1"));
        assert_eq!(ctx.current_project_id, Some("proj-1".to_string()));
        assert!(!ctx.set_project("proj-2"));
    }

    #[test]
    fn context_clear() {
        let mut ctx = BusinessContext::new();
        ctx.add_accessible_business("biz-1");
        ctx.add_accessible_project("proj-1");
        ctx.switch_business("biz-1");
        ctx.set_project("proj-1");
        ctx.clear();
        assert!(ctx.current_business_id.is_none());
        assert!(ctx.current_project_id.is_none());
        // Accessible sets should remain
        assert!(ctx.is_business_accessible("biz-1"));
    }

    #[test]
    fn context_force_clear() {
        let mut ctx = BusinessContext::new();
        ctx.add_accessible_business("biz-1");
        ctx.add_accessible_project("proj-1");
        ctx.switch_business("biz-1");
        ctx.force_clear();
        assert!(ctx.current_business_id.is_none());
        assert!(ctx.current_project_id.is_none());
        assert!(!ctx.is_business_accessible("biz-1"));
        assert!(!ctx.is_project_accessible("proj-1"));
    }

    #[test]
    fn context_default() {
        let ctx = BusinessContext::default();
        assert!(ctx.current_business_id.is_none());
        assert!(ctx.current_project_id.is_none());
        assert!(ctx.accessible_businesses.is_empty());
    }
}

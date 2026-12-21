//! Health check types for infrastructure monitor.

use async_trait::async_trait;
use chrono::Utc;
use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use std::time::Duration;

/// Health status of a component.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum HealthStatus {
    Healthy,
    Degraded,
    Unhealthy,
}

impl std::fmt::Display for HealthStatus {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            HealthStatus::Healthy => write!(f, "healthy"),
            HealthStatus::Degraded => write!(f, "degraded"),
            HealthStatus::Unhealthy => write!(f, "unhealthy"),
        }
    }
}

/// A component being monitored.
#[derive(Debug, Clone, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct Component {
    pub id: String,
    pub name: String,
    pub component_type: String,
}

impl Component {
    pub fn new(id: &str, name: &str, component_type: &str) -> Self {
        Self {
            id: id.to_string(),
            name: name.to_string(),
            component_type: component_type.to_string(),
        }
    }
}

/// Unique check identifier.
#[derive(Debug, Clone, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct CheckId(pub String);

impl CheckId {
    pub fn new(id: &str) -> Self {
        Self(id.to_string())
    }
}

/// Context for running a health check.
#[derive(Debug, Clone)]
pub struct CheckContext {
    pub component: Component,
    pub timeout: Duration,
    pub tags: HashSet<String>,
}

/// Result of a health check.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct HealthCheck {
    pub check_id: CheckId,
    pub component: Component,
    pub status: HealthStatus,
    pub latency_ms: u64,
    pub message: String,
    pub checked_at: String,
}

/// Trait for running health checks.
#[async_trait::async_trait]
pub trait HealthCheckRunner: Send + Sync {
    async fn run(&self, ctx: &CheckContext) -> Result<HealthCheck, String>;
}

impl Default for HealthStatus {
    fn default() -> Self {
        HealthStatus::Healthy
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn health_status_display() {
        assert_eq!(HealthStatus::Healthy.to_string(), "healthy");
        assert_eq!(HealthStatus::Degraded.to_string(), "degraded");
        assert_eq!(HealthStatus::Unhealthy.to_string(), "unhealthy");
    }

    #[test]
    fn component_creation() {
        let component = Component::new("comp-1", "Database", "database");
        assert_eq!(component.id, "comp-1");
        assert_eq!(component.name, "Database");
    }

    #[test]
    fn check_id_creation() {
        let id = CheckId::new("check-1");
        assert_eq!(id.0, "check-1");
    }
}

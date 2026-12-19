//! Infrastructure health check types and traits.

use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::HashMap;
use std::time::Duration;
use uuid::Uuid;

/// Unique identifier for a health check.
#[derive(Debug, Clone, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct CheckId(pub String);

/// High-level component grouping.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Component {
    OracleHost,
    Tailscale,
    Ssh,
    SystemResources,
    DeploymentServices,
    CloudflareTunnel,
    ModelBridgeApi,
    Database,
    Connectors,
    GitHubActions,
}

/// Overall health status.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum HealthStatus {
    Healthy,
    Degraded,
    Unavailable,
    Blocked,
    NotVerified,
}

impl HealthStatus {
    /// Exit code mapping for CLI.
    pub fn exit_code(self) -> i32 {
        match self {
            HealthStatus::Healthy | HealthStatus::Degraded => 0,
            HealthStatus::Unavailable | HealthStatus::Blocked => 1,
            HealthStatus::NotVerified => 2,
        }
    }
}

/// Result of a single health check.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct HealthCheck {
    pub id: CheckId,
    pub component: Component,
    pub status: HealthStatus,
    pub timestamp: DateTime<Utc>,
    pub duration: Duration,
    pub summary: String,
    #[serde(default, skip_serializing_if = "Value::is_null")]
    pub diagnostics: Value,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub failure_reason: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub remediation: Option<String>,
}

impl HealthCheck {
    pub fn healthy(id: CheckId, component: Component, summary: impl Into<String>) -> Self {
        Self {
            id,
            component,
            status: HealthStatus::Healthy,
            timestamp: Utc::now(),
            duration: Duration::ZERO,
            summary: summary.into(),
            diagnostics: Value::Null,
            failure_reason: None,
            remediation: None,
        }
    }

    pub fn degraded(
        id: CheckId,
        component: Component,
        summary: impl Into<String>,
        diagnostics: Value,
    ) -> Self {
        Self {
            id,
            component,
            status: HealthStatus::Degraded,
            timestamp: Utc::now(),
            duration: Duration::ZERO,
            summary: summary.into(),
            diagnostics,
            failure_reason: None,
            remediation: None,
        }
    }

    pub fn unavailable(
        id: CheckId,
        component: Component,
        summary: impl Into<String>,
        reason: impl Into<String>,
    ) -> Self {
        Self {
            id,
            component,
            status: HealthStatus::Unavailable,
            timestamp: Utc::now(),
            duration: Duration::ZERO,
            summary: summary.into(),
            diagnostics: Value::Null,
            failure_reason: Some(reason.into()),
            remediation: None,
        }
    }

    pub fn blocked(
        id: CheckId,
        component: Component,
        summary: impl Into<String>,
        reason: impl Into<String>,
        remediation: impl Into<String>,
    ) -> Self {
        Self {
            id,
            component,
            status: HealthStatus::Blocked,
            timestamp: Utc::now(),
            duration: Duration::ZERO,
            summary: summary.into(),
            diagnostics: Value::Null,
            failure_reason: Some(reason.into()),
            remediation: Some(remediation.into()),
        }
    }

    pub fn not_verified(
        id: CheckId,
        component: Component,
        summary: impl Into<String>,
        reason: impl Into<String>,
    ) -> Self {
        Self {
            id,
            component,
            status: HealthStatus::NotVerified,
            timestamp: Utc::now(),
            duration: Duration::ZERO,
            summary: summary.into(),
            diagnostics: Value::Null,
            failure_reason: Some(reason.into()),
            remediation: None,
        }
    }

    pub fn with_duration(mut self, d: Duration) -> Self {
        self.duration = d;
        self
    }

    pub fn with_remediation(mut self, r: impl Into<String>) -> Self {
        self.remediation = Some(r.into());
        self
    }
}

/// Trait for executable health checks.
#[async_trait::async_trait]
pub trait HealthCheckRunner: Send + Sync {
    fn id(&self) -> CheckId;
    fn component(&self) -> Component;
    async fn run(&self, ctx: &CheckContext) -> anyhow::Result<HealthCheck>;
}

/// Context provided to checks (config, clients, cached state).
#[derive(Clone)]
pub struct CheckContext {
    pub config: MonitorConfig,
    pub http_client: reqwest::blocking::Client,
    pub ssh_session: Option<ssh2::Session>,
    pub cache: std::sync::Arc<tokio::sync::RwLock<CheckCache>>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct MonitorConfig {
    pub thresholds: Thresholds,
    pub intervals: Intervals,
    pub oracle: OracleConfig,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Thresholds {
    pub disk_warning_pct: u8,
    pub disk_critical_pct: u8,
    pub memory_warning_pct: u8,
    pub memory_critical_pct: u8,
    pub cpu_sustained_warning_pct: u8,
    pub cpu_sustained_critical_pct: u8,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Intervals {
    pub oracle_full_check_secs: u64,
    pub tailscale_ping_secs: u64,
    pub ssh_auth_secs: u64,
    pub resource_check_secs: u64,
    pub deployment_services_secs: u64,
    pub cloudflare_tunnel_secs: u64,
    pub api_health_secs: u64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct OracleConfig {
    pub host: Option<String>,
    pub ssh_user: Option<String>,
    pub ssh_key_path: Option<String>,
    pub tailscale_ip: Option<String>,
}

impl Default for MonitorConfig {
    fn default() -> Self {
        Self {
            thresholds: Thresholds {
                disk_warning_pct: 75,
                disk_critical_pct: 90,
                memory_warning_pct: 80,
                memory_critical_pct: 95,
                cpu_sustained_warning_pct: 80,
                cpu_sustained_critical_pct: 95,
            },
            intervals: Intervals {
                oracle_full_check_secs: 300,
                tailscale_ping_secs: 60,
                ssh_auth_secs: 300,
                resource_check_secs: 60,
                deployment_services_secs: 120,
                cloudflare_tunnel_secs: 120,
                api_health_secs: 30,
            },
            oracle: OracleConfig::default(),
        }
    }
}

impl Default for OracleConfig {
    fn default() -> Self {
        Self {
            host: std::env::var("ORACLE_HOST").ok(),
            ssh_user: std::env::var("ORACLE_SSH_USER").ok(),
            ssh_key_path: std::env::var("ORACLE_SSH_KEY").ok(),
            tailscale_ip: std::env::var("ORACLE_TAILSCALE_IP").ok(),
        }
    }
}

#[derive(Debug, Default)]
pub struct CheckCache {
    inner: HashMap<CheckId, HealthCheck>,
}

impl CheckCache {
    pub fn get(&self, id: &CheckId) -> Option<&HealthCheck> {
        self.inner.get(id)
    }
    pub fn set(&mut self, check: HealthCheck) {
        self.inner.insert(check.id.clone(), check);
    }
}

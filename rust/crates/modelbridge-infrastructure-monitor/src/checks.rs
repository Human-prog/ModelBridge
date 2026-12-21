//! Built-in health checks for infrastructure monitor.

use crate::check::{
    CheckContext, CheckId, Component, HealthCheck, HealthCheckRunner, HealthStatus,
};
use async_trait::async_trait;
use chrono::Utc;
use std::time::Instant;

/// A check that always reports healthy.
pub struct AlwaysHealthyCheck;

#[async_trait::async_trait]
impl HealthCheckRunner for AlwaysHealthyCheck {
    async fn run(&self, ctx: &CheckContext) -> Result<HealthCheck, String> {
        let start = Instant::now();
        Ok(HealthCheck {
            check_id: CheckId::new("always-healthy"),
            component: ctx.component.clone(),
            status: HealthStatus::Healthy,
            latency_ms: start.elapsed().as_millis() as u64,
            message: "always healthy".to_string(),
            checked_at: chrono::Utc::now().to_rfc3339(),
        })
    }
}

/// A check that always reports unhealthy.
pub struct AlwaysUnhealthyCheck;

#[async_trait::async_trait]
impl HealthCheckRunner for AlwaysUnhealthyCheck {
    async fn run(&self, ctx: &CheckContext) -> Result<HealthCheck, String> {
        let start = Instant::now();
        Ok(HealthCheck {
            check_id: CheckId::new("always-unhealthy"),
            component: ctx.component.clone(),
            status: HealthStatus::Unhealthy,
            latency_ms: start.elapsed().as_millis() as u64,
            message: "always unhealthy".to_string(),
            checked_at: chrono::Utc::now().to_rfc3339(),
        })
    }
}

/// A check runner that combines multiple checks.
pub struct CompositeCheckRunner {
    runners: Vec<Box<dyn HealthCheckRunner>>,
}

impl CompositeCheckRunner {
    pub fn new() -> Self {
        Self {
            runners: Vec::new(),
        }
    }

    pub fn add_runner(&mut self, runner: Box<dyn HealthCheckRunner>) {
        self.runners.push(runner);
    }

    pub async fn run_all(&self, ctx: &CheckContext) -> Vec<Result<HealthCheck, String>> {
        let mut results = Vec::new();
        for runner in &self.runners {
            results.push(runner.run(ctx).await);
        }
        results
    }
}

impl Default for CompositeCheckRunner {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::check::CheckContext;

    #[tokio::test]
    async fn always_healthy_check() {
        let check = AlwaysHealthyCheck;
        let ctx = CheckContext {
            component: Component::new("comp-1", "Test", "test"),
            timeout: std::time::Duration::from_secs(5),
            tags: std::collections::HashSet::new(),
        };
        let result = check.run(&ctx).await.unwrap();
        assert_eq!(result.status, HealthStatus::Healthy);
    }

    #[tokio::test]
    async fn always_unhealthy_check() {
        let check = AlwaysUnhealthyCheck;
        let ctx = CheckContext {
            component: Component::new("comp-1", "Test", "test"),
            timeout: std::time::Duration::from_secs(5),
            tags: std::collections::HashSet::new(),
        };
        let result = check.run(&ctx).await.unwrap();
        assert_eq!(result.status, HealthStatus::Unhealthy);
    }

    #[tokio::test]
    async fn composite_runner() {
        let mut runner = CompositeCheckRunner::new();
        runner.add_runner(Box::new(AlwaysHealthyCheck));
        runner.add_runner(Box::new(AlwaysUnhealthyCheck));

        let ctx = CheckContext {
            component: Component::new("comp-1", "Test", "test"),
            timeout: std::time::Duration::from_secs(5),
            tags: std::collections::HashSet::new(),
        };

        let results = runner.run_all(&ctx).await;
        assert_eq!(results.len(), 2);
        assert!(results[0].is_ok());
        assert!(results[1].is_ok());
        let h1 = results[0].as_ref().unwrap();
        let h2 = results[1].as_ref().unwrap();
        assert_eq!(h1.status, HealthStatus::Healthy);
        assert_eq!(h2.status, HealthStatus::Unhealthy);
    }
}

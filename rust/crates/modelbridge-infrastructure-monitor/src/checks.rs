//! Concrete health check implementations.

use super::check::{
    CheckContext, CheckId, Component, HealthCheck, HealthCheckRunner, HealthStatus,
};
use anyhow::{Context, Result};
use std::time::{Duration, Instant};

/// Check that required Oracle environment variables are present.
pub struct OracleEnvCheck;

#[async_trait::async_trait]
impl HealthCheckRunner for OracleEnvCheck {
    fn id(&self) -> CheckId {
        CheckId("oracle.env".to_string())
    }
    fn component(&self) -> Component {
        Component::OracleHost
    }
    async fn run(&self, ctx: &CheckContext) -> Result<HealthCheck> {
        let start = Instant::now();
        let mut missing = Vec::new();
        if ctx.config.oracle.host.is_none() {
            missing.push("ORACLE_HOST");
        }
        if ctx.config.oracle.ssh_user.is_none() {
            missing.push("ORACLE_SSH_USER");
        }
        if ctx.config.oracle.ssh_key_path.is_none() {
            missing.push("ORACLE_SSH_KEY");
        }
        if missing.is_empty() {
            Ok(HealthCheck::healthy(
                self.id(),
                self.component(),
                "All Oracle environment variables present",
            )
            .with_duration(start.elapsed()))
        } else {
            Ok(HealthCheck::blocked(
                self.id(),
                self.component(),
                format!("Missing Oracle environment variables: {}", missing.join(", ")),
                "Required secrets not configured",
                "Add ORACLE_HOST, ORACLE_SSH_USER, ORACLE_SSH_KEY to GitHub secrets or local environment",
            ).with_duration(start.elapsed()))
        }
    }
}

/// Ping Oracle VM via Tailscale.
pub struct TailscalePingCheck;

#[async_trait::async_trait]
impl HealthCheckRunner for TailscalePingCheck {
    fn id(&self) -> CheckId {
        CheckId("oracle.tailscale_ping".to_string())
    }
    fn component(&self) -> Component {
        Component::Tailscale
    }
    async fn run(&self, ctx: &CheckContext) -> Result<HealthCheck> {
        let start = Instant::now();
        let Some(ip) = &ctx.config.oracle.tailscale_ip else {
            return Ok(HealthCheck::not_verified(
                self.id(),
                self.component(),
                "Tailscale IP not configured",
                "ORACLE_TAILSCALE_IP not set",
            )
            .with_duration(start.elapsed()));
        };
        // Use tailscale CLI if available (cross-platform). Fallback to TCP connect.
        let output = std::process::Command::new("tailscale")
            .args(["ping", "-c", "1", ip])
            .output()
            .context("tailscale command not found")?;
        if output.status.success() {
            Ok(HealthCheck::healthy(
                self.id(),
                self.component(),
                format!("Tailscale ping to {} succeeded", ip),
            )
            .with_duration(start.elapsed()))
        } else {
            let stderr = String::from_utf8_lossy(&output.stderr);
            Ok(HealthCheck::unavailable(
                self.id(),
                self.component(),
                format!("Tailscale ping to {} failed", ip),
                stderr.to_string(),
            )
            .with_duration(start.elapsed()))
        }
    }
}

/// SSH authentication check using provided key.
pub struct SshAuthCheck;

#[async_trait::async_trait]
impl HealthCheckRunner for SshAuthCheck {
    fn id(&self) -> CheckId {
        CheckId("oracle.ssh_auth".to_string())
    }
    fn component(&self) -> Component {
        Component::Ssh
    }
    async fn run(&self, ctx: &CheckContext) -> Result<HealthCheck> {
        let start = Instant::now();
        let Some(host) = &ctx.config.oracle.host else {
            return Ok(HealthCheck::blocked(
                self.id(),
                self.component(),
                "Oracle host not configured",
                "ORACLE_HOST missing",
                "Set ORACLE_HOST",
            )
            .with_duration(start.elapsed()));
        };
        let Some(user) = &ctx.config.oracle.ssh_user else {
            return Ok(HealthCheck::blocked(
                self.id(),
                self.component(),
                "SSH user not configured",
                "ORACLE_SSH_USER missing",
                "Set ORACLE_SSH_USER",
            )
            .with_duration(start.elapsed()));
        };
        let Some(key_path) = &ctx.config.oracle.ssh_key_path else {
            return Ok(HealthCheck::blocked(
                self.id(),
                self.component(),
                "SSH key path not configured",
                "ORACLE_SSH_KEY missing",
                "Set ORACLE_SSH_KEY to private key file path",
            )
            .with_duration(start.elapsed()));
        };
        // Use ssh2 for native check (non-blocking in async via spawn_blocking)
        let host_clone = host.clone();
        let user_clone = user.clone();
        let key_path_clone = key_path.clone();
        let res = tokio::task::spawn_blocking(move || -> Result<bool> {
            let tcp = std::net::TcpStream::connect(format!("{}:22", host_clone))
                .context("TCP connect failed")?;
            let mut sess = ssh2::Session::new().unwrap();
            sess.set_tcp_stream(tcp);
            sess.handshake().context("SSH handshake failed")?;
            sess.userauth_pubkey_file(
                &user_clone,
                None,
                std::path::Path::new(&key_path_clone),
                None,
            )
            .context("Public key auth failed")?;
            Ok(sess.authenticated())
        })
        .await??;
        if res {
            Ok(HealthCheck::healthy(
                self.id(),
                self.component(),
                format!("SSH auth to {}@{} succeeded", user, host),
            )
            .with_duration(start.elapsed()))
        } else {
            Ok(HealthCheck::unavailable(
                self.id(),
                self.component(),
                format!("SSH auth to {}@{} failed", user, host),
                "Authentication rejected",
            )
            .with_duration(start.elapsed()))
        }
    }
}

/// Remote system resources (CPU, memory, disk) via SSH.
pub struct SystemResourcesCheck;

#[async_trait::async_trait]
impl HealthCheckRunner for SystemResourcesCheck {
    fn id(&self) -> CheckId {
        CheckId("oracle.resources".to_string())
    }
    fn component(&self) -> Component {
        Component::SystemResources
    }
    async fn run(&self, ctx: &CheckContext) -> Result<HealthCheck> {
        let start = Instant::now();
        // Only run if SSH auth passed (could check cache). For now, return NotVerified if no SSH.
        if ctx.config.oracle.ssh_key_path.is_none() {
            return Ok(HealthCheck::not_verified(
                self.id(),
                self.component(),
                "SSH not configured; cannot fetch remote resources",
                "ORACLE_SSH_KEY missing",
            )
            .with_duration(start.elapsed()));
        }
        // Placeholder: real implementation would run commands over SSH and parse output.
        Ok(HealthCheck::not_verified(
            self.id(),
            self.component(),
            "Remote resource check not yet implemented",
            "Requires SSH command execution over ssh2 channel",
        )
        .with_duration(start.elapsed()))
    }
}

/// Docker Compose services health on Oracle VM.
pub struct DeploymentServicesCheck;

#[async_trait::async_trait]
impl HealthCheckRunner for DeploymentServicesCheck {
    fn id(&self) -> CheckId {
        CheckId("oracle.deployment_services".to_string())
    }
    fn component(&self) -> Component {
        Component::DeploymentServices
    }
    async fn run(&self, ctx: &CheckContext) -> Result<HealthCheck> {
        let start = Instant::now();
        if ctx.config.oracle.ssh_key_path.is_none() {
            return Ok(HealthCheck::not_verified(
                self.id(),
                self.component(),
                "SSH not configured; cannot check deployment services",
                "ORACLE_SSH_KEY missing",
            )
            .with_duration(start.elapsed()));
        }
        Ok(HealthCheck::not_verified(
            self.id(),
            self.component(),
            "Deployment services check not yet implemented",
            "Requires `docker compose ps` over SSH",
        )
        .with_duration(start.elapsed()))
    }
}

/// Cloudflare Tunnel status.
pub struct CloudflareTunnelCheck;

#[async_trait::async_trait]
impl HealthCheckRunner for CloudflareTunnelCheck {
    fn id(&self) -> CheckId {
        CheckId("oracle.cloudflare_tunnel".to_string())
    }
    fn component(&self) -> Component {
        Component::CloudflareTunnel
    }
    async fn run(&self, ctx: &CheckContext) -> Result<HealthCheck> {
        let start = Instant::now();
        if ctx.config.oracle.ssh_key_path.is_none() {
            return Ok(HealthCheck::not_verified(
                self.id(),
                self.component(),
                "SSH not configured; cannot check Cloudflare tunnel",
                "ORACLE_SSH_KEY missing",
            )
            .with_duration(start.elapsed()));
        }
        Ok(HealthCheck::not_verified(
            self.id(),
            self.component(),
            "Cloudflare tunnel check not yet implemented",
            "Requires `cloudflared tunnel list` or container inspect over SSH",
        )
        .with_duration(start.elapsed()))
    }
}

/// ModelBridge API health endpoint.
pub struct ModelBridgeApiCheck;

#[async_trait::async_trait]
impl HealthCheckRunner for ModelBridgeApiCheck {
    fn id(&self) -> CheckId {
        CheckId("oracle.mb_api".to_string())
    }
    fn component(&self) -> Component {
        Component::ModelBridgeApi
    }
    async fn run(&self, ctx: &CheckContext) -> Result<HealthCheck> {
        let start = Instant::now();
        let host = ctx.config.oracle.host.as_deref().unwrap_or("localhost");
        let url = format!("http://{}:8765/api/status", host);
        match ctx
            .http_client
            .get(&url)
            .timeout(Duration::from_secs(5))
            .send()
        {
            Ok(resp) if resp.status().is_success() => Ok(HealthCheck::healthy(
                self.id(),
                self.component(),
                format!("ModelBridge API at {} returned 200", url),
            )
            .with_duration(start.elapsed())),
            Ok(resp) => Ok(HealthCheck::unavailable(
                self.id(),
                self.component(),
                format!("ModelBridge API at {} returned {}", url, resp.status()),
                format!("HTTP {}", resp.status()),
            )
            .with_duration(start.elapsed())),
            Err(e) => Ok(HealthCheck::unavailable(
                self.id(),
                self.component(),
                format!("ModelBridge API at {} unreachable", url),
                e.to_string(),
            )
            .with_duration(start.elapsed())),
        }
    }
}

/// GitHub Actions workflow status.
pub struct GitHubActionsCheck;

#[async_trait::async_trait]
impl HealthCheckRunner for GitHubActionsCheck {
    fn id(&self) -> CheckId {
        CheckId("github.actions".to_string())
    }
    fn component(&self) -> Component {
        Component::GitHubActions
    }
    async fn run(&self, ctx: &CheckContext) -> Result<HealthCheck> {
        let start = Instant::now();
        // Use gh CLI if available (requires auth). For now, not verified.
        let gh_avail = std::process::Command::new("gh")
            .arg("--version")
            .output()
            .map(|o| o.status.success())
            .unwrap_or(false);
        if !gh_avail {
            return Ok(HealthCheck::not_verified(
                self.id(),
                self.component(),
                "gh CLI not available",
                "Install GitHub CLI and authenticate",
            )
            .with_duration(start.elapsed()));
        }
        // Placeholder: run `gh run list --json ...` and parse.
        Ok(HealthCheck::not_verified(
            self.id(),
            self.component(),
            "GitHub Actions check not yet implemented",
            "Requires `gh run list` parsing and status aggregation",
        )
        .with_duration(start.elapsed()))
    }
}

/// Registry of all built-in checks.
pub fn all_checks() -> Vec<Box<dyn HealthCheckRunner>> {
    vec![
        Box::new(OracleEnvCheck),
        Box::new(TailscalePingCheck),
        Box::new(SshAuthCheck),
        Box::new(SystemResourcesCheck),
        Box::new(DeploymentServicesCheck),
        Box::new(CloudflareTunnelCheck),
        Box::new(ModelBridgeApiCheck),
        Box::new(GitHubActionsCheck),
    ]
}

//! ModelBridge Infrastructure Monitor
//!
//! Provides health checks for Oracle deployment, Cloudflare Tunnel,
//! ModelBridge API, and GitHub Actions.

pub mod check;
pub mod checks;

use anyhow::Result;
use clap::{Parser, Subcommand};
use std::time::Instant;
use tokio::time::Duration;

#[derive(Parser)]
#[command(name = "modelbridge-infrastructure-monitor")]
#[command(about = "ModelBridge infrastructure health checks", long_about = None)]
struct Cli {
    #[command(subcommand)]
    command: Commands,
}

#[derive(Subcommand)]
enum Commands {
    /// Run Oracle-specific health checks
    Oracle {
        /// Output as JSON
        #[arg(long)]
        json: bool,
    },
    /// Run infrastructure checks (subset)
    Infrastructure {
        #[arg(long)]
        json: bool,
    },
    /// Run deployment checks
    Deployment {
        #[arg(long)]
        json: bool,
    },
    /// Run all checks
    All {
        #[arg(long)]
        json: bool,
    },
}

#[tokio::main]
async fn main() -> Result<()> {
    let cli = Cli::parse();
    let checks = match cli.command {
        Commands::Oracle { json } => run_checks(filter_oracle, json).await,
        Commands::Infrastructure { json } => run_checks(filter_infra, json).await,
        Commands::Deployment { json } => run_checks(filter_deploy, json).await,
        Commands::All { json } => run_checks(|c| true, json).await,
    };
    std::process::exit(checks);
}

fn filter_oracle(check: &dyn check::HealthCheckRunner) -> bool {
    matches!(
        check.component(),
        check::Component::OracleHost
            | check::Component::Tailscale
            | check::Component::Ssh
            | check::Component::SystemResources
            | check::Component::DeploymentServices
            | check::Component::CloudflareTunnel
            | check::Component::ModelBridgeApi
    )
}

fn filter_infra(check: &dyn check::HealthCheckRunner) -> bool {
    matches!(
        check.component(),
        check::Component::OracleHost
            | check::Component::Tailscale
            | check::Component::Ssh
            | check::Component::SystemResources
    )
}

fn filter_deploy(check: &dyn check::HealthCheckRunner) -> bool {
    matches!(
        check.component(),
        check::Component::DeploymentServices
            | check::Component::CloudflareTunnel
            | check::Component::ModelBridgeApi
            | check::Component::GitHubActions
    )
}

async fn run_checks(filter: fn(&dyn check::HealthCheckRunner) -> bool, json: bool) -> i32 {
    let all = checks::all_checks();
    let filtered: Vec<_> = all.into_iter().filter(|c| filter(c.as_ref())).collect();

    let ctx = check::CheckContext {
        config: check::MonitorConfig::default(),
        http_client: reqwest::blocking::Client::builder()
            .timeout(Duration::from_secs(10))
            .build()
            .unwrap(),
        ssh_session: None,
        cache: std::sync::Arc::new(tokio::sync::RwLock::new(check::CheckCache::default())),
    };

    let mut results = Vec::new();
    let mut overall_exit = 0;

    for checker in filtered {
        let start = Instant::now();
        let result = match checker.run(&ctx).await {
            Ok(mut hc) => {
                hc.duration = start.elapsed();
                hc
            }
            Err(e) => check::HealthCheck::unavailable(
                checker.id(),
                checker.component(),
                format!("Check panicked: {}", e),
                e.to_string(),
            )
            .with_duration(start.elapsed()),
        };
        let code = result.status.exit_code();
        if code > overall_exit {
            overall_exit = code;
        }
        results.push(result);
    }

    if json {
        println!("{}", serde_json::to_string_pretty(&results).unwrap());
    } else {
        for r in &results {
            println!(
                "{} [{}] {} ({}) – {}",
                r.status as u8,
                r.id.0,
                r.component as u8,
                humantime::format_duration(r.duration),
                r.summary
            );
            if let Some(reason) = &r.failure_reason {
                println!("    reason: {}", reason);
            }
            if let Some(rem) = &r.remediation {
                println!("    fix: {}", rem);
            }
        }
    }

    overall_exit
}

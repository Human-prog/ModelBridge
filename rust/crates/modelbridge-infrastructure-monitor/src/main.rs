//! Infrastructure monitor CLI entry point.

use chrono::Utc;
use clap::{Parser, Subcommand};
use modelbridge_infrastructure_monitor::{
    Component,
    check::CheckContext,
    checks::{AlwaysHealthyCheck, AlwaysUnhealthyCheck, CompositeCheckRunner},
};
use std::collections::HashSet;
use std::time::Duration;

#[derive(Parser)]
#[command(name = "modelbridge-infrastructure-monitor")]
#[command(about = "ModelBridge infrastructure health monitor")]
struct Cli {
    #[command(subcommand)]
    command: Commands,
}

#[derive(Subcommand)]
enum Commands {
    /// Run all health checks
    Check {
        #[arg(long)]
        json: bool,
    },
    /// Run all checks and output as JSON
    All {
        #[arg(long)]
        json: bool,
    },
}

#[tokio::main]
async fn main() {
    let cli = Cli::parse();

    match cli.command {
        Commands::Check { json } => {
            let ctx = CheckContext {
                component: Component::new("system", "ModelBridge System", "system"),
                timeout: Duration::from_secs(5),
                tags: HashSet::new(),
            };
            let mut runner = CompositeCheckRunner::new();
            runner.add_runner(Box::new(AlwaysHealthyCheck));
            runner.add_runner(Box::new(AlwaysUnhealthyCheck));
            let results = runner.run_all(&ctx).await;

            if json {
                let output: Vec<_> = results
                    .iter()
                    .filter_map(|r| r.as_ref().ok().cloned())
                    .collect();
                println!("{}", serde_json::to_string(&output).unwrap());
            } else {
                for result in &results {
                    match result {
                        Ok(check) => {
                            println!(
                                "Check {}: {} - {}",
                                check.check_id.0, check.status, check.message
                            );
                        }
                        Err(e) => {
                            println!("Check failed: {e}");
                        }
                    }
                }
            }
        }
        Commands::All { json } => {
            let ctx = CheckContext {
                component: Component::new("system", "ModelBridge System", "system"),
                timeout: Duration::from_secs(5),
                tags: HashSet::new(),
            };
            let mut runner = CompositeCheckRunner::new();
            runner.add_runner(Box::new(AlwaysHealthyCheck));
            runner.add_runner(Box::new(AlwaysUnhealthyCheck));
            let results = runner.run_all(&ctx).await;

            if json {
                let output: Vec<_> = results
                    .iter()
                    .filter_map(|r| r.as_ref().ok().cloned())
                    .collect();
                println!("{}", serde_json::to_string(&output).unwrap());
            } else {
                for result in &results {
                    match result {
                        Ok(check) => {
                            println!(
                                "Check {}: {} - {}",
                                check.check_id.0, check.status, check.message
                            );
                        }
                        Err(e) => {
                            println!("Check failed: {e}");
                        }
                    }
                }
            }
        }
    }
}

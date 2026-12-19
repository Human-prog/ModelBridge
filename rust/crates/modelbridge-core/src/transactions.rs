//! Transaction management for the core domain.
//!
//! Ported from Python `modelbridge.core.transactions.ConfigurationTransactionEngine`.
//!
//! # Design
//!
//! - **Transaction boundaries**: commit and rollback behavior for configuration
//!   operations.
//! - **Atomic operations**: either all changes are applied or none are.
//! - **Consistent error propagation**: errors carry context and are redacted.
//! - **Async compatibility**: works with the existing database crate (SQLx).
//!
//! This module defines the transaction types and trait. A concrete
//! implementation that works with platform adapters will be added by the
//! API/server crate when those adapters are ported to Rust.

use chrono::Utc;
use serde::{Deserialize, Serialize};

use crate::{ModelBridgeError, Result};

/// Kinds of recorded operations.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum OperationType {
    ProviderDiscovery,
    ModelDiscovery,
    HealthCheck,
    PlatformDetection,
    ConfigurationPreview,
    ConfigurationApply,
    ConfigurationValidate,
    ConnectionVerify,
    ConfigurationRollback,
    CapabilityExecute,
}

/// Ordered phases of a configuration transaction.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum OperationPhase {
    Inspect,
    Plan,
    Preview,
    Approval,
    Backup,
    Apply,
    Validate,
    Verify,
    Audit,
    Rollback,
    Complete,
}

/// Terminal state of an operation.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum OperationOutcome {
    Success,
    Failure,
    Cancelled,
    Refused,
    DryRun,
}

/// How deeply a result was verified.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum VerificationDepth {
    Static,
    LiveConnection,
    EndToEnd,
}

/// One named check performed during verification.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct VerificationCheck {
    pub name: String,
    pub passed: bool,
    pub detail: String,
}

impl VerificationCheck {
    pub fn passed(name: &str, detail: &str) -> Self {
        Self {
            name: name.to_string(),
            passed: true,
            detail: detail.to_string(),
        }
    }

    pub fn failed(name: &str, detail: &str) -> Self {
        Self {
            name: name.to_string(),
            passed: false,
            detail: detail.to_string(),
        }
    }
}

/// Outcome of verifying a connection at an explicit depth.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct VerificationResult {
    pub verified: bool,
    pub depth: VerificationDepth,
    pub checks: Vec<VerificationCheck>,
}

impl VerificationResult {
    pub fn success(depth: VerificationDepth) -> Self {
        Self {
            verified: true,
            depth,
            checks: Vec::new(),
        }
    }

    pub fn failure(depth: VerificationDepth, checks: Vec<VerificationCheck>) -> Self {
        Self {
            verified: false,
            depth,
            checks,
        }
    }
}

/// Outcome of validating a proposed or applied configuration.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct ValidationResult {
    pub ok: bool,
    pub errors: Vec<String>,
    pub warnings: Vec<String>,
}

impl ValidationResult {
    pub fn ok() -> Self {
        Self {
            ok: true,
            errors: Vec::new(),
            warnings: Vec::new(),
        }
    }

    pub fn fail(errors: Vec<String>) -> Self {
        Self {
            ok: false,
            errors,
            warnings: Vec::new(),
        }
    }
}

/// Pointer to an immutable backup of a configuration file.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct BackupReference {
    pub backup_id: String,
    pub source_path: String,
    pub backup_path: String,
    pub sha256: String,
    pub size_bytes: u64,
    pub created_at: String,
}

/// A proposed configuration change, built in memory and never applied yet.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct ConfigurationPlan {
    pub plan_id: String,
    pub platform_id: String,
    pub profile_id: String,
    pub provider_id: String,
    pub model_id: String,
    pub modifies_files: bool,
    pub is_destructive: bool,
    pub affected_paths: Vec<String>,
    pub preview_lines: Vec<String>,
    pub notes: Vec<String>,
    pub created_at: String,
}

/// Standardised, redacted record of an operation.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct OperationResult {
    pub operation_id: String,
    pub operation_type: OperationType,
    pub outcome: OperationOutcome,
    pub phase_reached: OperationPhase,
    pub message: String,
    pub provider_id: Option<String>,
    pub platform_id: Option<String>,
    pub model_id: Option<String>,
    pub diagnostics: Vec<String>,
    pub backup: Option<BackupReference>,
    pub rollback_attempted: bool,
    pub rollback_succeeded: Option<bool>,
    pub user_action_required: bool,
    pub started_at: String,
    pub finished_at: Option<String>,
}

/// Everything a caller needs to display a finished switch.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct SwitchOutcome {
    pub result: OperationResult,
    pub assessment: Option<serde_json::Value>,
    pub plan: Option<ConfigurationPlan>,
    pub pre_validation: Option<ValidationResult>,
    pub post_validation: Option<ValidationResult>,
    pub verification: Option<VerificationResult>,
    pub backups: Vec<BackupReference>,
}

/// Error type for transaction operations.
#[derive(Debug, thiserror::Error)]
pub enum TransactionError {
    #[error("transaction not yet implemented: {0}")]
    NotImplemented(String),
    #[error("platform detection failed: {0}")]
    DetectionFailed(String),
    #[error("compatibility assessment failed: {0}")]
    CompatibilityFailed(String),
    #[error("planning failed: {0}")]
    PlanningFailed(String),
    #[error("backup failed: {0}")]
    BackupFailed(String),
    #[error("apply failed: {0}")]
    ApplyFailed(String),
    #[error("validation failed: {0}")]
    ValidationFailed(String),
    #[error("verification failed: {0}")]
    VerificationFailed(String),
    #[error("rollback failed: {0}")]
    RollbackFailed(String),
}

impl From<TransactionError> for ModelBridgeError {
    fn from(err: TransactionError) -> Self {
        ModelBridgeError::new(crate::ErrorKind::Internal, err.to_string())
    }
}

/// Trait for managing configuration transactions.
///
/// Implementations coordinate detection, planning, backup, apply, validation,
/// verification, and rollback around a platform adapter.
pub trait TransactionManager: Send + Sync {
    /// Execute a configuration switch transaction.
    fn switch(
        &self,
        profile_id: &str,
        dry_run: bool,
    ) -> std::pin::Pin<Box<dyn std::future::Future<Output = Result<SwitchOutcome>> + Send + '_>>;

    /// Execute a configuration restore transaction.
    fn restore(
        &self,
        backup_id: &str,
        dry_run: bool,
    ) -> std::pin::Pin<Box<dyn std::future::Future<Output = Result<SwitchOutcome>> + Send + '_>>;
}

/// Default (unimplemented) transaction manager.
///
/// Returns `NotImplemented` errors until platform adapters are ported to Rust.
pub struct DefaultTransactionManager;

impl DefaultTransactionManager {
    pub fn new() -> Self {
        Self
    }
}

impl Default for DefaultTransactionManager {
    fn default() -> Self {
        Self::new()
    }
}

impl TransactionManager for DefaultTransactionManager {
    fn switch(
        &self,
        _profile_id: &str,
        _dry_run: bool,
    ) -> std::pin::Pin<Box<dyn std::future::Future<Output = Result<SwitchOutcome>> + Send + '_>>
    {
        Box::pin(async move {
            Err(ModelBridgeError::new(
                crate::ErrorKind::Internal,
                "transaction manager not yet implemented; platform adapters are pending",
            )
            .into())
        })
    }

    fn restore(
        &self,
        _backup_id: &str,
        _dry_run: bool,
    ) -> std::pin::Pin<Box<dyn std::future::Future<Output = Result<SwitchOutcome>> + Send + '_>>
    {
        Box::pin(async move {
            Err(ModelBridgeError::new(
                crate::ErrorKind::Internal,
                "transaction manager not yet implemented; platform adapters are pending",
            )
            .into())
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn verification_result_success() {
        let result = VerificationResult::success(VerificationDepth::Static);
        assert!(result.verified);
        assert_eq!(result.depth, VerificationDepth::Static);
    }

    #[test]
    fn verification_result_failure() {
        let checks = vec![VerificationCheck::failed("check-1", "failed")];
        let result = VerificationResult::failure(VerificationDepth::LiveConnection, checks);
        assert!(!result.verified);
        assert_eq!(result.checks.len(), 1);
    }

    #[test]
    fn validation_result_ok() {
        let result = ValidationResult::ok();
        assert!(result.ok);
        assert!(result.errors.is_empty());
    }

    #[test]
    fn validation_result_fail() {
        let result = ValidationResult::fail(vec!["error-1".to_string()]);
        assert!(!result.ok);
        assert_eq!(result.errors.len(), 1);
    }

    #[test]
    fn operation_outcome_display() {
        assert_eq!(format!("{:?}", OperationOutcome::Success), "Success");
    }
}

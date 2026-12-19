//! Core domain module for ModelBridge.
//!
//! Provides the platform-agnostic core: connection profiles, compatibility
//! evaluation, transaction management, and adapter registries. All modules
//! are ported from the Python `modelbridge.core` package with equivalent
//! behavior.
//!
//! # Design
//!
//! - **Platform-agnostic**: no HTTP, CLI, or dashboard concerns here.
//! - **Typed interfaces**: structured types rather than loosely structured data.
//! - **Tenant isolation**: all operations respect the active `TenantContext`.
//! - **Authorization**: sensitive operations require appropriate `Scope`s.
//! - **Credential safety**: profiles carry `CredentialRef`s only, never raw
//!   secrets. Credential storage is fail-closed in `modelbridge-credentials`.
//! - **Fail-closed**: database errors propagate; silent fallbacks are not used.

pub use modelbridge_common::errors::ErrorKind;
pub use modelbridge_common::{AppResult, ModelBridgeError, Result};

pub mod compatibility;
pub mod profiles;
pub mod registries;
pub mod transactions;

pub use compatibility::{
    CompatibilityAssessment, CompatibilityFinding, CompatibilityStatus, evaluate_compatibility,
};
pub use profiles::{
    ConnectionProfile, EndpointConfig, ModelCapability, ProfileStore, ProfileStoreError,
};
pub use registries::{PlatformRegistry, ProviderRegistry};
pub use transactions::{
    ConfigurationPlan, OperationOutcome, OperationPhase, OperationResult, OperationType,
    SwitchOutcome, TransactionManager, VerificationDepth, VerificationResult,
};

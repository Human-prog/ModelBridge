//! Shared common types for ModelBridge.
//!
//! Provides error types, logging utilities, and configuration helpers used
//! across all ModelBridge crates.

pub mod errors;
pub mod logging;
pub mod models;

pub use errors::{ModelBridgeError, Result};
pub use models::{ProjectStage, redact_text};

/// Convenience type alias for fallible operations returning `T`.
pub type AppResult<T> = Result<T>;

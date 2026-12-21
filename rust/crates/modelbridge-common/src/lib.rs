//! Shared common types for ModelBridge.
//!
//! Provides error types, logging utilities, and configuration helpers used
//! across all ModelBridge crates.

pub mod errors;
pub mod logging;

pub use errors::{ModelBridgeError, Result};

/// Convenience type alias for fallible operations returning `T`.
pub type AppResult<T> = Result<T>;

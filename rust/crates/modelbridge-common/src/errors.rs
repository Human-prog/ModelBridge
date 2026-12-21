//! Error types for ModelBridge.
//!
//! All platform errors are represented by [`ModelBridgeError`], which carries
//! a kind, an optional source, and optional context. Use [`Result`] for
//! fallible operations.

use std::fmt;

use thiserror::Error;

/// The category of a ModelBridge error.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub enum ErrorKind {
    /// Configuration or setup error.
    Config,
    /// Authentication failure (invalid credentials, missing token, etc.).
    Authentication,
    /// Authorization failure (insufficient permissions, denied scope, etc.).
    Authorization,
    /// Tenant isolation violation or missing tenant context.
    Tenant,
    /// Resource not found.
    NotFound,
    /// Invalid input or request.
    InvalidInput,
    /// Conflict with current state (e.g., duplicate resource).
    Conflict,
    /// Rate limit exceeded.
    RateLimit,
    /// Internal platform error.
    Internal,
    /// External service unavailable.
    Unavailable,
    /// Cryptographic operation failed.
    Crypto,
    /// Database or persistence error.
    Database,
    /// Connector or integration error.
    Connector,
}

impl fmt::Display for ErrorKind {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            ErrorKind::Config => write!(f, "config"),
            ErrorKind::Authentication => write!(f, "authentication"),
            ErrorKind::Authorization => write!(f, "authorization"),
            ErrorKind::Tenant => write!(f, "tenant"),
            ErrorKind::NotFound => write!(f, "not_found"),
            ErrorKind::InvalidInput => write!(f, "invalid_input"),
            ErrorKind::Conflict => write!(f, "conflict"),
            ErrorKind::RateLimit => write!(f, "rate_limit"),
            ErrorKind::Internal => write!(f, "internal"),
            ErrorKind::Unavailable => write!(f, "unavailable"),
            ErrorKind::Crypto => write!(f, "crypto"),
            ErrorKind::Database => write!(f, "database"),
            ErrorKind::Connector => write!(f, "connector"),
        }
    }
}

/// A ModelBridge error.
#[derive(Debug, Error)]
pub struct ModelBridgeError {
    pub kind: ErrorKind,
    pub message: String,
    #[source]
    pub source: Option<anyhow::Error>,
    pub context: Option<String>,
}

impl ModelBridgeError {
    /// Create a new error with the given kind and message.
    pub fn new(kind: ErrorKind, message: impl Into<String>) -> Self {
        Self {
            kind,
            message: message.into(),
            source: None,
            context: None,
        }
    }

    /// Create an error with a source cause.
    pub fn with_source(
        kind: ErrorKind,
        message: impl Into<String>,
        source: impl Into<anyhow::Error>,
    ) -> Self {
        Self {
            kind,
            message: message.into(),
            source: Some(source.into()),
            context: None,
        }
    }

    /// Add context to the error.
    pub fn with_context(mut self, context: impl Into<String>) -> Self {
        self.context = Some(context.into());
        self
    }
}

impl fmt::Display for ModelBridgeError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "({}) {}", self.kind, self.message)?;
        if let Some(context) = &self.context {
            write!(f, " [context: {context}]")?;
        }
        if let Some(source) = &self.source {
            write!(f, " caused by: {source}")?;
        }
        Ok(())
    }
}

/// A fallible ModelBridge operation returning `T`.
pub type Result<T> = std::result::Result<T, ModelBridgeError>;

impl From<anyhow::Error> for ModelBridgeError {
    fn from(err: anyhow::Error) -> Self {
        Self::with_source(ErrorKind::Internal, "unexpected error", err)
    }
}

impl From<std::io::Error> for ModelBridgeError {
    fn from(err: std::io::Error) -> Self {
        Self::with_source(ErrorKind::Internal, "io error", err)
    }
}

impl From<serde_json::Error> for ModelBridgeError {
    fn from(err: serde_json::Error) -> Self {
        Self::with_source(ErrorKind::InvalidInput, "serialization error", err)
    }
}

impl From<uuid::Error> for ModelBridgeError {
    fn from(err: uuid::Error) -> Self {
        Self::with_source(ErrorKind::InvalidInput, "invalid UUID", err)
    }
}

impl From<chrono::ParseError> for ModelBridgeError {
    fn from(err: chrono::ParseError) -> Self {
        Self::with_source(ErrorKind::InvalidInput, "invalid timestamp", err)
    }
}

impl From<sqlx::Error> for ModelBridgeError {
    fn from(err: sqlx::Error) -> Self {
        Self::with_source(ErrorKind::Database, "database error", err)
    }
}

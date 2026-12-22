//! Connector error types.
//!
//! Ported from Python `modelbridge.integration.connectors`.
//!
//! Expected, well-defined outcomes are returned as contract data: an unreachable
//! endpoint yields ``ConnectorHealth(reachable=False)`` rather than an exception.
//! Genuinely unexpected internal failures raise :class:`ModelBridgeError`
//! subclasses.

use modelbridge_common::{ModelBridgeError, errors::ErrorKind};
use std::fmt;

/// Base class for connector failures.
#[derive(Debug, thiserror::Error)]
pub enum ConnectorError {
    /// The connector endpoint could not be reached.
    #[error("connector unreachable: {0}")]
    Unreachable(String),
    /// No connector is registered under the requested identifier.
    #[error("connector not found: {0}")]
    NotFound(String),
    /// A connector with the same identifier is already registered.
    #[error("duplicate connector: {0}")]
    Duplicate(String),
    /// Generic connector error.
    #[error("connector error: {0}")]
    Generic(String),
}

impl From<ConnectorError> for ModelBridgeError {
    fn from(err: ConnectorError) -> Self {
        match err {
            ConnectorError::Unreachable(_) => {
                ModelBridgeError::new(ErrorKind::Unavailable, err.to_string())
            }
            ConnectorError::NotFound(_) => {
                ModelBridgeError::new(ErrorKind::NotFound, err.to_string())
            }
            ConnectorError::Duplicate(_) => {
                ModelBridgeError::new(ErrorKind::Conflict, err.to_string())
            }
            ConnectorError::Generic(_) => {
                ModelBridgeError::new(ErrorKind::Connector, err.to_string())
            }
        }
    }
}

/// No connector is registered under the requested identifier.
pub type ConnectorNotFoundError = ConnectorError;

/// A connector with the same identifier is already registered.
pub type DuplicateConnectorError = ConnectorError;

/// The connector endpoint could not be reached.
pub type ConnectorUnreachableError = ConnectorError;

/// Trait for connector-specific error types.
pub trait ConnectorErrorTrait: fmt::Display + Send + Sync + 'static {
    fn as_connector_error(&self) -> ConnectorError;
}

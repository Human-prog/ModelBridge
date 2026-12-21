//! Connector adapter trait.
//!
//! Ported from Python `modelbridge.integration.connectors`.
//!
//! Structural interface every connector adapter implements.
//! Implementations declare their identifying fields as associated constants
//! or fields and implement the protocol methods.

use crate::models::{
    ConnectorCallResult, ConnectorCapability, ConnectorDescriptor, ConnectorHealth,
};

/// Structural interface every connector adapter implements.
///
/// The three identifying fields are declared here so adapters can be checked
/// structurally; implementations define them as associated constants or fields.
pub trait ConnectorAdapter: Send + Sync {
    /// Stable identifier, for example ``"github-rest"``.
    fn connector_id(&self) -> &str;

    /// Human-readable name for CLI/SDK display.
    fn display_name(&self) -> &str;

    /// Coarse classification used by the capability gateway.
    fn connector_type(&self) -> crate::models::ConnectorType;

    /// Return the connector's identity card under its current configuration.
    ///
    /// Discovery is read-only and must not require credentials beyond what
    /// the caller explicitly provided.
    fn descriptor(&self) -> ConnectorDescriptor;

    /// Probe endpoint reachability and report the outcome as data.
    ///
    /// This method must not raise for ordinary failures (unreachable server,
    /// timeout); those are health statuses, not exceptions.
    fn health_check(&self) -> ConnectorHealth;

    /// Return the capabilities this connector advertises.
    ///
    /// The returned list may be empty. Capabilities not positively known
    /// must be reported as ``CapabilityState::Unknown``.
    fn list_capabilities(&self) -> Vec<ConnectorCapability>;

    /// Invoke a connector capability with the given parameters.
    ///
    /// # Errors
    /// Returns `ConnectorError::NotFound` if the capability is not known.
    /// Returns `ConnectorError::Unreachable` if the endpoint cannot be reached.
    fn invoke(
        &self,
        capability_id: &str,
        params: serde_json::Value,
    ) -> Result<ConnectorCallResult, crate::error::ConnectorError>;

    /// Release any resources held by the connector (sessions, clients).
    fn shutdown(&self) {
        // Default no-op implementation
    }
}

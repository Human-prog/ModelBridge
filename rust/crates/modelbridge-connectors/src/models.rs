//! Connector contract types.
//!
//! Ported from Python `modelbridge.contracts.connector_v1`.
//!
//! These are the canonical, serialized contract types for connectors:
//! provider type, capability state, auth scheme, capability descriptor,
//! connector descriptor, manifest, health check, and call result.

use serde::{Deserialize, Serialize};
use std::collections::HashSet;

/// Coarse classification of how a connector reaches an external service.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum ConnectorType {
    /// REST/JSON API connector
    REST,
    /// GraphQL connector
    GraphQL,
    /// OpenAPI-spec-driven connector
    OpenAPI,
    /// Model Context Protocol client connector
    MCP,
    /// Native implementation (built into ModelBridge)
    Native,
    /// Dynamically loaded plugin connector
    Plugin,
}

impl std::fmt::Display for ConnectorType {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            ConnectorType::REST => write!(f, "rest"),
            ConnectorType::GraphQL => write!(f, "graphql"),
            ConnectorType::OpenAPI => write!(f, "openapi"),
            ConnectorType::MCP => write!(f, "mcp"),
            ConnectorType::Native => write!(f, "native"),
            ConnectorType::Plugin => write!(f, "plugin"),
        }
    }
}

/// Verification state of a claimed capability.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum CapabilityState {
    /// Verified end-to-end
    Supported,
    /// Supports a subset of the declared interface
    Partial,
    /// Not verified / not yet tested
    Unknown,
    /// Explicitly not supported
    Unsupported,
}

impl std::fmt::Display for CapabilityState {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            CapabilityState::Supported => write!(f, "supported"),
            CapabilityState::Partial => write!(f, "partial"),
            CapabilityState::Unknown => write!(f, "unknown"),
            CapabilityState::Unsupported => write!(f, "unsupported"),
        }
    }
}

/// Authentication schemes supported by connectors.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum AuthScheme {
    /// No authentication required (loopback only)
    None,
    /// Static API key / bearer token
    ApiKey,
    /// OAuth2 client credentials / authorization code
    OAuth2,
    /// OS keyring-stored secret
    Keyring,
    /// Reference to ModelBridge credential vault
    CredentialRef,
}

impl std::fmt::Display for AuthScheme {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            AuthScheme::None => write!(f, "none"),
            AuthScheme::ApiKey => write!(f, "api_key"),
            AuthScheme::OAuth2 => write!(f, "oauth2"),
            AuthScheme::Keyring => write!(f, "keyring"),
            AuthScheme::CredentialRef => write!(f, "credential_ref"),
        }
    }
}

/// A single capability offered by a connector.
///
/// Capabilities are the atom of the internal capability interface: every
/// connector advertises what it can do, and the capability gateway resolves
/// requests to concrete capability implementations.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct ConnectorCapability {
    /// Stable capability identifier within the connector.
    pub id: String,
    /// Human-readable capability name.
    pub name: String,
    /// Capability description.
    pub description: String,
    /// Common internal interface name, e.g. ``chat.completion``,
    /// ``model.list``.
    pub interface: String,
    /// JSON Schema describing the capability's input parameters.
    pub input_schema: serde_json::Value,
    /// JSON Schema describing the capability's output.
    pub output_schema: serde_json::Value,
    /// Verification state of this capability.
    pub state: CapabilityState,
    /// Credential reference required to invoke this capability.
    pub credential_ref: Option<String>,
    /// Authorization scopes required to invoke this capability.
    pub scopes: HashSet<String>,
    /// Task IDs that this capability applies to. Empty set means all tasks.
    pub task_scope: HashSet<String>,
    /// Connector-specific metadata (endpoint, version, limits).
    pub metadata: serde_json::Value,
}

impl ConnectorCapability {
    /// Create a new connector capability.
    pub fn new(name: &str, interface: &str, state: CapabilityState) -> Self {
        Self {
            id: uuid::Uuid::new_v4().to_string(),
            name: name.to_string(),
            description: String::new(),
            interface: interface.to_string(),
            input_schema: serde_json::Value::Object(serde_json::Map::new()),
            output_schema: serde_json::Value::Object(serde_json::Map::new()),
            state,
            credential_ref: None,
            scopes: HashSet::new(),
            task_scope: HashSet::new(),
            metadata: serde_json::Value::Object(serde_json::Map::new()),
        }
    }
}

/// Identity card of a connector.
///
/// Analogous to ``ProviderDescriptor`` and ``PlatformDescriptor``:
/// the connector's stable identifier, type, capabilities, and current
/// connectivity state.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct ConnectorDescriptor {
    /// Stable connector identifier, e.g. ``github-rest``.
    pub id: String,
    /// Human-readable connector name.
    pub name: String,
    /// Connector type classification.
    pub r#type: ConnectorType,
    /// Connector implementation version.
    pub version: String,
    /// Overall connector verification state.
    pub state: CapabilityState,
    /// Capabilities this connector advertises.
    pub capabilities: Vec<ConnectorCapability>,
    /// Authentication scheme required.
    pub auth_scheme: AuthScheme,
    /// Endpoint base URL for network connectors.
    pub base_url: Option<String>,
    /// Credential reference for connector-level auth.
    pub credential_ref: Option<String>,
    /// Connector-specific metadata.
    pub metadata: serde_json::Value,
    /// Timestamp of last successful end-to-end verification.
    pub verified_at: Option<String>,
}

/// A connector manifest: declarative registration of an external service.
///
/// Manifests are the SDK-facing registration format: a user or system
/// describes what service to connect to, and ModelBridge resolves it to a
/// concrete connector adapter.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct ConnectorManifest {
    /// Stable manifest identifier.
    pub id: String,
    /// Human-readable service name.
    pub name: String,
    /// Connector type to instantiate.
    pub r#type: ConnectorType,
    /// Endpoint base URL (REST/GraphQL/OpenAPI/MCP).
    pub base_url: Option<String>,
    /// Authentication scheme.
    pub auth_scheme: AuthScheme,
    /// Credential reference for authentication.
    pub credential_ref: Option<String>,
    /// Capabilities this connector should advertise.
    pub capabilities: Vec<ConnectorCapability>,
    /// Whether the connector is enabled.
    pub enabled: bool,
    /// Projects that can access this connector. Empty set means all projects.
    pub project_access: HashSet<String>,
    /// Manifest-specific metadata.
    pub metadata: serde_json::Value,
    /// Manifest creation timestamp.
    pub created_at: String,
}

/// Connector health probe result (data, never an exception for expected failures).
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct ConnectorHealth {
    /// Connector being probed.
    pub connector_id: String,
    /// Whether the endpoint is reachable.
    pub reachable: bool,
    /// Probe latency in milliseconds.
    pub latency_ms: Option<f64>,
    /// Human-readable health detail (redacted).
    pub message: String,
    /// Timestamp of the health check.
    pub checked_at: String,
}

/// Result of invoking a connector capability.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Default)]
pub struct ConnectorCallResult {
    /// Invoked capability identifier.
    pub capability_id: String,
    /// Whether the call succeeded.
    pub ok: bool,
    /// Capability result data (if ok).
    pub result: Option<serde_json::Value>,
    /// Error message (if not ok).
    pub error: Option<String>,
    /// Whether the result was redacted by policy.
    pub redacted: bool,
    /// Call latency in milliseconds.
    pub latency_ms: Option<f64>,
}

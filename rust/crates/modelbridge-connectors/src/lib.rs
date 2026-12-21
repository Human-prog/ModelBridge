//! Connector framework for ModelBridge.
//!
//! Ported from Python `modelbridge.integration` package.
//!
//! Connectors invert the integration direction: instead of clients consuming
//! ModelBridge, ModelBridge connects *to* external services. Connectors are
//! registered like provider/platform adapters and advertise capabilities
//! through the common internal capability interface.
//!
//! # Design
//!
//! - **Connector adapters**: Implement the `ConnectorAdapter` trait to connect
//!   to external services (REST, GraphQL, OpenAPI, MCP, Native, Plugin).
//! - **Connector registry**: `ConnectorRegistry` manages registration,
//!   discovery, health checks, and capability resolution.
//! - **Fail-closed**: Invalid configuration or unreachable endpoints are
//!   reported as errors, not silently ignored.
//! - **Credential safety**: Connectors carry `credential_ref` references only;
//!   raw secrets are never stored.
//! - **Expected outcomes**: Health checks and capability calls return
//!   structured results; genuinely unexpected failures raise errors.

pub mod connectors;
pub mod error;
pub mod models;
pub mod registry;
pub mod rest;

pub use connectors::ConnectorAdapter;
pub use error::{
    ConnectorError, ConnectorNotFoundError, ConnectorUnreachableError, DuplicateConnectorError,
};
pub use models::{
    AuthScheme, CapabilityState, ConnectorCapability, ConnectorDescriptor, ConnectorHealth,
    ConnectorManifest, ConnectorType,
};
pub use registry::ConnectorRegistry;
pub use rest::RESTConnector;

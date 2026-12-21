//! Context domain module for ModelBridge.
//!
//! Ported from Python `modelbridge.context` package.
//!
//! Provides context package management: immutable context packages with
//! integrity checksums, SQLite-backed storage, ingestion, normalization,
//! transformation, delivery, access control, and audit logging.
//!
//! # Design
//!
//! - **Immutable packages**: ContextPackage is immutable once created;
//!   transformations produce new packages linked via parent_id
//! - **Fail-closed**: database errors propagate; silent fallbacks are not used
//! - **Credential safety**: content is validated for raw secrets; only opaque
//!   credential_ref references are allowed
//! - **Integrity**: SHA-256 checksums verified on read and after transformation
//! - **Tenant isolation**: all operations respect the active TenantContext

pub mod access;
pub mod audit;
pub mod delivery;
pub mod ingestion;
pub mod models;
pub mod normalization;
pub mod otel;
pub mod store;
pub mod transform;

pub use access::{AccessPolicy, ContextAccessController};
pub use audit::ContextAuditLog;
pub use delivery::{ContextDeliveryService, DeliveryResult};
pub use ingestion::{ContextIngester, ContextIngestionError};
pub use models::{
    ContextPackage, ContextPreservationStatus, ContextSource, ContextTransferStatus,
    TransformationType,
};
pub use normalization::ContextNormalizer;
pub use otel::{init_otel, trace_context_operation, tracer};
pub use store::SQLiteContextStore;
pub use transform::{LossAwareTransformer, TransformationError};

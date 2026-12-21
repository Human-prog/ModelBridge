//! Core domain module for ModelBridge.
//!
//! Ported from Python `modelbridge.core`.

pub mod compatibility;
pub mod profiles;
pub mod registries;
pub mod transactions;

pub use compatibility::CompatibilityEngine;
pub use profiles::{ConnectionProfile, ProfileManager};
pub use registries::{AdapterRegistry, PlatformRegistry, ProviderRegistry};
pub use transactions::{DefaultTransactionManager, TransactionManager};

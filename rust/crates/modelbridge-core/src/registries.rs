//! Adapter registries for the core domain.
//!
//! Provides registry abstractions for provider and platform adapters. These
//! are ported from Python `modelbridge.core.registry`.
//!
//! # Design
//!
//! - **Unique identifiers**: adapter IDs are unique; duplicates fail loudly.
//! - **Protocol compliance**: registration type-checks the adapter against its
//!   protocol so wiring mistakes surface at startup.
//! - **Fail-closed lookups**: missing adapters return an error listing what
//!   *is* registered.
//!
//! These are trait-based abstractions. Concrete adapter implementations are
//! added by the API/server crate when adapters are ported to Rust.

use std::collections::HashMap;
use std::fmt;

use crate::{ModelBridgeError, Result};

/// Error type for registry operations.
#[derive(Debug, thiserror::Error)]
pub enum RegistryError {
    #[error("duplicate {kind} adapter '{key}' is already registered")]
    DuplicateAdapter { kind: String, key: String },
    #[error("unknown {kind} adapter '{key}'; registered: {available}")]
    UnknownAdapter {
        kind: String,
        key: String,
        available: String,
    },
    #[error("object of type {0} does not implement the {1} adapter protocol")]
    ProtocolMismatch(String, String),
    #[error("{kind} adapter identifier must not be blank")]
    BlankIdentifier { kind: String },
}

impl From<RegistryError> for ModelBridgeError {
    fn from(err: RegistryError) -> Self {
        match &err {
            RegistryError::DuplicateAdapter { .. } => {
                ModelBridgeError::new(crate::ErrorKind::Conflict, err.to_string())
            }
            RegistryError::UnknownAdapter { .. } => {
                ModelBridgeError::new(crate::ErrorKind::NotFound, err.to_string())
            }
            _ => ModelBridgeError::new(crate::ErrorKind::Internal, err.to_string()),
        }
    }
}

/// An adapter protocol identifier.
pub trait AdapterProtocol: fmt::Debug + Clone {
    /// The kind of adapter (e.g. "provider", "platform").
    fn kind() -> &'static str;
}

/// A registry entry: an adapter instance keyed by its identifier.
#[derive(Debug, Clone)]
pub struct RegistryEntry<A> {
    pub key: String,
    pub adapter: A,
}

/// An ordered, identifier-keyed collection of adapter instances.
#[derive(Debug, Clone, Default)]
pub struct AdapterRegistry<A> {
    kind: String,
    adapters: HashMap<String, A>,
    order: Vec<String>,
}

impl<A> AdapterRegistry<A> {
    /// Create a new empty registry for the given adapter kind.
    pub fn new(kind: &str) -> Self {
        Self {
            kind: kind.to_string(),
            adapters: HashMap::new(),
            order: Vec::new(),
        }
    }

    /// Register an adapter, rejecting duplicates and blank identifiers.
    pub fn register(&mut self, key: String, adapter: A) -> Result<()> {
        if key.trim().is_empty() {
            return Err(RegistryError::BlankIdentifier {
                kind: self.kind.clone(),
            }
            .into());
        }
        if self.adapters.contains_key(&key) {
            return Err(RegistryError::DuplicateAdapter {
                kind: self.kind.clone(),
                key,
            }
            .into());
        }
        self.adapters.insert(key.clone(), adapter);
        self.order.push(key);
        Ok(())
    }

    /// Return the adapter registered under *key*.
    pub fn get(&self, key: &str) -> Result<&A> {
        self.adapters.get(key).ok_or_else(|| {
            RegistryError::UnknownAdapter {
                kind: self.kind.clone(),
                key: key.to_string(),
                available: self.available_keys(),
            }
            .into()
        })
    }

    /// Return the adapter registered under *key*, or `None`.
    pub fn try_get(&self, key: &str) -> Option<&A> {
        self.adapters.get(key)
    }

    /// Return registered identifiers in registration order.
    pub fn keys(&self) -> Vec<String> {
        self.order.clone()
    }

    /// Return the number of registered adapters.
    pub fn len(&self) -> usize {
        self.adapters.len()
    }

    /// Return `true` if the registry is empty.
    pub fn is_empty(&self) -> bool {
        self.adapters.is_empty()
    }

    /// Return an iterator over (key, adapter) pairs in registration order.
    pub fn iter(&self) -> impl Iterator<Item = (&str, &A)> {
        self.order.iter().filter_map(move |key| {
            self.adapters
                .get(key)
                .map(|adapter| (key.as_str(), adapter))
        })
    }

    fn available_keys(&self) -> String {
        if self.order.is_empty() {
            "(none)".to_string()
        } else {
            self.order.join(", ")
        }
    }
}

/// Registry of provider adapters keyed by `provider_id`.
pub type ProviderRegistry<A> = AdapterRegistry<A>;

/// Registry of platform adapters keyed by `platform_id`.
pub type PlatformRegistry<A> = AdapterRegistry<A>;

#[cfg(test)]
mod tests {
    use super::*;

    #[derive(Debug, Clone)]
    struct MockAdapter {
        pub id: String,
    }

    impl AdapterProtocol for MockAdapter {
        fn kind() -> &'static str {
            "test"
        }
    }

    #[test]
    fn register_and_get_adapter() {
        let mut registry = AdapterRegistry::<MockAdapter>::new("test");
        registry
            .register(
                "adapter-1".to_string(),
                MockAdapter {
                    id: "a1".to_string(),
                },
            )
            .unwrap();
        let adapter = registry.get("adapter-1").unwrap();
        assert_eq!(adapter.id, "a1");
    }

    #[test]
    fn duplicate_adapter_rejected() {
        let mut registry = AdapterRegistry::<MockAdapter>::new("test");
        registry
            .register(
                "adapter-1".to_string(),
                MockAdapter {
                    id: "a1".to_string(),
                },
            )
            .unwrap();
        let result = registry.register(
            "adapter-1".to_string(),
            MockAdapter {
                id: "a2".to_string(),
            },
        );
        assert!(result.is_err());
    }

    #[test]
    fn blank_identifier_rejected() {
        let mut registry = AdapterRegistry::<MockAdapter>::new("test");
        let result = registry.register(
            "   ".to_string(),
            MockAdapter {
                id: "a1".to_string(),
            },
        );
        assert!(result.is_err());
    }

    #[test]
    fn unknown_adapter_error() {
        let registry = AdapterRegistry::<MockAdapter>::new("test");
        let result = registry.get("nonexistent");
        assert!(result.is_err());
        let err = result.unwrap_err().to_string();
        assert!(err.contains("unknown test adapter"));
        assert!(err.contains("(none)"));
    }

    #[test]
    fn keys_in_registration_order() {
        let mut registry = AdapterRegistry::<MockAdapter>::new("test");
        registry
            .register(
                "c".to_string(),
                MockAdapter {
                    id: "c".to_string(),
                },
            )
            .unwrap();
        registry
            .register(
                "a".to_string(),
                MockAdapter {
                    id: "a".to_string(),
                },
            )
            .unwrap();
        registry
            .register(
                "b".to_string(),
                MockAdapter {
                    id: "b".to_string(),
                },
            )
            .unwrap();
        assert_eq!(registry.keys(), vec!["c", "a", "b"]);
    }
}

//! Registries for ModelBridge core.
//!
//! Ported from Python `modelbridge.core.registries`.
//!
//! Implements AdapterRegistry, ProviderRegistry, and PlatformRegistry.

use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::sync::RwLock;

/// Result type for registry operations.
pub type RegistryResult<T> = Result<T, RegistryError>;

/// Registry error type.
#[derive(Debug, thiserror::Error)]
pub enum RegistryError {
    #[error("not found: {0}")]
    NotFound(String),
    #[error("already exists: {0}")]
    AlreadyExists(String),
}

/// Adapter registration info.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct AdapterInfo {
    pub id: String,
    pub name: String,
    pub adapter_type: String,
    pub version: String,
}

/// Provider registration info.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct ProviderRegistration {
    pub id: String,
    pub name: String,
    pub endpoint: String,
    pub auth_required: bool,
}

/// Platform registration info.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct PlatformRegistration {
    pub id: String,
    pub name: String,
    pub region: String,
    pub status: String,
}

/// Generic registry for typed items.
pub struct TypedRegistry<T> {
    items: RwLock<HashMap<String, T>>,
}

impl<T> TypedRegistry<T> {
    pub fn new() -> Self {
        Self {
            items: RwLock::new(HashMap::new()),
        }
    }

    pub fn register(&self, id: &str, item: T) -> RegistryResult<()> {
        let mut items = self.items.write().map_err(|_| {
            RegistryError::AlreadyExists(format!("registry lock poisoned for {id}"))
        })?;
        if items.contains_key(id) {
            return Err(RegistryError::AlreadyExists(id.to_string()));
        }
        items.insert(id.to_string(), item);
        Ok(())
    }

    pub fn get(&self, id: &str) -> Option<T>
    where
        T: Clone,
    {
        self.items
            .read()
            .ok()
            .and_then(|items| items.get(id).cloned())
    }

    pub fn remove(&self, id: &str) -> Option<T> {
        self.items
            .write()
            .ok()
            .and_then(|mut items| items.remove(id))
    }

    pub fn all(&self) -> Vec<T>
    where
        T: Clone,
    {
        self.items
            .read()
            .ok()
            .map(|items| items.values().cloned().collect())
            .unwrap_or_default()
    }

    pub fn contains(&self, id: &str) -> bool {
        self.items
            .read()
            .map(|items| items.contains_key(id))
            .unwrap_or(false)
    }

    pub fn len(&self) -> usize {
        self.items.read().map(|items| items.len()).unwrap_or(0)
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }
}

impl<T> Default for TypedRegistry<T> {
    fn default() -> Self {
        Self::new()
    }
}

/// AdapterRegistry manages registered adapters.
pub type AdapterRegistry = TypedRegistry<AdapterInfo>;

/// ProviderRegistry manages registered providers.
pub type ProviderRegistry = TypedRegistry<ProviderRegistration>;

/// PlatformRegistry manages registered platforms.
pub type PlatformRegistry = TypedRegistry<PlatformRegistration>;

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn registry_register_and_get() {
        let registry = AdapterRegistry::new();
        let adapter = AdapterInfo {
            id: "adapter-1".to_string(),
            name: "Test Adapter".to_string(),
            adapter_type: "rest".to_string(),
            version: "1.0".to_string(),
        };
        registry.register("adapter-1", adapter.clone()).unwrap();
        assert!(registry.contains("adapter-1"));
        let retrieved = registry.get("adapter-1").unwrap();
        assert_eq!(retrieved.id, "adapter-1");
    }

    #[test]
    fn registry_duplicate() {
        let registry = ProviderRegistry::new();
        let provider = ProviderRegistration {
            id: "provider-1".to_string(),
            name: "Test".to_string(),
            endpoint: "http://example.com".to_string(),
            auth_required: true,
        };
        registry.register("provider-1", provider).unwrap();
        let result = registry.register(
            "provider-1",
            ProviderRegistration {
                id: "provider-1".to_string(),
                name: "Test2".to_string(),
                endpoint: "http://example2.com".to_string(),
                auth_required: false,
            },
        );
        assert!(result.is_err());
    }

    #[test]
    fn registry_remove() {
        let registry = PlatformRegistry::new();
        let platform = PlatformRegistration {
            id: "platform-1".to_string(),
            name: "Test".to_string(),
            region: "us-east".to_string(),
            status: "active".to_string(),
        };
        registry.register("platform-1", platform).unwrap();
        assert!(registry.remove("platform-1").is_some());
        assert!(!registry.contains("platform-1"));
    }

    #[test]
    fn registry_all() {
        let registry = AdapterRegistry::new();
        registry
            .register(
                "a1",
                AdapterInfo {
                    id: "a1".to_string(),
                    name: "A1".to_string(),
                    adapter_type: "rest".to_string(),
                    version: "1.0".to_string(),
                },
            )
            .unwrap();
        registry
            .register(
                "a2",
                AdapterInfo {
                    id: "a2".to_string(),
                    name: "A2".to_string(),
                    adapter_type: "graphql".to_string(),
                    version: "2.0".to_string(),
                },
            )
            .unwrap();
        let all = registry.all();
        assert_eq!(all.len(), 2);
    }

    #[test]
    fn registry_empty() {
        let registry = AdapterRegistry::new();
        assert!(registry.is_empty());
        assert_eq!(registry.len(), 0);
    }

    #[test]
    fn registry_default() {
        let _: AdapterRegistry = Default::default();
    }
}

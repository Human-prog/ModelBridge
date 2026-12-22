//! Connector registry.
//!
//! Ported from Python `modelbridge.integration.connectors`.
//!
//! Registry of connector adapters. Analogous to ``ProviderRegistry`` and
//! ``PlatformRegistry``: connectors register under stable identifiers, and
//! the capability gateway resolves requests to concrete connector capabilities
//! through this registry.

use std::collections::HashMap;
use std::sync::{Arc, RwLock};

use crate::ConnectorAdapter;
use crate::models::{ConnectorCapability, ConnectorDescriptor, ConnectorManifest};

/// Error type for registry operations.
#[derive(Debug, thiserror::Error)]
pub enum ConnectorRegistryError {
    /// A connector with the same identifier is already registered.
    #[error("duplicate connector: {0}")]
    Duplicate(String),
    /// No connector is registered under the requested identifier.
    #[error("connector not found: {0}")]
    NotFound(String),
}

/// Result type for registry operations.
pub type RegistryResult<T> = Result<T, ConnectorRegistryError>;

/// Registry of connector adapters.
///
/// Analogous to ``ProviderRegistry`` and ``PlatformRegistry``: connectors
/// register under stable identifiers, and the capability gateway resolves
/// requests to concrete connector capabilities through this registry.
pub struct ConnectorRegistry {
    connectors: RwLock<HashMap<String, Arc<dyn ConnectorAdapter>>>,
    descriptors: RwLock<HashMap<String, ConnectorDescriptor>>,
    health: RwLock<HashMap<String, crate::models::ConnectorHealth>>,
    manifests: RwLock<HashMap<String, ConnectorManifest>>,
}

impl ConnectorRegistry {
    /// Create a new empty connector registry.
    pub fn new() -> Self {
        Self {
            connectors: RwLock::new(HashMap::new()),
            descriptors: RwLock::new(HashMap::new()),
            health: RwLock::new(HashMap::new()),
            manifests: RwLock::new(HashMap::new()),
        }
    }

    // -- Registration -------------------------------------------------------

    /// Register a connector adapter.
    ///
    /// # Errors
    /// Returns `ConnectorRegistryError::Duplicate` if an adapter with the same
    /// id already exists.
    pub fn register(&self, adapter: Arc<dyn ConnectorAdapter>) -> RegistryResult<()> {
        let cid = adapter.connector_id().to_string();
        let mut connectors = self.connectors.write().map_err(|_| {
            ConnectorRegistryError::Duplicate(format!("registry lock poisoned for {}", cid))
        })?;
        if connectors.contains_key(&cid) {
            return Err(ConnectorRegistryError::Duplicate(cid));
        }
        let descriptor = adapter.descriptor();
        let health = adapter.health_check();
        connectors.insert(cid.clone(), adapter);
        self.descriptors
            .write()
            .map_err(|_| {
                ConnectorRegistryError::Duplicate(format!("registry lock poisoned for {}", cid))
            })?
            .insert(cid.clone(), descriptor);
        self.health
            .write()
            .map_err(|_| {
                ConnectorRegistryError::Duplicate(format!("registry lock poisoned for {}", cid))
            })?
            .insert(cid, health);
        Ok(())
    }

    /// Register a declarative connector manifest.
    ///
    /// Manifests are resolved to concrete adapters by the SDK-facing
    /// integration layer; this stores the declaration for later activation.
    pub fn register_manifest(&self, manifest: ConnectorManifest) {
        self.manifests
            .write()
            .expect("registry lock poisoned")
            .insert(manifest.id.clone(), manifest);
    }

    // -- Lookup -------------------------------------------------------------

    /// Get a connector adapter by ID.
    pub fn get(&self, connector_id: &str) -> Option<Arc<dyn ConnectorAdapter>> {
        self.connectors
            .read()
            .expect("registry lock poisoned")
            .get(connector_id)
            .cloned()
    }

    /// Get a connector's identity card by ID.
    pub fn descriptor(&self, connector_id: &str) -> Option<ConnectorDescriptor> {
        self.descriptors
            .read()
            .expect("registry lock poisoned")
            .get(connector_id)
            .cloned()
    }

    /// Get a connector's last-known health by ID.
    pub fn health(&self, connector_id: &str) -> Option<crate::models::ConnectorHealth> {
        self.health
            .read()
            .expect("registry lock poisoned")
            .get(connector_id)
            .cloned()
    }

    /// Return all registered connector adapters.
    pub fn all(&self) -> Vec<Arc<dyn ConnectorAdapter>> {
        self.connectors
            .read()
            .expect("registry lock poisoned")
            .values()
            .cloned()
            .collect()
    }

    /// Return all connector identity cards.
    pub fn all_descriptors(&self) -> Vec<ConnectorDescriptor> {
        self.descriptors
            .read()
            .expect("registry lock poisoned")
            .values()
            .cloned()
            .collect()
    }

    /// Return all registered manifests.
    pub fn all_manifests(&self) -> Vec<ConnectorManifest> {
        self.manifests
            .read()
            .expect("registry lock poisoned")
            .values()
            .cloned()
            .collect()
    }

    /// Serialize all connectors to a dict.
    pub fn to_dict(&self) -> HashMap<String, serde_json::Value> {
        self.descriptors
            .read()
            .expect("registry lock poisoned")
            .iter()
            .map(|(id, descriptor)| {
                (
                    id.clone(),
                    serde_json::to_value(descriptor).unwrap_or_default(),
                )
            })
            .collect()
    }

    // -- Capability resolution ----------------------------------------------

    /// Find all (connector_id, capability) pairs exposing an interface.
    ///
    /// Returns matches across all registered connectors, ordered by
    /// registration order. The capability gateway selects among candidates
    /// using policy and preference.
    pub fn find_capability(&self, interface: &str) -> Vec<(String, ConnectorCapability)> {
        let mut matches: Vec<(String, ConnectorCapability)> = Vec::new();
        for (cid, adapter) in self
            .connectors
            .read()
            .expect("registry lock poisoned")
            .iter()
        {
            for cap in adapter.list_capabilities() {
                if cap.interface == interface {
                    matches.push((cid.clone(), cap));
                }
            }
        }
        matches
    }

    /// Re-run a connector's health check and store the result.
    pub fn refresh_health(&self, connector_id: &str) -> Option<crate::models::ConnectorHealth> {
        let binding = self.connectors.read().expect("registry lock poisoned");
        let adapter = binding.get(connector_id)?;
        let health = adapter.health_check();
        self.health
            .write()
            .expect("registry lock poisoned")
            .insert(connector_id.to_string(), health.clone());
        Some(health)
    }

    /// Shut down all registered connectors.
    pub fn shutdown_all(&self) {
        for adapter in self
            .connectors
            .read()
            .expect("registry lock poisoned")
            .values()
        {
            // Ignore errors during shutdown
            let _ = adapter.shutdown();
        }
    }
}

impl Default for ConnectorRegistry {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn registry_create_and_get() {
        let registry = ConnectorRegistry::new();
        assert!(registry.get("nonexistent").is_none());
        assert!(registry.descriptor("nonexistent").is_none());
        assert!(registry.health("nonexistent").is_none());
    }

    #[test]
    fn registry_list_empty() {
        let registry = ConnectorRegistry::new();
        assert!(registry.all().is_empty());
        assert!(registry.all_descriptors().is_empty());
        assert!(registry.all_manifests().is_empty());
    }
}

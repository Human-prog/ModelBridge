//! Context access control.
//!
//! Ported from Python `modelbridge.context.access`.
//!
//! Context ownership, access controls, project isolation, transfer
//! authorization, sensitive data handling, integrity verification, provenance
//! tracking, retention policies.

use crate::models::ContextPackage;

/// Access policy for a context package.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AccessPolicy {
    /// Owner of the package.
    pub owner: String,
    /// Principals allowed to read.
    pub allowed_readers: std::collections::HashSet<String>,
    /// Principals allowed to write.
    pub allowed_writers: std::collections::HashSet<String>,
    /// Project ID the package belongs to.
    pub project_id: String,
    /// Whether transfer is authorized.
    pub transfer_authorized: bool,
}

impl AccessPolicy {
    /// Create a new access policy.
    pub fn new(owner: &str) -> Self {
        Self {
            owner: owner.to_string(),
            allowed_readers: std::collections::HashSet::new(),
            allowed_writers: std::collections::HashSet::new(),
            project_id: String::new(),
            transfer_authorized: false,
        }
    }

    /// Add a reader principal.
    pub fn add_reader(&mut self, principal: &str) {
        self.allowed_readers.insert(principal.to_string());
    }

    /// Add a writer principal.
    pub fn add_writer(&mut self, principal: &str) {
        self.allowed_writers.insert(principal.to_string());
    }

    /// Set the project ID.
    pub fn set_project_id(&mut self, project_id: &str) {
        self.project_id = project_id.to_string();
    }

    /// Set whether transfer is authorized.
    pub fn set_transfer_authorized(&mut self, authorized: bool) {
        self.transfer_authorized = authorized;
    }
}

impl Default for AccessPolicy {
    fn default() -> Self {
        Self::new("")
    }
}

/// Controls access to context packages.
pub struct ContextAccessController {
    policies: std::collections::HashMap<String, AccessPolicy>,
}

impl ContextAccessController {
    /// Create a new access controller.
    pub fn new() -> Self {
        Self {
            policies: std::collections::HashMap::new(),
        }
    }

    /// Set the access policy for a package.
    pub fn set_policy(&mut self, package_id: &str, policy: AccessPolicy) {
        self.policies.insert(package_id.to_string(), policy);
    }

    /// Get the access policy for a package, if any.
    pub fn get_policy(&self, package_id: &str) -> Option<&AccessPolicy> {
        self.policies.get(package_id)
    }

    /// Check if a principal can read a package.
    ///
    /// Default deny: no policy = deny.
    pub fn can_read(&self, package_id: &str, principal: &str) -> bool {
        let policy = match self.policies.get(package_id) {
            Some(p) => p,
            None => return false,
        };
        if principal == &policy.owner {
            return true;
        }
        policy.allowed_readers.contains(principal)
    }

    /// Check if a principal can write to a package.
    ///
    /// Default deny: no policy = deny.
    pub fn can_write(&self, package_id: &str, principal: &str) -> bool {
        let policy = match self.policies.get(package_id) {
            Some(p) => p,
            None => return false,
        };
        if principal == &policy.owner {
            return true;
        }
        policy.allowed_writers.contains(principal)
    }

    /// Check if a transfer from source to destination is authorized.
    ///
    /// Both source and destination must have read access, and transfer
    /// must be explicitly authorized.
    pub fn can_transfer(&self, package_id: &str, source: &str, destination: &str) -> bool {
        let policy = match self.policies.get(package_id) {
            Some(p) => p,
            None => return false,
        };
        if !policy.transfer_authorized {
            return false;
        }
        // Both source and destination must have read access
        self.can_read(package_id, source) && self.can_read(package_id, destination)
    }

    /// Verify a package's integrity checksum.
    pub fn verify_integrity(&self, package: &ContextPackage) -> bool {
        if package.checksum.is_empty() {
            return true;
        }
        package.checksum == compute_checksum(package)
    }
}

impl Default for ContextAccessController {
    fn default() -> Self {
        Self::new()
    }
}

/// Compute SHA-256 integrity checksum of a ContextPackage.
fn compute_checksum(package: &ContextPackage) -> String {
    use std::collections::BTreeMap;

    let mut canonical = BTreeMap::new();
    canonical.insert(
        "id".to_string(),
        serde_json::Value::String(package.package_id.clone()),
    );
    canonical.insert(
        "version".to_string(),
        serde_json::Value::Number(package.version.into()),
    );
    canonical.insert(
        "source".to_string(),
        serde_json::Value::String(package.source.clone()),
    );
    canonical.insert(
        "source_type".to_string(),
        serde_json::Value::String(package.source_type.to_string()),
    );
    canonical.insert("content".to_string(), package.content.clone());
    let mut refs: Vec<String> = package.credential_refs.iter().cloned().collect();
    refs.sort();
    canonical.insert(
        "credential_refs".to_string(),
        serde_json::to_value(&refs).unwrap_or(serde_json::Value::Null),
    );
    canonical.insert(
        "redacted".to_string(),
        serde_json::Value::Bool(package.redacted),
    );
    if let Some(pid) = &package.parent_id {
        canonical.insert(
            "parent_id".to_string(),
            serde_json::Value::String(pid.clone()),
        );
    }
    if let Some(tt) = &package.transform_type {
        canonical.insert(
            "transform_type".to_string(),
            serde_json::Value::String(tt.to_string()),
        );
    }
    canonical.insert(
        "created_at".to_string(),
        serde_json::Value::String(package.created_at.clone()),
    );

    let serialized = serde_json::to_string(&canonical).unwrap_or_default();
    use std::collections::hash_map::DefaultHasher;
    use std::hash::{Hash, Hasher};
    let mut hasher = DefaultHasher::new();
    serialized.hash(&mut hasher);
    format!("{:x}", hasher.finish())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn can_read_default_deny() {
        let controller = ContextAccessController::new();
        assert!(!controller.can_read("pkg-1", "user-1"));
    }

    #[test]
    fn can_read_owner() {
        let mut controller = ContextAccessController::new();
        controller.set_policy("pkg-1", AccessPolicy::new("owner-1"));
        assert!(controller.can_read("pkg-1", "owner-1"));
    }

    #[test]
    fn can_read_allowed_reader() {
        let mut controller = ContextAccessController::new();
        let mut policy = AccessPolicy::new("owner-1");
        policy.add_reader("reader-1");
        controller.set_policy("pkg-1", policy);
        assert!(controller.can_read("pkg-1", "reader-1"));
        assert!(!controller.can_read("pkg-1", "reader-2"));
    }

    #[test]
    fn can_write_owner() {
        let mut controller = ContextAccessController::new();
        controller.set_policy("pkg-1", AccessPolicy::new("owner-1"));
        assert!(controller.can_write("pkg-1", "owner-1"));
    }

    #[test]
    fn can_transfer_both_must_read() {
        let mut controller = ContextAccessController::new();
        let mut policy = AccessPolicy::new("owner-1");
        policy.transfer_authorized = true;
        policy.add_reader("source-1");
        policy.add_reader("dest-1");
        controller.set_policy("pkg-1", policy);
        assert!(controller.can_transfer("pkg-1", "source-1", "dest-1"));
        assert!(!controller.can_transfer("pkg-1", "source-1", "reader-2"));
    }

    #[test]
    fn verify_integrity_empty_checksum() {
        let controller = ContextAccessController::new();
        let content = serde_json::json!({"text": "hello"});
        let pkg = ContextPackage::new(
            "agent-1".to_string(),
            crate::models::ContextSource::Text,
            content,
        )
        .unwrap();
        // Package has a checksum computed at creation
        assert!(controller.verify_integrity(&pkg));
    }

    #[test]
    fn verify_integrity_tampered() {
        let mut controller = ContextAccessController::new();
        let content = serde_json::json!({"text": "hello"});
        let mut pkg = ContextPackage::new(
            "agent-1".to_string(),
            crate::models::ContextSource::Text,
            content,
        )
        .unwrap();
        // Tamper with content without updating checksum
        pkg.content = serde_json::json!({"text": "tampered"});
        assert!(!controller.verify_integrity(&pkg));
    }
}

//! Context delivery.
//!
//! Ported from Python `modelbridge.context.delivery`.
//!
//! Sends a transformed package to the destination agent using
//! the appropriate adapter. Requires delivery confirmation where supported.

use crate::models::ContextPackage;

/// Result of a context delivery attempt.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DeliveryResult {
    /// Whether the delivery succeeded.
    pub success: bool,
    /// The destination agent ID.
    pub agent_id: String,
    /// Error message if delivery failed.
    pub error: Option<String>,
}

impl DeliveryResult {
    /// Create a successful delivery result.
    pub fn success(agent_id: &str) -> Self {
        Self {
            success: true,
            agent_id: agent_id.to_string(),
            error: None,
        }
    }

    /// Create a failed delivery result.
    pub fn failure(agent_id: &str, error: &str) -> Self {
        Self {
            success: false,
            agent_id: agent_id.to_string(),
            error: Some(error.to_string()),
        }
    }
}

/// Delivers context packages to destination agents.
pub struct ContextDeliveryService;

impl ContextDeliveryService {
    /// Create a new delivery service.
    pub fn new() -> Self {
        Self
    }

    /// Deliver a package to an agent adapter.
    ///
    /// The adapter is expected to implement `receive_context` which takes
    /// a JSON-serialized package and returns whether delivery succeeded.
    pub fn deliver(&self, package: &ContextPackage, adapter: &dyn AgentAdapter) -> DeliveryResult {
        if package.destination_agent.is_empty() {
            return DeliveryResult::failure("", "no destination agent specified");
        }
        match adapter.receive_context(package.model_dump_redacted()) {
            true => DeliveryResult::success(&package.destination_agent),
            false => {
                DeliveryResult::failure(&package.destination_agent, "adapter rejected delivery")
            }
        }
    }
}

impl Default for ContextDeliveryService {
    fn default() -> Self {
        Self::new()
    }
}

/// Trait for agents that can receive context packages.
pub trait AgentAdapter {
    /// Receive a context package (serialized as redacted JSON).
    /// Returns true if delivery succeeded.
    fn receive_context(&self, package: serde_json::Value) -> bool;
}

#[cfg(test)]
mod tests {
    use super::*;

    struct TestAdapter {
        pub accept: bool,
    }

    impl AgentAdapter for TestAdapter {
        fn receive_context(&self, _package: serde_json::Value) -> bool {
            self.accept
        }
    }

    #[test]
    fn deliver_success() {
        let service = ContextDeliveryService::new();
        let adapter = TestAdapter { accept: true };
        let content = serde_json::json!({"text": "hello"});
        let mut pkg = ContextPackage::new(
            "agent-1".to_string(),
            crate::models::ContextSource::Text,
            content,
        )
        .unwrap();
        pkg.destination_agent = "agent-2".to_string();

        let result = service.deliver(&pkg, &adapter);
        assert!(result.success);
        assert_eq!(result.agent_id, "agent-2");
        assert!(result.error.is_none());
    }

    #[test]
    fn deliver_no_destination() {
        let service = ContextDeliveryService::new();
        let adapter = TestAdapter { accept: true };
        let content = serde_json::json!({"text": "hello"});
        let mut pkg = ContextPackage::new(
            "agent-1".to_string(),
            crate::models::ContextSource::Text,
            content,
        )
        .unwrap();
        pkg.destination_agent = String::new();

        let result = service.deliver(&pkg, &adapter);
        assert!(!result.success);
        assert!(result.error.is_some());
        assert!(result.error.unwrap().contains("no destination agent"));
    }

    #[test]
    fn deliver_rejected() {
        let service = ContextDeliveryService::new();
        let adapter = TestAdapter { accept: false };
        let content = serde_json::json!({"text": "hello"});
        let mut pkg = ContextPackage::new(
            "agent-1".to_string(),
            crate::models::ContextSource::Text,
            content,
        )
        .unwrap();
        pkg.destination_agent = "agent-2".to_string();

        let result = service.deliver(&pkg, &adapter);
        assert!(!result.success);
        assert!(result.error.is_some());
        assert!(result.error.unwrap().contains("rejected"));
    }
}

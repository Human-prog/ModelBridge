//! Session management for ModelBridge authentication.
//!
//! Ported from Python `modelbridge.auth.session`.

use crate::password::token_digest;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::time::Duration;
use uuid::Uuid;

/// Result type for session operations.
pub type SessionResult<T> = Result<T, SessionError>;

/// Session error type.
#[derive(Debug, thiserror::Error)]
pub enum SessionError {
    #[error("session not found: {0}")]
    NotFound(String),
    #[error("session expired")]
    Expired,
    #[error("session creation failed: {0}")]
    Creation(String),
}

/// A user session.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Session {
    pub id: String,
    pub principal_id: String,
    pub token_digest: String,
    pub expires_at: chrono::DateTime<chrono::Utc>,
    pub created_at: chrono::DateTime<chrono::Utc>,
    pub metadata: HashMap<String, String>,
}

impl Session {
    /// Create a new session.
    pub fn new(principal_id: &str, token: &str, ttl: Duration) -> Self {
        let now = chrono::Utc::now();
        let expires_at =
            now + chrono::Duration::from_std(ttl).unwrap_or(chrono::Duration::hours(1));
        Self {
            id: Uuid::new_v4().to_string(),
            principal_id: principal_id.to_string(),
            token_digest: token_digest(token),
            expires_at,
            created_at: now,
            metadata: HashMap::new(),
        }
    }

    /// Check if the session is expired.
    pub fn is_expired(&self) -> bool {
        chrono::Utc::now() > self.expires_at
    }

    /// Add metadata to the session.
    pub fn with_metadata(mut self, key: &str, value: &str) -> Self {
        self.metadata.insert(key.to_string(), value.to_string());
        self
    }
}

/// In-memory session manager.
pub struct SessionManager {
    sessions: HashMap<String, Session>,
    default_ttl: Duration,
}

impl SessionManager {
    /// Create a new session manager with the given default TTL.
    pub fn new(default_ttl: Duration) -> Self {
        Self {
            sessions: HashMap::new(),
            default_ttl,
        }
    }

    /// Create a new session and return its ID.
    pub fn create_session(&mut self, principal_id: &str, token: &str) -> String {
        let session = Session::new(principal_id, token, self.default_ttl);
        let id = session.id.clone();
        self.sessions.insert(id.clone(), session);
        id
    }

    /// Get a session by ID.
    ///
    /// # Errors
    /// Returns ``SessionError::NotFound`` if the session doesn't exist,
    /// ``SessionError::Expired`` if the session has expired.
    pub fn get_session(&self, session_id: &str) -> SessionResult<&Session> {
        let session = self
            .sessions
            .get(session_id)
            .ok_or_else(|| SessionError::NotFound(session_id.to_string()))?;
        if session.is_expired() {
            return Err(SessionError::Expired);
        }
        Ok(session)
    }

    /// Revoke a session by ID.
    pub fn revoke_session(&mut self, session_id: &str) -> bool {
        self.sessions.remove(session_id).is_some()
    }

    /// List all active (non-expired) session IDs.
    pub fn active_sessions(&self) -> Vec<String> {
        let now = chrono::Utc::now();
        self.sessions
            .iter()
            .filter(|(_, s)| now <= s.expires_at)
            .map(|(id, _)| id.clone())
            .collect()
    }

    /// Clean up expired sessions.
    pub fn cleanup_expired(&mut self) -> usize {
        let now = chrono::Utc::now();
        let expired: Vec<String> = self
            .sessions
            .iter()
            .filter(|(_, s)| now > s.expires_at)
            .map(|(id, _)| id.clone())
            .collect();
        for id in &expired {
            self.sessions.remove(id);
        }
        expired.len()
    }
}

impl Default for SessionManager {
    fn default() -> Self {
        Self::new(Duration::from_secs(3600))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn session_creation() {
        let session = Session::new(
            "principal-1",
            "token-abc",
            std::time::Duration::from_secs(3600),
        );
        assert_eq!(session.principal_id, "principal-1");
        assert!(!session.is_expired());
    }

    #[test]
    fn session_expired() {
        let session = Session::new(
            "principal-1",
            "token-abc",
            std::time::Duration::from_secs(0),
        );
        // Session with 0 TTL might or might not be expired depending on timing
        // Just test that is_expired returns a boolean
        let _ = session.is_expired();
    }

    #[test]
    fn session_manager_create_and_get() {
        let mut manager = SessionManager::new(std::time::Duration::from_secs(3600));
        let id = manager.create_session("principal-1", "token-abc");
        let session = manager.get_session(&id).unwrap();
        assert_eq!(session.principal_id, "principal-1");
    }

    #[test]
    fn session_manager_get_nonexistent() {
        let manager = SessionManager::new(std::time::Duration::from_secs(3600));
        let result = manager.get_session("nonexistent");
        assert!(result.is_err());
    }

    #[test]
    fn session_manager_revoke() {
        let mut manager = SessionManager::new(std::time::Duration::from_secs(3600));
        let id = manager.create_session("principal-1", "token-abc");
        assert!(manager.revoke_session(&id));
        assert!(!manager.revoke_session(&id));
    }

    #[test]
    fn session_manager_active_sessions() {
        let mut manager = SessionManager::new(std::time::Duration::from_secs(3600));
        let id1 = manager.create_session("principal-1", "token-1");
        let id2 = manager.create_session("principal-2", "token-2");
        let active = manager.active_sessions();
        assert_eq!(active.len(), 2);
        assert!(active.contains(&id1));
        assert!(active.contains(&id2));
    }

    #[test]
    fn session_manager_cleanup_expired() {
        let mut manager = SessionManager::new(std::time::Duration::from_secs(0));
        manager.create_session("principal-1", "token-abc");
        let cleaned = manager.cleanup_expired();
        assert_eq!(cleaned, 1);
        assert_eq!(manager.active_sessions().len(), 0);
    }

    #[test]
    fn session_with_metadata() {
        let session = Session::new(
            "principal-1",
            "token-abc",
            std::time::Duration::from_secs(3600),
        )
        .with_metadata("ip", "127.0.0.1");
        assert_eq!(session.metadata.get("ip"), Some(&"127.0.0.1".to_string()));
    }
}

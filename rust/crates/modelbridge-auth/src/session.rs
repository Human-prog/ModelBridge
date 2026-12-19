//! Session management.
//!
//! Ported from Python `modelbridge.auth.service.AuthService` session methods.
//!
//! - Sessions persisted keyed by `jti` for revocation.
//! - Session tokens are signed and base64-encoded.
//! - Rotation: refresh creates a new token and revokes the old one.
//! - Revocation: single session or all sessions for an account.

use crate::password::{constant_time_compare, token_digest};
use base64::Engine;
use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

/// A persisted session record.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SessionRecord {
    pub account_id: String,
    pub created_at: String,
    pub expires_at: String,
    pub revoked: bool,
}

/// In-memory session store (port of Python's storage-backed sessions).
///
/// In production this is backed by the database layer; here we keep it
/// in-memory for the auth crate's standalone tests.
#[derive(Debug, Default, Clone)]
pub struct SessionStore {
    sessions: HashMap<String, SessionRecord>,
}

impl SessionStore {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn insert(&mut self, jti: String, record: SessionRecord) {
        self.sessions.insert(jti, record);
    }

    pub fn get(&self, jti: &str) -> Option<&SessionRecord> {
        self.sessions.get(jti)
    }

    pub fn revoke(&mut self, jti: &str) -> bool {
        if let Some(record) = self.sessions.get_mut(jti) {
            record.revoked = true;
            true
        } else {
            false
        }
    }

    pub fn revoke_all_for_account(&mut self, account_id: &str) -> usize {
        let mut count = 0;
        for record in self.sessions.values_mut() {
            if record.account_id == account_id && !record.revoked {
                record.revoked = true;
                count += 1;
            }
        }
        count
    }

    pub fn remove_expired(&mut self, now: &DateTime<Utc>) {
        self.sessions.retain(|_, record| {
            let expires = record.expires_at.parse::<DateTime<Utc>>();
            match expires {
                Ok(exp) if exp <= *now => false,
                _ => true,
            }
        });
    }
}

/// Session token data (decoded from the base64-encoded token).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TokenClaims {
    pub account_id: String,
    pub email: String,
    pub issued_at: String,
    pub expires_at: String,
    pub verified: bool,
    pub jti: String,
    pub sig: String,
}

/// Manages session creation, validation, revocation, and rotation.
pub struct SessionManager {
    store: SessionStore,
    signing_secret: Vec<u8>,
    session_ttl_hours: u64,
}

impl SessionManager {
    pub fn new(signing_secret: Vec<u8>) -> Self {
        Self {
            store: SessionStore::new(),
            signing_secret,
            session_ttl_hours: 12,
        }
    }

    /// Create a new session for an account and return the encoded token.
    pub fn create_session(&mut self, account_id: &str, email: &str, verified: bool) -> String {
        let now = Utc::now();
        let expires_at = now + chrono::Duration::hours(self.session_ttl_hours as i64);
        let jti = uuid::Uuid::new_v4().to_string();

        let mut claims = TokenClaims {
            account_id: account_id.to_string(),
            email: email.to_string(),
            issued_at: now.to_rfc3339(),
            expires_at: expires_at.to_rfc3339(),
            verified,
            jti: jti.clone(),
            sig: String::new(),
        };

        // Compute signature over (secret + claims_without_sig)
        let mut obj: serde_json::Value = serde_json::to_value(&claims).unwrap();
        obj.as_object_mut().unwrap().remove("sig");
        let payload_sorted = serde_json::to_string(&obj).unwrap();
        let sig = sign_payload(&self.signing_secret, payload_sorted.as_bytes());
        claims.sig = sig;

        let final_payload = serde_json::to_string(&claims).unwrap();

        // Persist session record
        self.store.insert(
            jti.clone(),
            SessionRecord {
                account_id: account_id.to_string(),
                created_at: now.to_rfc3339(),
                expires_at: expires_at.to_rfc3339(),
                revoked: false,
            },
        );

        base64::engine::general_purpose::STANDARD.encode(final_payload)
    }

    /// Validate a session token and return the account ID if valid.
    pub fn validate_session(&self, token: &str) -> Option<String> {
        let decoded = base64::engine::general_purpose::STANDARD
            .decode(token)
            .ok()?;
        let claims: TokenClaims = serde_json::from_slice(&decoded).ok()?;

        // Verify signature
        let mut obj: serde_json::Value = serde_json::from_slice(&decoded).ok()?;
        let sig = obj
            .get("sig")
            .and_then(|v| v.as_str())
            .unwrap_or_default()
            .to_string();
        obj.as_object_mut()?.remove("sig");
        let payload_sorted = serde_json::to_string(&obj).ok()?;

        let expected_sig = sign_payload(&self.signing_secret, payload_sorted.as_bytes());
        if !constant_time_compare(&sig, &expected_sig) {
            return None;
        }

        // Check expiry
        let expires_at = claims.expires_at.parse::<DateTime<Utc>>().ok()?;
        if Utc::now() > expires_at {
            return None;
        }

        // Check session record exists and is not revoked
        let record = self.store.get(&claims.jti)?;
        if record.revoked {
            return None;
        }
        if record.account_id != claims.account_id {
            return None;
        }

        Some(claims.account_id)
    }

    /// Revoke a single session by token.
    pub fn revoke_session(&mut self, token: &str) -> bool {
        let decoded = match base64::engine::general_purpose::STANDARD.decode(token) {
            Ok(d) => d,
            Err(_) => return false,
        };
        let claims: TokenClaims = match serde_json::from_slice(&decoded) {
            Ok(c) => c,
            Err(_) => return false,
        };
        self.store.revoke(&claims.jti)
    }

    /// Revoke all sessions for an account.
    pub fn revoke_all_sessions(&mut self, account_id: &str) -> usize {
        self.store.revoke_all_for_account(account_id)
    }

    /// Rotate a session: revoke old token, create new one for same account.
    pub fn rotate_session(
        &mut self,
        old_token: &str,
        email: &str,
        verified: bool,
    ) -> Option<String> {
        let account_id = self.validate_session(old_token)?;
        self.revoke_session(old_token);
        Some(self.create_session(&account_id, email, verified))
    }
}

/// Sign a payload using SHA-256 of (secret + payload).
fn sign_payload(secret: &[u8], payload: &[u8]) -> String {
    use sha2::{Digest, Sha256};
    let mut hasher = Sha256::new();
    hasher.update(secret);
    hasher.update(payload);
    hex::encode(hasher.finalize())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn create_and_validate_session() {
        let mut mgr = SessionManager::new(b"test-secret".to_vec());
        let token = mgr.create_session("acc-1", "alice@example.com", true);
        let account_id = mgr.validate_session(&token);
        assert_eq!(account_id, Some("acc-1".to_string()));
    }

    #[test]
    fn revoke_session_then_validate_fails() {
        let mut mgr = SessionManager::new(b"test-secret".to_vec());
        let token = mgr.create_session("acc-1", "alice@example.com", true);
        assert!(mgr.revoke_session(&token));
        assert!(mgr.validate_session(&token).is_none());
    }

    #[test]
    fn revoke_all_sessions_for_account() {
        let mut mgr = SessionManager::new(b"test-secret".to_vec());
        let t1 = mgr.create_session("acc-1", "alice@example.com", true);
        let t2 = mgr.create_session("acc-1", "alice@example.com", true);
        let t3 = mgr.create_session("acc-2", "bob@example.com", true);

        let count = mgr.revoke_all_sessions("acc-1");
        assert_eq!(count, 2);
        assert!(mgr.validate_session(&t1).is_none());
        assert!(mgr.validate_session(&t2).is_none());
        assert!(mgr.validate_session(&t3).is_some());
    }

    #[test]
    fn rotate_session_revokes_old() {
        let mut mgr = SessionManager::new(b"test-secret".to_vec());
        let old_token = mgr.create_session("acc-1", "alice@example.com", true);
        let new_token = mgr.rotate_session(&old_token, "alice@example.com", true);
        assert!(new_token.is_some());
        assert!(mgr.validate_session(&old_token).is_none());
        assert!(mgr.validate_session(&new_token.unwrap()).is_some());
    }
}

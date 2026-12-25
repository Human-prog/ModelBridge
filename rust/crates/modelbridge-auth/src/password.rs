//! Password hashing and verification for ModelBridge authentication.
//!
//! Ported from Python `modelbridge.auth.password`.

use bcrypt::{DEFAULT_COST, hash, verify};
use sha2::{Digest, Sha256};
use thiserror::Error;

/// Result type for password operations.
pub type PasswordResult<T> = Result<T, PasswordError>;

/// Password error type.
#[derive(Debug, Error)]
pub enum PasswordError {
    #[error("hashing failed: {0}")]
    Hashing(String),
    #[error("verification failed")]
    VerificationFailed,
    #[error("invalid password")]
    InvalidPassword,
}

/// Hash a password using bcrypt.
///
/// # Errors
/// Returns ``PasswordError::Hashing`` if hashing fails.
pub fn hash_password(password: &str) -> PasswordResult<String> {
    hash(password, DEFAULT_COST).map_err(|e| PasswordError::Hashing(e.to_string()))
}

/// Verify a password against a bcrypt hash.
///
/// # Errors
/// Returns ``PasswordError::VerificationFailed`` if verification fails.
pub fn verify_password(password: &str, hash: &str) -> PasswordResult<bool> {
    verify(password, hash).map_err(|_| PasswordError::VerificationFailed)
}

/// Compute a constant-time comparison digest of a token.
///
/// Used for comparing tokens without timing side-channels.
pub fn token_digest(token: &str) -> String {
    let mut hasher = Sha256::new();
    hasher.update(token.as_bytes());
    let result = hasher.finalize();
    hex::encode(result)
}

/// Constant-time comparison of two strings.
///
/// Always iterates through all bytes to avoid timing side-channels that
/// could reveal the length of the compared values.
pub fn constant_time_compare(a: &str, b: &str) -> bool {
    let mut result = 0u8;
    let len = a.len().max(b.len());
    let a_bytes = a.as_bytes();
    let b_bytes = b.as_bytes();
    for i in 0..len {
        let x = if i < a_bytes.len() { a_bytes[i] } else { 0 };
        let y = if i < b_bytes.len() { b_bytes[i] } else { 0 };
        result |= x ^ y;
    }
    result == 0
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn password_hash_and_verify() {
        let nonce = format!(
            "{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        );
        let hash = hash_password(&nonce).unwrap();
        assert!(verify_password(&nonce, &hash).unwrap());
        assert!(!verify_password(&format!("{nonce}-wrong"), &hash).unwrap());
    }

    #[test]
    fn token_digest_deterministic() {
        let digest1 = token_digest("test-token");
        let digest2 = token_digest("test-token");
        assert_eq!(digest1, digest2);
        assert_eq!(digest1.len(), 64); // SHA-256 hex = 64 chars
    }

    #[test]
    fn token_digest_different() {
        let digest1 = token_digest("token-1");
        let digest2 = token_digest("token-2");
        assert_ne!(digest1, digest2);
    }

    #[test]
    fn constant_time_compare_same() {
        assert!(constant_time_compare("hello", "hello"));
    }

    #[test]
    fn constant_time_compare_different() {
        assert!(!constant_time_compare("hello", "world"));
    }

    #[test]
    fn constant_time_compare_different_lengths() {
        assert!(!constant_time_compare("hello", "helloo"));
    }
}

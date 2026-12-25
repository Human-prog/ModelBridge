//! Password hashing and token utilities.
//!
//! Ported from Python `modelbridge.auth.service` and
//! `modelbridge.communication.email`.
//!
//! - bcrypt password hashing (established, maintained algorithm).
//! - SHA-256 token digests for storage.
//! - Constant-time comparison.
//! - 24h token expiry, single-use enforcement (caller manages storage).

use bcrypt::{DEFAULT_COST, hash, verify};
use sha2::{Digest, Sha256};

/// Token time-to-live: 24 hours.
pub const TOKEN_TTL_SECONDS: u64 = 24 * 60 * 60;

/// Hash a password using bcrypt.
///
/// Returns the encoded hash string (includes salt and parameters),
/// suitable for storage. Verify with [`verify_password`].
pub fn hash_password(password: &str) -> Result<String, bcrypt::BcryptError> {
    hash(password, DEFAULT_COST)
}

/// Verify a password against a bcrypt hash.
pub fn verify_password(password: &str, hash: &str) -> bool {
    verify(password, hash).unwrap_or(false)
}

/// Compute the SHA-256 digest of a token for storage.
/// The raw token is never stored — only its hash.
pub fn token_digest(token: &str) -> String {
    let mut hasher = Sha256::new();
    hasher.update(token.as_bytes());
    hex::encode(hasher.finalize())
}

/// Constant-time comparison of two token hashes.
/// Returns `false` for empty hashes (defensive).
pub fn constant_time_compare(a: &str, b: &str) -> bool {
    if a.is_empty() || b.is_empty() {
        return false;
    }
    let a_bytes = a.as_bytes();
    let b_bytes = b.as_bytes();
    if a_bytes.len() != b_bytes.len() {
        return false;
    }
    let mut result = 0u8;
    for (x, y) in a_bytes.iter().zip(b_bytes.iter()) {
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
    assert!(verify_password(&nonce, &hash));
    assert!(!verify_password(&format!("{nonce}-wrong"), &hash));
    }

    #[test]
    fn token_digest_is_deterministic() {
        let d1 = token_digest("my-token");
        let d2 = token_digest("my-token");
        assert_eq!(d1, d2);
        assert_eq!(d1.len(), 64); // SHA-256 hex = 64 chars
    }

    #[test]
    fn constant_time_compare_works() {
        assert!(constant_time_compare("abc", "abc"));
        assert!(!constant_time_compare("abc", "abd"));
        assert!(!constant_time_compare("", "abc"));
        assert!(!constant_time_compare("abc", ""));
        assert!(!constant_time_compare("abc", "abcd"));
    }
}

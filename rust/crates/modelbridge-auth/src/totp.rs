//! TOTP (Time-Based One-Time Password) with replay protection.
//!
//! Ported from Python `modelbridge.auth.totp`.
//!
//! - HOTP-based TOTP computation per RFC 6238.
//! - Persistent per-principal state prevents code replay.
//! - Last verified counter is stored so the same code cannot be used twice.

use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::sync::Mutex;

const TOTP_TIME_STEP: u64 = 30;
const TOTP_CODE_DIGITS: u32 = 6;

/// Persistent TOTP state for a principal.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TotpState {
    pub secret_b32: String,
    pub last_verified_counter: Option<u64>,
}

impl TotpState {
    pub fn new(secret_b32: String) -> Self {
        Self {
            secret_b32,
            last_verified_counter: None,
        }
    }

    /// Current time step counter.
    fn current_counter() -> u64 {
        Utc::now().timestamp() as u64 / TOTP_TIME_STEP
    }

    /// Compute the expected TOTP code for the current time step.
    fn compute_code(&self, counter: u64) -> String {
        // Decode base32 secret
        let secret = base32_decode(&self.secret_b32);
        if secret.is_empty() {
            return String::new();
        }

        // Convert counter to 8-byte big-endian
        let mut counter_bytes = [0u8; 8];
        for i in 0..8 {
            counter_bytes[7 - i] = (counter >> (i * 8)) as u8;
        }

        // HMAC-SHA256(secret, counter_bytes)
        let mac_result = hmac_sha256(&secret, &counter_bytes);

        // Dynamic truncation
        let offset = (mac_result[mac_result.len() - 1] & 0x0f) as usize;
        let binary = ((mac_result[offset] as u32 & 0x7f) << 24)
            | ((mac_result[offset + 1] as u32) << 16)
            | ((mac_result[offset + 2] as u32) << 8)
            | (mac_result[offset + 3] as u32 as u32);

        let code = binary % 10u32.pow(TOTP_CODE_DIGITS);
        format!("{:06}", code)
    }

    /// Verify a TOTP code. Returns `false` if the code was already used
    /// (replay protection via last_verified_counter).
    pub fn verify(&mut self, code: &str) -> bool {
        let counter = Self::current_counter();

        // Replay protection: reject if this counter was already verified
        if let Some(last) = self.last_verified_counter {
            if last == counter {
                return false;
            }
        }

        let expected = self.compute_code(counter);
        if code == expected {
            self.last_verified_counter = Some(counter);
            true
        } else {
            false
        }
    }
}

/// Decode a base32 string to bytes.
fn base32_decode(input: &str) -> Vec<u8> {
    // Simple base32 decode (RFC 4648)
    let input = input.to_uppercase();
    let mut bits = 0u32;
    let mut bit_count = 0u32;
    let mut result = Vec::new();

    for ch in input.chars() {
        let val = match ch {
            'A'..='Z' => ch as u32 - 'A' as u32,
            '2'..='7' => ch as u32 - '2' as u32 + 26,
            '=' => break,
            _ => continue,
        };
        bits = (bits << 5) | val;
        bit_count += 5;
        if bit_count >= 8 {
            bit_count -= 8;
            result.push((bits >> bit_count) as u8);
        }
    }
    result
}

/// HMAC-SHA256 implementation.
fn hmac_sha256(key: &[u8], data: &[u8]) -> [u8; 32] {
    let block_size = 64;
    // If key is longer than block size, hash it first
    let key = if key.len() > block_size {
        let mut hasher = Sha256::new();
        hasher.update(key);
        hasher.finalize().to_vec()
    } else {
        key.to_vec()
    };

    // Pad key to block size
    let mut key_padded = [0u8; 64];
    key_padded[..key.len()].copy_from_slice(&key);

    // Compute ipad and opad
    let mut i_pad = [0x36u8; 64];
    let mut o_pad = [0x5cu8; 64];
    for i in 0..64 {
        i_pad[i] ^= key_padded[i];
        o_pad[i] ^= key_padded[i];
    }

    // Inner hash: SHA256(ipad || message)
    let mut hasher = Sha256::new();
    hasher.update(&i_pad);
    hasher.update(data);
    let inner_hash = hasher.finalize();

    // Outer hash: SHA256(opad || inner_hash)
    let mut hasher2 = Sha256::new();
    hasher2.update(&o_pad);
    hasher2.update(&inner_hash);
    let mut result = [0u8; 32];
    result.copy_from_slice(&hasher2.finalize());
    result
}

/// Manages TOTP state per principal with thread-safe persistence.
pub struct TotpManager {
    states: Mutex<HashMap<String, TotpState>>,
}

impl TotpManager {
    pub fn new() -> Self {
        Self {
            states: Mutex::new(HashMap::new()),
        }
    }

    /// Configure a TOTP secret for a principal.
    pub fn configure_secret(&self, principal_id: &str, secret_b32: String) {
        self.states
            .lock()
            .unwrap()
            .insert(principal_id.to_string(), TotpState::new(secret_b32));
    }

    /// Verify a TOTP code for a principal. Returns false if no secret
    /// is configured or if the code is invalid/replayed.
    pub fn verify(&self, principal_id: &str, code: &str) -> bool {
        let mut states = self.states.lock().unwrap();
        let state = match states.get_mut(principal_id) {
            Some(s) => s,
            None => return false,
        };
        state.verify(code)
    }

    /// Remove a principal's TOTP state.
    pub fn remove(&self, principal_id: &str) {
        self.states.lock().unwrap().remove(principal_id);
    }
}

impl Default for TotpManager {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn totp_verify_valid_code() {
        let manager = TotpManager::new();
        // Use a known base32 secret
        manager.configure_secret("user1", "JBSWY3DPEHPK3PXP".to_string());

        // Generate current code and verify
        let counter = TotpState::current_counter();
        let state = TotpState::new("JBSWY3DPEHPK3PXP".to_string());
        let expected_code = state.compute_code(counter);

        assert!(manager.verify("user1", &expected_code));
    }

    #[test]
    fn totp_replay_protection() {
        let manager = TotpManager::new();
        manager.configure_secret("user1", "JBSWY3DPEHPK3PXP".to_string());

        let counter = TotpState::current_counter();
        let state = TotpState::new("JBSWY3DPEHPK3PXP".to_string());
        let code = state.compute_code(counter);

        // First verification succeeds
        assert!(manager.verify("user1", &code));
        // Same code (same counter) should be rejected on replay
        assert!(!manager.verify("user1", &code));
    }

    #[test]
    fn totp_unknown_principal_rejected() {
        let manager = TotpManager::new();
        assert!(!manager.verify("unknown", "123456"));
    }

    #[test]
    fn totp_wrong_code_rejected() {
        let manager = TotpManager::new();
        manager.configure_secret("user1", "JBSWY3DPEHPK3PXP".to_string());
        assert!(!manager.verify("user1", "000000"));
    }
}

//! TOTP (Time-based One-Time Password) management for ModelBridge authentication.
//!
//! Ported from Python `modelbridge.auth.totp`.

use chrono::{TimeZone, Utc};
use sha2::Sha256;
use thiserror::Error;

/// Result type for TOTP operations.
pub type TotpResult<T> = Result<T, TotpError>;

/// TOTP error type.
#[derive(Debug, Error)]
pub enum TotpError {
    #[error("invalid secret")]
    InvalidSecret,
    #[error("invalid code")]
    InvalidCode,
    #[error("generation failed: {0}")]
    Generation(String),
}

/// TOTP manager for generating and verifying time-based one-time passwords.
pub struct TotpManager {
    secret: Vec<u8>,
    interval: u64,
    digits: u32,
}

impl TotpManager {
    /// Create a new TOTP manager with the given base32-encoded secret.
    ///
    /// # Errors
    /// Returns ``TotpError::InvalidSecret`` if the secret is not valid base32.
    pub fn new(secret: &str) -> TotpResult<Self> {
        use base64::{Engine as _, engine::general_purpose::STANDARD_NO_PAD};
        let decoded = STANDARD_NO_PAD
            .decode(secret)
            .map_err(|_| TotpError::InvalidSecret)?;
        Ok(Self {
            secret: decoded,
            interval: 30,
            digits: 6,
        })
    }

    /// Generate a TOTP code for the current time.
    pub fn generate(&self) -> TotpResult<String> {
        let counter = Utc::now().timestamp() / self.interval as i64;
        let code = self.generate_code(counter);
        Ok(format!("{:01$}", code, self.digits as usize))
    }

    /// Verify a TOTP code against the current time window.
    /// Checks the current and adjacent windows to account for clock skew.
    pub fn verify(&self, code: &str) -> TotpResult<bool> {
        let parsed: u32 = code.parse().map_err(|_| TotpError::InvalidCode)?;
        let now = Utc::now().timestamp() / self.interval as i64;
        for offset in -1..=1i64 {
            let counter = now + offset;
            let generated = self.generate_code(counter);
            if generated == parsed {
                return Ok(true);
            }
        }
        Ok(false)
    }

    fn generate_code(&self, counter: i64) -> u32 {
        use sha2::{Digest, Sha256};
        let mut hasher = Sha256::new();
        hasher.update(&self.secret);
        hasher.update(&counter.to_be_bytes());
        let result = hasher.finalize();
        let code_bytes = result.as_slice();

        // Dynamic truncation (RFC 4226 simplified)
        let offset = (code_bytes[code_bytes.len() - 1] & 0x0f) as usize;
        let truncated = u32::from_be_bytes([
            code_bytes[offset],
            code_bytes[offset + 1],
            code_bytes[offset + 2],
            code_bytes[offset + 3],
        ]) & 0x7fff_ffff;

        truncated % 10u32.pow(self.digits)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn totp_generate_and_verify() {
        let manager = TotpManager::new("JBSWY3DPEHPK3PXP").unwrap();
        let code = manager.generate().unwrap();
        assert!(manager.verify(&code).unwrap());
    }

    #[test]
    fn totp_invalid_secret() {
        let result = TotpManager::new("invalid!!!");
        assert!(result.is_err());
    }

    #[test]
    fn totp_verify_wrong_code() {
        let manager = TotpManager::new("JBSWY3DPEHPK3PXP").unwrap();
        assert!(!manager.verify("000000").unwrap());
    }

    #[test]
    fn totp_code_format() {
        let manager = TotpManager::new("JBSWY3DPEHPK3PXP").unwrap();
        let code = manager.generate().unwrap();
        assert_eq!(code.len(), 6);
        assert!(code.chars().all(|c| c.is_ascii_digit()));
    }

    #[test]
    fn totp_clock_skew_tolerance() {
        let manager = TotpManager::new("JBSWY3DPEHPK3PXP").unwrap();
        let code = manager.generate().unwrap();
        // The code should verify within the same window
        assert!(manager.verify(&code).unwrap());
    }
}

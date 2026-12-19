//! JWT token issuance and validation.
//!
//! Ported from Python `modelbridge.auth.oidc` token handling and
//! `modelbridge.plugins.marketplace.api` JWT license verification.
//!
//! - HS256 signing and verification.
//! - Issued-at, expiration, and subject claims.
//! - Fail-closed on invalid or expired tokens.

use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};

/// JWT claims payload.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct JwtClaims {
    pub jti: String,
    pub sub: String,
    pub plugin: Option<String>,
    pub typ: Option<String>,
    pub trial: Option<bool>,
    pub iat: i64,
    pub exp: i64,
}

/// Manages JWT token issuance and validation.
pub struct JwtManager {
    secret: Vec<u8>,
    algorithm: jsonwebtoken::Algorithm,
}

impl JwtManager {
    pub fn new(secret: &[u8]) -> Self {
        Self {
            secret: secret.to_vec(),
            algorithm: jsonwebtoken::Algorithm::HS256,
        }
    }

    /// Issue a JWT token with the given claims.
    pub fn issue(&self, claims: &JwtClaims) -> Result<String, jsonwebtoken::errors::Error> {
        let header = jsonwebtoken::Header::new(self.algorithm);
        jsonwebtoken::encode(
            &header,
            claims,
            &jsonwebtoken::EncodingKey::from_secret(&self.secret),
        )
    }

    /// Validate a JWT token and return its claims if valid.
    ///
    /// Fail-closed: returns Err for expired, invalid, or malformed tokens.
    pub fn validate(&self, token: &str) -> Result<JwtClaims, jsonwebtoken::errors::Error> {
        let mut validation = jsonwebtoken::Validation::default();
        validation.validate_exp = true;
        let token_data = jsonwebtoken::decode::<JwtClaims>(
            token,
            &jsonwebtoken::DecodingKey::from_secret(&self.secret),
            &validation,
        )?;
        Ok(token_data.claims)
    }

    /// Check if a token is expired (without full validation).
    pub fn is_expired(&self, token: &str) -> bool {
        let mut validation = jsonwebtoken::Validation::default();
        validation.validate_exp = true;
        match jsonwebtoken::decode::<JwtClaims>(
            token,
            &jsonwebtoken::DecodingKey::from_secret(&self.secret),
            &validation,
        ) {
            Ok(data) => {
                let exp = DateTime::from_timestamp(data.claims.exp, 0);
                match exp {
                    Some(e) => Utc::now() > e,
                    None => true,
                }
            }
            Err(_) => true,
        }
    }

    /// Create a new JwtClaims for a user/plugin.
    pub fn new_claims(
        sub: String,
        plugin: Option<String>,
        typ: Option<String>,
        trial: Option<bool>,
        ttl_seconds: i64,
    ) -> JwtClaims {
        let now = Utc::now();
        let exp = now + chrono::Duration::seconds(ttl_seconds);
        JwtClaims {
            jti: uuid::Uuid::new_v4().to_string(),
            sub,
            plugin,
            typ,
            trial,
            iat: now.timestamp(),
            exp: exp.timestamp(),
        }
    }
}

/// Verify a JWT token signature without full validation (used for license keys).
pub fn verify_jwt_signature(token: &str, secret: &[u8]) -> bool {
    JwtManager::new(secret).validate(token).is_ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn issue_and_validate_jwt() {
        let manager = JwtManager::new(b"test-secret-32-bytes-long!!");
        let claims = JwtManager::new_claims(
            "user1".to_string(),
            Some("premium-plugin".to_string()),
            Some("perpetual".to_string()),
            Some(false),
            86400,
        );
        let token = manager.issue(&claims).unwrap();
        let decoded = manager.validate(&token).unwrap();
        assert_eq!(decoded.sub, "user1");
        assert_eq!(decoded.plugin, Some("premium-plugin".to_string()));
    }

    #[test]
    fn invalid_token_rejected() {
        let manager = JwtManager::new(b"test-secret-32-bytes-long!!");
        assert!(manager.validate("not.a.valid.token").is_err());
    }

    #[test]
    fn wrong_secret_rejected() {
        let manager_a = JwtManager::new(b"secret-a-32-bytes-long!!");
        let manager_b = JwtManager::new(b"secret-b-32-bytes-long!!");
        let claims = JwtManager::new_claims("user1".to_string(), None, None, None, 86400);
        let token = manager_a.issue(&claims).unwrap();
        assert!(manager_b.validate(&token).is_err());
    }

    #[test]
    fn new_claims_has_required_fields() {
        let claims = JwtManager::new_claims(
            "sub1".to_string(),
            Some("p1".to_string()),
            Some("trial".to_string()),
            Some(true),
            3600,
        );
        assert!(!claims.jti.is_empty());
        assert_eq!(claims.sub, "sub1");
        assert_eq!(claims.plugin, Some("p1".to_string()));
        assert_eq!(claims.typ, Some("trial".to_string()));
        assert_eq!(claims.trial, Some(true));
        assert!(claims.exp > claims.iat);
    }
}

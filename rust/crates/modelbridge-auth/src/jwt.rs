//! JWT token management for ModelBridge authentication.
//!
//! Ported from Python `modelbridge.auth.jwt`.

use chrono::{Duration, Utc};
use jsonwebtoken::{Algorithm, DecodingKey, EncodingKey, Header, Validation, decode, encode};
use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use thiserror::Error;

/// Result type for JWT operations.
pub type JwtResult<T> = Result<T, JwtError>;

/// JWT error type.
#[derive(Debug, Error)]
pub enum JwtError {
    #[error("token creation failed: {0}")]
    Creation(String),
    #[error("token validation failed: {0}")]
    Validation(String),
    #[error("invalid token")]
    InvalidToken,
    #[error("token expired")]
    TokenExpired,
}

/// Claims embedded in a JWT token.
#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct Claims {
    pub sub: String,
    pub exp: i64,
    pub iat: i64,
    pub scopes: HashSet<String>,
    pub roles: HashSet<String>,
    pub tenant_id: Option<String>,
}

impl Claims {
    /// Create new claims for a subject with an expiration duration.
    pub fn new(
        subject: &str,
        expires_in: Duration,
        scopes: HashSet<String>,
        roles: HashSet<String>,
        tenant_id: Option<String>,
    ) -> Self {
        let now = Utc::now();
        let exp = (now + expires_in).timestamp();
        Self {
            sub: subject.to_string(),
            exp,
            iat: now.timestamp(),
            scopes,
            roles,
            tenant_id,
        }
    }
}

/// JWT manager for creating and validating tokens.
pub struct JwtManager {
    encoding_key: EncodingKey,
    decoding_key: DecodingKey,
}

impl JwtManager {
    /// Create a new JWT manager with the given secret.
    pub fn new(secret: &str) -> Self {
        Self {
            encoding_key: EncodingKey::from_secret(secret.as_bytes()),
            decoding_key: DecodingKey::from_secret(secret.as_bytes()),
        }
    }

    /// Create a JWT token for the given subject.
    ///
    /// # Errors
    /// Returns ``JwtError::Creation`` if token encoding fails.
    pub fn create_token(
        &self,
        subject: &str,
        expires_in: Duration,
        scopes: HashSet<String>,
        roles: HashSet<String>,
        tenant_id: Option<String>,
    ) -> JwtResult<String> {
        let claims = Claims::new(subject, expires_in, scopes, roles, tenant_id);
        encode(&Header::new(Algorithm::HS256), &claims, &self.encoding_key)
            .map_err(|e| JwtError::Creation(e.to_string()))
    }

    /// Validate a JWT token and return its claims.
    ///
    /// # Errors
    /// Returns ``JwtError::Validation`` if token validation fails.
    pub fn validate_token(&self, token: &str) -> JwtResult<Claims> {
        let mut validation = Validation::new(Algorithm::HS256);
        validation.validate_exp = true;
        decode::<Claims>(token, &self.decoding_key, &validation)
            .map(|data| data.claims)
            .map_err(|e| {
                if *e.kind() == jsonwebtoken::errors::ErrorKind::ExpiredSignature {
                    JwtError::TokenExpired
                } else {
                    JwtError::Validation(e.to_string())
                }
            })
    }

    /// Check if the claims have a given scope.
    pub fn claims_has_scope(claims: &Claims, scope: &str) -> bool {
        claims.scopes.contains(scope)
    }

    /// Check if the claims have a given role.
    pub fn claims_has_role(claims: &Claims, role: &str) -> bool {
        claims.roles.contains(role)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashSet;

    #[test]
    fn jwt_create_and_validate() {
        let manager = JwtManager::new("test-secret");
        let mut scopes = HashSet::new();
        scopes.insert("read".to_string());
        let mut roles = HashSet::new();
        roles.insert("user".to_string());

        let token = manager
            .create_token(
                "user-1",
                Duration::hours(1),
                scopes,
                roles,
                Some("tenant-1".to_string()),
            )
            .unwrap();

        let claims = manager.validate_token(&token).unwrap();
        assert_eq!(claims.sub, "user-1");
        assert!(claims.scopes.contains("read"));
        assert!(claims.roles.contains("user"));
        assert_eq!(claims.tenant_id, Some("tenant-1".to_string()));
    }

    #[test]
    fn jwt_invalid_token() {
        let manager = JwtManager::new("test-secret");
        let result = manager.validate_token("invalid.token.string");
        assert!(result.is_err());
    }

    #[test]
    fn jwt_wrong_secret() {
        let manager1 = JwtManager::new("secret-1");
        let manager2 = JwtManager::new("secret-2");

        let token = manager1
            .create_token(
                "user-1",
                Duration::hours(1),
                HashSet::new(),
                HashSet::new(),
                None,
            )
            .unwrap();

        let result = manager2.validate_token(&token);
        assert!(result.is_err());
    }

    #[test]
    fn jwt_claims_scope_check() {
        let mut scopes = HashSet::new();
        scopes.insert("read".to_string());
        let claims = Claims {
            sub: "user-1".to_string(),
            exp: Utc::now().timestamp() + 3600,
            iat: Utc::now().timestamp(),
            scopes,
            roles: HashSet::new(),
            tenant_id: None,
        };
        assert!(JwtManager::claims_has_scope(&claims, "read"));
        assert!(!JwtManager::claims_has_scope(&claims, "write"));
    }
}

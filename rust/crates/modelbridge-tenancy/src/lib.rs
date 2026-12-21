//! Tenant middleware and context for ModelBridge.
//!
//! Ported from Python `modelbridge.tenancy`.

use modelbridge_common::{ModelBridgeError, errors::ErrorKind};
use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use uuid::Uuid;

/// Result type for tenancy operations.
pub type TenantResult<T> = Result<T, ModelBridgeError>;

/// Tenant context extracted from request headers.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct TenantContext {
    pub tenant_id: String,
    pub principal_id: String,
    pub scopes: HashSet<String>,
    pub roles: HashSet<String>,
}

impl TenantContext {
    /// Create a new tenant context.
    pub fn new(tenant_id: &str, principal_id: &str) -> Self {
        Self {
            tenant_id: tenant_id.to_string(),
            principal_id: principal_id.to_string(),
            scopes: HashSet::new(),
            roles: HashSet::new(),
        }
    }

    /// Add a scope to the context.
    pub fn with_scope(mut self, scope: &str) -> Self {
        self.scopes.insert(scope.to_string());
        self
    }

    /// Add a role to the context.
    pub fn with_role(mut self, role: &str) -> Self {
        self.roles.insert(role.to_string());
        self
    }

    /// Check if the context has a given scope.
    pub fn has_scope(&self, scope: &str) -> bool {
        self.scopes.contains(scope)
    }

    /// Check if the context has a given role.
    pub fn has_role(&self, role: &str) -> bool {
        self.roles.contains(role)
    }
}

/// Middleware for extracting tenant context from requests.
pub struct TenantMiddleware;

impl TenantMiddleware {
    /// Create a new tenant middleware.
    pub fn new() -> Self {
        Self
    }

    /// Extract tenant context from headers.
    ///
    /// Looks for ``X-Tenant-ID`` (case-insensitive) header.
    ///
    /// # Errors
    /// Returns ``ModelBridgeError`` if the tenant ID header is missing.
    pub fn extract(&self, headers: &[(&str, &str)]) -> TenantResult<TenantContext> {
        let tenant_id = headers
            .iter()
            .find(|(k, _)| k.eq_ignore_ascii_case("x-tenant-id"))
            .map(|(_, v)| v.to_string())
            .ok_or_else(|| {
                ModelBridgeError::new(
                    ErrorKind::Authentication,
                    "missing tenant id header".to_string(),
                )
            })?;

        let principal_id = headers
            .iter()
            .find(|(k, _)| k.eq_ignore_ascii_case("x-principal-id"))
            .map(|(_, v)| v.to_string())
            .unwrap_or_else(|| Uuid::new_v4().to_string());

        Ok(TenantContext::new(&tenant_id, &principal_id))
    }

    /// Validate that the tenant context is authorized for an operation.
    pub fn validate(&self, ctx: &TenantContext, required_scope: &str) -> TenantResult<()> {
        if !ctx.has_scope(required_scope) {
            return Err(ModelBridgeError::new(
                ErrorKind::Authorization,
                format!(
                    "tenant {} lacks required scope: {}",
                    ctx.tenant_id, required_scope
                ),
            ));
        }
        Ok(())
    }
}

impl Default for TenantMiddleware {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tenant_context_creation() {
        let ctx = TenantContext::new("tenant-1", "principal-1")
            .with_scope("read")
            .with_role("admin");
        assert_eq!(ctx.tenant_id, "tenant-1");
        assert_eq!(ctx.principal_id, "principal-1");
        assert!(ctx.has_scope("read"));
        assert!(!ctx.has_scope("write"));
        assert!(ctx.has_role("admin"));
    }

    #[test]
    fn middleware_extract_with_header() {
        let middleware = TenantMiddleware::new();
        let headers = [
            ("x-tenant-id", "tenant-1"),
            ("x-principal-id", "principal-1"),
        ];
        let ctx = middleware.extract(&headers).unwrap();
        assert_eq!(ctx.tenant_id, "tenant-1");
        assert_eq!(ctx.principal_id, "principal-1");
    }

    #[test]
    fn middleware_extract_case_insensitive() {
        let middleware = TenantMiddleware::new();
        let headers = [("X-Tenant-ID", "tenant-1")];
        let ctx = middleware.extract(&headers).unwrap();
        assert_eq!(ctx.tenant_id, "tenant-1");
    }

    #[test]
    fn middleware_extract_missing_header() {
        let middleware = TenantMiddleware::new();
        let headers = [("x-other", "value")];
        let result = middleware.extract(&headers);
        assert!(result.is_err());
    }

    #[test]
    fn middleware_validate_scope() {
        let middleware = TenantMiddleware::new();
        let ctx = TenantContext::new("tenant-1", "principal-1").with_scope("read");
        assert!(middleware.validate(&ctx, "read").is_ok());
        assert!(middleware.validate(&ctx, "write").is_err());
    }

    #[test]
    fn middleware_default() {
        let _: TenantMiddleware = Default::default();
    }
}

# ModelBridge Security Parity

**Date:** 2026-12-17  
**Status:** Draft — Phase 0  
**Reference:** Python security implementation at `src/modelbridge/`

## Security Requirements Preserved from Python Implementation

### Authentication Security

| Requirement | Python Implementation | Rust Target | Status |
|---|---|---|---|
| Token hashes stored (not plaintext) | SHA-256 in `password_resets` / `email_verifications` collections | Same in Rust auth crate | Pending |
| Single-use tokens | Consumed on verify/reset | Same | Pending |
| 24h token expiry | Enforced in service layer | Same | Pending |
| Constant-time comparison | `hmac.compare_digest` | `hmac` crate constant-time | Pending |
| Session persistence | `sessions` collection keyed by `jti` | Same | Pending |
| Session revocation | Revoke all sessions on password change | Same | Pending |
| Token rotation | Refresh rotates and revokes old token | Same | Pending |
| TOTP replay protection | Persistent `TOTPState` with lock | Same | Pending |
| mTLS fail-closed | No bearer fallback when required | Same | Pending |
| Loopback+proxy hardening | Rejects forwarded requests claiming local | Same | Pending |
| OIDC state single-use + expiry | `_state_tenant_map` with TTL | Same | Pending |
| WebAuthn pending pruning | Lock-protected, bounded | Same | Pending |

### Authorization Security

| Requirement | Python Implementation | Rust Target | Status |
|---|---|---|---|
| Default deny | `_check_endpoint_authorization` treats ASK/DENY as rejected | Same | Pending |
| ASK treated as denied | Permission.ASK → not authorized | Same | Pending |
| Principal scope validation | `required_scopes.issubset(principal.scopes)` | Same | Pending |
| Business-level authorization | `business.py` agent/business checks | Same | Pending |
| Project-level authorization | Project ownership checks | Same | Pending |
| Agent-level authorization | Agent ownership + project membership | Same | Pending |
| Connector-level authorization | Connector invoke requires auth + scope | Same | Pending |
| No connector executes before auth | Gateway checks auth before handler | Same | Pending |

### Credential Security

| Requirement | Python Implementation | Rust Target | Status |
|---|---|---|---|
| No plaintext secrets in logs | Redaction layer on all log/exception/serialization | Same | Pending |
| No plaintext secrets in API responses | Credentials never returned in responses | Same | Pending |
| No plaintext credentials persisted | Credential refs only; values in OS keyring | Same | Pending |
| Fail closed when keyring unavailable | Error if secure storage required but unavailable | Same | Pending |
| Business credential isolation | Agent/business scoped credential access | Same | Pending |
| Agent credential isolation | Agent-level credential scoping | Same | Pending |

### Tenant Isolation

| Requirement | Python Implementation | Rust Target | Status |
|---|---|---|---|
| Case-insensitive header lookup | `_header_value()` case-insensitive | Same | Pending |
| Tenant membership validation | `validate_tenant_membership()` | Same | Pending |
| Tenant context cleanup | `TenantContext.clear()` at all return points | Same | Pending |
| No cross-tenant leakage | Thread-local, request-scoped | Same | Pending |
| Suspended tenant rejected | Status check on resolve | Same | Pending |
| Default tenant for local dev | Default tenant fallback | Same | Pending |

### Marketplace/Billing Security

| Requirement | Python Implementation | Rust Target | Status |
|---|---|---|---|
| JWT validation (not just Bearer prefix) | `_require_auth` decodes JWT | Same | Pending |
| Purchase requires auth | `/purchase` checks Authorization header | Same | Pending |
| License bound to authenticated caller | License `user_id` = JWT `sub` | Same | Pending |
| Download requires valid license | `download_plugin` verifies license | Same | Pending |
| Plugin mismatch rejected | `verify_license_key` checks plugin_name | Same | Pending |
| Revoked license rejected | `entry.revoked` check | Same | Pending |

## Security Tests to Port

| Test File | Coverage | Rust Target |
|---|---|---|
| `tests/unit/test_auth_hardening.py` | mTLS CN parsing, loopback hardening, TOTP replay | `modelbridge-auth` |
| `tests/unit/test_permissions.py` | Authorization engine ALLOW/ASK/DENY, scopes | `modelbridge-permissions` |
| `tests/unit/test_tenant_isolation.py` | Tenant resolution, membership, context cleanup | `modelbridge-tenancy` |
| `tests/marketplace/test_api.py` | Purchase auth, license binding, download auth | `modelbridge-billing` |
| `tests/marketplace/test_billing.py` | Customer/subscription/invoice auth | `modelbridge-billing` |

## Security Parity Verification Checklist

- [ ] Rust `Principal` has same fields as Python (id, source, scopes, roles, totp_verified, metadata)
- [ ] Rust `authenticate()` returns same Principal sources (loopback, remote, mtls, oidc, webauthn)
- [ ] Rust scopes match Python: loopback={read,write,execute,credential}, remote={read}, mtls={read,write}
- [ ] Rust `_check_endpoint_authorization` rejects Permission.ASK (fail-closed)
- [ ] Rust tenant resolution is case-insensitive for headers
- [ ] Rust `TenantContext` is cleared at all early return points
- [ ] Rust billing `_require_auth` validates JWT (not just Bearer prefix)
- [ ] Rust purchase binds license to JWT `sub`, not request body email
- [ ] No plaintext secrets in Rust logs or API responses
- [ ] Constant-time comparisons for all token/hash checks
- [ ] Token revocation state persisted and checked

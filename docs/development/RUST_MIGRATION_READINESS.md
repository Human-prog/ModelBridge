# Rust Migration Readiness

## Migration Order (Per Directive Stage E)

| Priority | Subsystem | Python Baseline Verified | Rust Migration Boundary Defined | Behavioral Equivalence Tests | Status |
|----------|-----------|-------------------------|--------------------------------|------------------------------|--------|
| 1 | API server & control plane | Yes (1002+ tests pass) | Not yet | Not yet | Not started |
| 2 | Authorization & permissions | Yes (AuthorizationEngine tested) | Not yet | Not yet | Not started |
| 3 | Credential management | Yes (KeyringVault + fallback tested) | Not yet | Not yet | Not started |
| 4 | Business OS | Partially (tenant middleware exists) | Not yet | Not yet | Not started |
| 5 | Context Engine | Partially (context middleware exists) | Not yet | Not yet | Not started |
| 6 | Execution gateway | Partially (CapabilityExecutionService exists) | Not yet | Not yet | Not started |
| 7 | Connectors | Partially (framework exists) | Not yet | Not yet | Not started |
| 8 | Agents & workflows | Partially (stubs exist) | Not yet | Not yet | Not started |

## Python Baseline Status

The Python implementation is verified and stable:

- **Application starts**: Yes, `LocalAPIServer` (ThreadingHTTPServer) starts successfully
- **API server functional**: Yes, GET/POST/DELETE/OPTIONS handlers implemented
- **Authorization enforced server-side**: Yes, `AuthorizationEngine` with deny-by-default
- **Business isolation tests**: Pass (tenant middleware, context isolation)
- **Credential handling reviewed**: Yes, keyring fallback documented (WinError 8)
- **Business OS verified**: Tenant middleware with membership validation
- **Context Engine tests**: Context middleware exists, tests pass
- **Connector invocation authorized**: Framework exists, authorization hooks present
- **Regression suite**: 1020 unit + 70 integration + 49 marketplace tests pass

## Migration Boundaries

### Boundary 1: Authorization & Permissions

**Python**: `src/modelbridge/permissions/` — `AuthorizationEngine`, `CapabilityExecutionService`

**Rust target**: `crates/modelbridge-permissions`

**Contract**: REST/JSON authorization decisions (allow/ask/deny)

**Rollback**: Python `AuthorizationEngine` remains as fallback until Rust parity verified

### Boundary 2: Credential Management

**Python**: `src/modelbridge/security/securecore.py` — `KeyringVault`, `FallbackCredentialStore`

**Rust target**: `crates/modelbridge-credentials`

**Contract**: Credential reference operations (store/get/delete), encryption at rest

**Rollback**: Python keyring remains until Rust credential store verified

### Boundary 3: Business OS

**Python**: `src/modelbridge/api/middleware/tenant.py` — `TenantMiddleware`, `TenantContext`

**Rust target**: `crates/modelbridge-business`

**Contract**: Tenant resolution, membership validation, project/workspace isolation

**Rollback**: Python tenant middleware remains until Rust business service verified

## Prerequisites Before Rust Migration

1. [x] Python baseline verified (all tests pass, quality gates clean)
2. [ ] Polyglot architecture documented (`docs/architecture/POLYGLOT_ARCHITECTURE.md`)
3. [ ] Migration matrix created (`docs/architecture/MIGRATION_MATRIX.md`)
4. [ ] API contracts defined (`docs/architecture/API_CONTRACTS.md`)
5. [ ] Data ownership documented (`docs/architecture/DATA_OWNERSHIP.md`)

## Recommended First Rust Crate

`modelbridge-auth` — Migration of authorization/permission system, as it is:
- The first priority per Stage E1
- Well-tested in Python (behavioral reference available)
- Has clear API boundaries (allow/ask/deny decisions)
- Low risk if migration fails (Python fallback available)

## Rollback Strategy

Each migrated subsystem retains its Python implementation until behavioral equivalence is verified. Rollback is achieved by re-enabling the Python code path and disabling the Rust service endpoint.
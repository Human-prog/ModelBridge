# ModelBridge Architecture Decisions

Important architectural decisions and their rationale.

## ADR-001: Connector Protocol over Base Class

**Date**: 2024-XX-XX (baseline)
**Status**: Accepted

### Decision
Use a `@runtime_checkable Protocol` (`ConnectorAdapter`) instead of an abstract base class for connectors.

### Rationale
- **Structural typing**: Connectors can be any class implementing the required methods, no inheritance required
- **Flexibility**: Third-party connectors don't need to depend on ModelBridge base classes
- **Duck typing**: Pythonic approach, aligns with `typing.Protocol` design
- **Testing**: Easy to create mock connectors for testing without inheritance chains

### Consequences
- All 37 connectors implement the protocol structurally
- No shared base class means some boilerplate repetition (each connector implements discover/health_check/invoke/shutdown)
- Type checking via `isinstance(connector, ConnectorAdapter)` works at runtime

### Alternatives Considered
- Abstract base class with shared implementation — rejected for flexibility reasons
- Mixin classes — rejected as over-engineering

---

## ADR-002: Credential Reference Architecture

**Date**: 2024-XX-XX (baseline)
**Status**: Accepted

### Decision
Never store raw credentials. Use opaque reference IDs (`credential_ref`) that map to OS-native vault entries (Windows Credential Locker, macOS Keychain, Linux Secret Service) via `keyring` library.

### Rationale
- **Security**: Raw secrets never in memory longer than necessary, never in logs, never on disk
- **Platform native**: Leverages OS credential managers designed for this purpose
- **Auditability**: Every credential operation logged with reference ID only
- **Revocation**: Delete from vault by reference ID

### Implementation Layers
1. **KeyringVault** (securecore.py): Low-level keyring backend with functional probe
2. **CredentialManager** (credentials.py): High-level store/get/rotate/delete with audit, production_mode
3. **CredentialBroker** (credential_broker.py): Policy-based access, TTL, one-time use

### Consequences
- Requires functional OS keyring (fails in headless Windows VMs without Credential Locker)
- `FallbackCredentialStore` for development (in-memory, secrets lost on exit, `get` consumes secret)
- `production_mode=True` refuses fallback — hard requirement for OS vault

---

## ADR-003: Default-Deny Authorization

**Date**: 2024-XX-XX (baseline)
**Status**: Accepted

### Decision
All authorization decisions default to DENY. Explicit ALLOW required for access.

### Implementation
- `agent_business_permissions` and `agent_project_permissions` are empty sets by default → no access
- `AuthorizationEngine.check_authorization()`: READ → ALLOW, all other scopes (WRITE, ADMIN, CREDENTIAL, NETWORK, EXECUTE) → ASK
- `AuthorizationEngine.authorize()`: raises `PermissionError` for DENY/ASK (fail closed)
- `CapabilityExecutionService._validate_context()`: validates project exists, agent belongs, checks business/project permissions

### Rationale
- Security-first posture
- Explicit permission grants are auditable
- Prevents accidental privilege escalation

### Consequences
- More configuration required for new agents/businesses
- `switch_organization()` clears context before setting new (no stale context leakage)

---

## ADR-004: CapabilityExecutionService as Central Gateway

**Date**: 2024-XX-XX (baseline)
**Status**: Accepted

### Decision
All capability execution flows through `CapabilityExecutionService.execute_capability()` which performs:
1. Identity validation (actor required, never from request body)
2. Context validation (project/agent existence + business permissions)
3. Permission authorization (AuthorizationEngine)
4. Capability resolution (CapabilityCatalog)
5. Disabled integration guard
6. Input validation (against capability.input_schema)
7. Handler invocation
8. Audit logging (redacted values)

### Rationale
- Single choke point for all execution
- Consistent authorization for API calls, workflows, agent actions
- Audit trail for every execution
- Handler registry allows pluggable execution backends

### Consequences
- API server (`api/server.py`) should delegate to this service, not reimplement authorization
- Currently `api/server.py` is broken (29 lines) and must be restored

---

## ADR-005: Two Parallel Billing Systems (Not Yet Reconciled)

**Date**: 2024-XX-XX (baseline)
**Status**: Documented, Pending Decision

### Systems
1. **billing/charging.py** (`ChargingSystem`): Stripe-shaped field names, mocked Stripe requests, 37 unit tests
2. **plugins/marketplace/billing.py**: JSON file store, plan catalog, FastAPI routes, atomic writes
3. **plugins/marketplace/api.py**: FastAPI app with conditional Stripe import for checkout/webhooks

### Decision
**Do not merge or rewrite until responsibilities are understood.** Both systems serve different purposes:
- `charging.py` appears to be for internal usage metering/charging
- `marketplace/billing.py` appears to be for plugin marketplace subscriptions
- `marketplace/api.py` handles actual Stripe integration (conditionally)

### Next Steps
- Audit ownership: customers, subscriptions, usage, entitlements, invoices, Stripe interaction
- Produce architecture recommendation
- Keep live payment functionality disabled

---

## ADR-006: Lazy Connector Loading (Deferred)

**Date**: 2026-12-17
**Status**: Proposed

### Current State
`integrations/__init__.py` eagerly imports all 37 connector classes at module load. This causes:
- Startup latency (all connectors instantiated)
- Memory bloat for local-first tool
- Import-time side effects

### Proposed Solution
Move `_CONNECTOR_CLASSES` and `connector_for()` to a lazily-loaded module. Keep `__init__.py` exporting only registry functions (`build_tier*_registry`, `get_connector_registry`).

### Decision Criteria
- Measure startup impact first
- Verify no production code does `from modelbridge.integrations import SomeConnector` directly
- Preserve all public APIs

---

## ADR-007: Business Module Stubs

**Date**: 2026-12-17
**Status**: Identified

### Issue
Three functions in `business.py` are stubs returning `None`:
- `get_active_business()`
- `get_active_project()`
- `get_active_organization()`

All are exported in `__all__` but have zero callers.

### Options
1. **Implement**: Return module-level state (requires store lookup since state holds IDs, not objects)
2. **Deprecate**: Add warning, keep returning None
3. **Remove from `__all__`**: Safe since no callers

### Recommendation
Implement by looking up from module state. Add tests.

---

## ADR-008: GitHub Connector Write Capabilities

**Date**: 2026-12-17
**Status**: Implemented (commit d85ff8f)

### Decision
Add write capabilities to GitHub connector: `issues.create`, `pulls.create`, and `pulls.list` (read).

### Implementation Details
- Extended `_fetch` signature: `(url, headers, method=None, body=None)` to support POST
- Added `github:write` permission scope
- Updated `ConnectorCapability` declarations with appropriate READ/WRITE scopes
- Fixed `_auth_headers()` to resolve token from credential manager when not provided
- Wrapped `invoke()` in try/except to catch `ConnectorUnreachableError`

### Testing
- 30 unit tests (all mocked, all pass)
- No live integration tests yet

---

## ADR-009: API Server Recovery Strategy

**Date**: 2026-12-17
**Status**: Planned

### Current State
`src/modelbridge/api/server.py` reduced from ~3,950 lines to 29 lines (broken).

### Strategy
Restore as thin API layer that:
1. Delegates to `CapabilityExecutionService` (already implements full auth path)
2. Uses `AuthorizationEngine` for permission checks
3. Removes hardcoded GitHub capability→scope mappings (violation of no provider-specific hardcoding)
4. Provides FastAPI routes for connector invocation

### Reference Implementation
`gateway.py` `CapabilityExecutionService.execute_capability()` is the working reference.

---

## ADR-010: Dependency Declaration Cleanup

**Date**: 2026-12-17
**Status**: Planned

### Issues
| Package | Status | Used By | Action |
|---------|--------|---------|--------|
| aegisforge | Used, undeclared | 6 files | Add to core deps (verify PyPI name) |
| jwcrypto | Declared, unused | 0 files | Remove from auth group |
| psutil | Used, optional, undeclared | 3 files | Add to monitoring optional |
| opentelemetry | Used, optional, undeclared | 1 file | Add to tracing optional |
| win32cred | Used, Windows, undeclared | 1 file | Add to Windows optional |
| yaml | Used, optional, undeclared | 1 file | Add to config optional |

### Decision
Clean up pyproject.toml to accurately reflect actual dependencies.

---

**Last Updated**: 2026-12-17
**Next Review**: After Phase 2 (API Server Recovery) completion
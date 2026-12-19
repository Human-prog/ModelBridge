# API Server Recovery and Centralized Authorization Investigation
## Stage B.1 Report

**Date**: 2026-12-16  
**Repository**: C:/Users/Arega/Desktop/Projects/01 - High Priority Projects/Modelbridge  
**Status**: INVESTIGATION COMPLETE — Read-only analysis, no modifications made  

---

## 1. CURRENT STATE

### Git State
- **Branch**: `main` (only branch)
- **HEAD Commit**: `7d4e1cc` — "Fix CI failures: mypy strict errors, ruff RUF012, trailing whitespace"
- **Working Tree Status**: 2 modified files (unstaged)
  - `src/modelbridge/integrations/__init__.py` (+3 lines)
  - `src/modelbridge/dashboard/__init__.py` (+173 lines, CSS/theme only)
- **No staged changes**
- **server.py is NOT modified** — matches HEAD exactly

### File Sizes and Line Counts

| File | Working Tree | HEAD | Delta |
|------|-------------|------|-------|
| `src/modelbridge/api/server.py` | 3,913 lines (171 KB) | 3,913 lines | **0** |
| `src/modelbridge/integrations/__init__.py` | 686 lines | 683 lines | +3 |
| `src/modelbridge/dashboard/__init__.py` | 1,808 lines | 1,635 lines | +173 |

**Key Finding**: The `server.py` file is **not corrupted** — it matches HEAD at 3,913 lines. The previous audit report claiming a "29-line stub" was incorrect or based on a different state. The current implementation is complete and functional.

---

## 2. ORIGINAL API SERVER STRUCTURE (HEAD)

### `src/modelbridge/api/server.py` — Complete Architecture

#### Core Classes
1. **`LocalAPIServer`** (lines ~430–2800) — Business logic layer
   - Connector registry management (`_connector_registry`)
   - Capability gateway (`capability_gateway`)
   - Services layer (`services`)
   - Authorization engine (`_authorization_engine`)

2. **`_APIRequestHandler`** (lines ~2600–3900) — HTTP layer
   - Request authentication (`authenticate`)
   - Rate limiting (`_check_rate_limit`)
   - **Centralized authorization** (`_check_endpoint_authorization`)
   - Request signature verification
   - Route dispatch to `LocalAPIServer` methods

#### Connector-Related Methods in `LocalAPIServer`

| Method | Lines | Purpose |
|--------|-------|---------|
| `connector_health(connector_id)` | 2307–2315 | Returns health status from registry |
| `invoke_connector(connector_id, data)` | 2317–2329 | Delegates to connector adapter |
| `list_connectors()` | 2275–2290 | Lists all registered connectors |
| `register_connector(adapter)` | 2292–2299 | Registers external connector |

**Critical**: Both `connector_health` and `invoke_connector` are **thin wrappers** — they perform NO authorization. They trust the HTTP layer has already validated the request.

#### HTTP Endpoints for Connectors (in `_APIRequestHandler.do_POST` / `do_DELETE`)

| Path Pattern | Handler | Auth Action | Required Scope |
|--------------|---------|-------------|----------------|
| `/api/connectors` (GET) | `list_connectors` | `api.read` | `READ` |
| `/api/connectors` (POST) | `register_connector` | `api.write` | `WRITE` |
| `/api/connectors/<id>/health` | `connector_health` | `api.write` | `WRITE` |
| `/api/connectors/<id>/invoke` | `invoke_connector` | `api.write` | `WRITE` |

#### Authorization Flow (Centralized at HTTP Layer)

```
Request → _get_auth_headers() → authenticate() → Principal
    → _check_rate_limit(principal)
    → _check_endpoint_authorization(path, principal)
        → _path_to_authz(path) → (action, scopes)
        → AuthorizationEngine.check_authorization(request)
            → Permission.ALLOW/DENY
    → _verify_request_signature() (if enabled)
    → Route to LocalAPIServer method
```

#### `_path_to_authz` Mapping (lines 2708–2727)
```python
if path.startswith("/api/connectors/"):
    return "api.write", {Scope.WRITE}
```

All `/api/connectors/*` paths map to `api.write` + `Scope.WRITE`.

#### AuthorizationEngine Policies (lines 463–469)
```python
register_policy("api.read",   Permission.ALLOW, {Scope.READ})
register_policy("api.write",  Permission.ALLOW, {Scope.WRITE})
register_policy("api.admin",  Permission.DENY,  {Scope.ADMIN})
register_policy("api.credential", Permission.DENY, {Scope.CREDENTIAL})
register_policy("api.execute", Permission.ALLOW, {Scope.EXECUTE})
```

---

## 3. CENTRALIZED AUTHORIZATION TRACE

### Complete Request Flow

```
1. HTTP Request Received
   └─ _APIRequestHandler.do_POST/do_DELETE

2. Authentication (server.py:639–725)
   ├─ Loopback (127.0.0.1) → Principal(id="local", source="loopback")
   ├─ mTLS → Principal(id="mtls:<CN>", source="mtls")
   ├─ Token + TOTP → Principal(id="<principal_id>", source="remote", totp_verified)
   └─ Token only → Principal(id="<principal_id>", source="remote")

3. Rate Limiting (server.py:2637–2655)
   └─ TokenBucket per principal

4. Centralized Authorization (server.py:2685–2705)
   ├─ _path_to_authz(path) → (action, scopes)
   │   └─ /api/connectors/* → ("api.write", {Scope.WRITE})
   ├─ AuthorizationRequest(action, scopes, caller="api", context)
   └─ AuthorizationEngine.check_authorization(request)
       ├─ Exact policy match → check scopes
       ├─ Wildcard prefix match → check scopes
       └─ Default → DENY

5. Request Signature Verification (if enabled)
   └─ HMAC verification

6. Business Logic Dispatch
   ├─ connector_health(connector_id) → ConnectorRegistry.health()
   ├─ invoke_connector(connector_id, data) → ConnectorRegistry.get().invoke()
   └─ execute_capability(...) → CapabilityGateway.execute_capability()
```

### Connector Resolution Path

```
invoke_connector(connector_id, data)
    │
    ├─ ConnectorRegistry.get(connector_id) → ConnectorAdapter
    │       └─ adapter.descriptor() → ConnectorDescriptor
    │            └─ capabilities: list[ConnectorCapability]
    │                 └─ each has: scopes: set[Scope]
    │
    ├─ adapter.invoke(capability, input_data)
    │       └─ ConnectorAdapter.invoke() (abstract)
    │            └─ GitHubConnector/RESTConnector/etc.
    │
    └─ Returns ConnectorCallResult
```

### Capability Permission Declaration

**Contract** (`contracts/connector_v1.py:88–91`):
```python
scopes: set[Scope] = Field(
    default_factory=set,
    description="Authorization scopes required to invoke this capability."
)
```

**GitHub Integration Descriptor** (`integrations/__init__.py:95–115`):
```python
capabilities=[
    "github.repos.list",
    "github.repos.get",
    "github.issues.list",
    "github.pulls.list",        # ← Added in working tree
    "github.issues.create",     # ← Added in working tree
    "github.pulls.create",      # ← Added in working tree
],
permissions=["integrations:read", "github:read", "github:write"],  # ← "github:write" added
```

**GitHub Connector Implementation** (`integrations/github.py`):
- Only implements READ capabilities: `github.repos.list`, `github.repos.get`, `github.issues.list`
- Write capabilities declared in descriptor but NOT implemented in connector

### Execution Gateway Authorization

**CapabilityExecutionService** (`execution/gateway.py:67–475`):
- Reuses `AuthorizationEngine` from permissions module
- Validates project/agent ownership before execution
- Checks `AuthorizationRequest(action, scopes, caller, context)` against engine
- Audits all decisions via `AuditService.log`

---

## 4. CORRECT ARCHITECTURE ASSESSMENT

### Current Architecture (HEAD) ✓

| Layer | Responsibility | Implementation |
|-------|----------------|----------------|
| **HTTP** | Auth, rate limit, centralized authz, signature verify | `_APIRequestHandler` |
| **API** | Thin business wrappers, connector registry | `LocalAPIServer` |
| **Connector** | Capability execution, credential resolution | `ConnectorAdapter` subclasses |
| **Authorization** | Policy engine, scopes, default-deny | `AuthorizationEngine` |
| **Execution** | Project/agent validation, handler dispatch, audit | `CapabilityExecutionService` |

### Authorization Design Principles (Verified)

1. **Single authorization gate** — `_check_endpoint_authorization` called for ALL authenticated endpoints
2. **Default-deny** — `AuthorizationEngine` returns `DENY` for unknown actions
3. **Declarative policies** — Registered at server startup, not hardcoded
4. **Scope-based** — Permissions map to `Scope` enum (READ, WRITE, ADMIN, CREDENTIAL, EXECUTE)
5. **No bypass** — No path skips the centralized check
6. **Principal from auth context** — Never trusted from request body

### Where `invoke_connector` Belongs

**Current**: `LocalAPIServer.invoke_connector()` — API layer
**Correct**: **API layer** — It is a thin wrapper that:
- Resolves connector from registry
- Delegates to adapter
- Returns result

**NOT** in execution gateway — Connectors are external integrations, not built-in capabilities. The execution gateway handles `modelbridge.capability` capabilities (e.g., `agent:read`, `capability.execute`), not connector capabilities.

### Identified Issues (Non-Architectural)

| Issue | Severity | Location |
|-------|----------|----------|
| GitHub connector doesn't implement write capabilities declared in descriptor | MEDIUM | `integrations/github.py` |
| Connector capabilities' `scopes` field not populated in GitHub connector | MEDIUM | `integrations/github.py` |
| HTTP layer uses generic `api.write` for ALL connector ops (no per-capability granularity) | DESIGN | `server.py:_path_to_authz` |

---

## 5. AUTHORIZATION IMPLEMENTATION VERIFICATION

### Default-Deny Behavior ✓
- `AuthorizationEngine.check_authorization()` returns `DENY` for unregistered actions
- No implicit allow

### ALLOW/ASK/DENY Decisions ✓
- `Permission` enum: `ALLOW`, `DENY` (no `ASK` — that's a connector-level concept)
- Connector `permission.check` capability returns `allow/ask/deny` for agent actions

### Agent/Business/Project Isolation ✓
- `execute_capability()` validates agent ownership by principal
- `CapabilityExecutionService` verifies agent/project context
- `BusinessContext` and `ProjectContext` enforced

### Connector-Specific Permissions ⚠️ PARTIAL
- HTTP layer: Generic `api.write` for all connector endpoints
- Connector descriptor: Declares `permissions` list (e.g., `github:read`, `github:write`)
- **Gap**: No enforcement of connector-declared permissions at HTTP layer
- Capability `scopes` field exists in contract but not populated/checked

### Capability-Level Permissions ✓ (for built-in capabilities)
- `CapabilityExecutionService` checks `AuthorizationEngine` per capability
- Capability catalog declares required scopes

### Audit Logging ✓
- `_record_request()` logs all API calls
- `_audit_execution_attempt()` logs capability executions
- `AuditService.log()` records all authorization decisions

### Error Handling ✓
- `NotFoundError` → 404
- Auth failures → 401/403
- Validation errors → 400
- Internal errors → 500 (redacted)

### Unknown Capability Behavior ✓
- `ConnectorRegistry.get()` returns `None` → `NotFoundError` → 404
- `adapter.invoke(unknown)` → `ConnectorCallResult(ok=False, error="Unknown capability")`

### Missing Permission Declarations ⚠️
- GitHub connector capabilities missing `scopes` in implementation
- Descriptor declares permissions but they're not enforced

---

## 6. RECOVERY PLAN

**Status**: NO RECOVERY NEEDED — `server.py` matches HEAD and is functional.

However, the following **enhancements** are recommended to strengthen authorization:

### Files Requiring Modification

| File | Change Type | Priority |
|------|-------------|----------|
| `src/modelbridge/integrations/github.py` | Implement write capabilities; add `scopes` to capabilities | HIGH |
| `src/modelbridge/api/server.py` | Enhance `_path_to_authz` for per-capability scope checking | MEDIUM |
| `src/modelbridge/integration/connectors.py` | Add capability scope validation in `ConnectorAdapter.invoke()` | MEDIUM |

### Original Functionality to Preserve
- All existing `LocalAPIServer` methods
- Centralized `_check_endpoint_authorization` gate
- `AuthorizationEngine` policy registration at startup
- Audit logging (`_record_request`, `_audit_execution_attempt`)
- mTLS, token, TOTP authentication flows

### Current Functionality to Preserve
- Working tree additions to GitHub descriptor (3 write capabilities + `github:write` permission)
- Dashboard CSS changes (unrelated)

### Authorization Components to Reuse
- `AuthorizationEngine` — single source of truth
- `Scope` enum — READ, WRITE, ADMIN, CREDENTIAL, EXECUTE
- `AuthorizationRequest` — standardized auth context
- `CapabilityExecutionService` — execution-time authorization

### Required API Routes (Already Exist)
| Route | Method | Handler |
|-------|--------|---------|
| `/api/connectors` | GET | `list_connectors` |
| `/api/connectors` | POST | `register_connector` |
| `/api/connectors/<id>/health` | GET | `connector_health` |
| `/api/connectors/<id>/invoke` | POST | `invoke_connector` |

### Required Imports (Already Present)
```python
from modelbridge.auth import Principal
from modelbridge.integration.connectors import ConnectorRegistry, ConnectorAdapter
from modelbridge.contracts.connector_v1 import ConnectorDescriptor, ConnectorCapability, ConnectorCallResult, Scope
from modelbridge.permissions import AuthorizationEngine, Permission, AuthorizationRequest
```

### Compatibility Requirements
- Maintain existing Principal sources (loopback, mTLS, token, TOTP)
- Preserve `api.write` scope for backward compatibility
- Keep `ConnectorRegistry` interface stable

### Required Tests
| Test | Status |
|------|--------|
| Connector discovery via `/api/connectors` | EXISTING (`test_api.py`) |
| Connector health check | EXISTING (`test_native_connector.py`) |
| Connector invoke (read) | NEEDS TEST |
| Connector invoke (write) | NEEDS TEST (connector not implemented) |
| Missing `api.write` scope → 403 | EXISTING (auth tests) |
| Invalid connector ID → 404 | NEEDS TEST |
| Unknown capability → 400/404 | NEEDS TEST |

### Potential Regression Risks
1. Changing `_path_to_authz` to use capability-specific scopes could break existing clients expecting `api.write`
2. Adding scope validation in `ConnectorAdapter.invoke()` requires all connectors to declare scopes
3. GitHub connector write capabilities not implemented — will return "Unknown capability" errors

### Recommended Implementation Sequence
1. **Phase 1** — Add `scopes` to GitHub connector capabilities in `github.py`
2. **Phase 2** — Enhance `ConnectorAdapter.invoke()` to validate capability scopes against principal
3. **Phase 3** — Optionally enhance `_path_to_authz` for granular per-capability auth (breaking change)
4. **Phase 4** — Implement GitHub write capabilities in connector
5. **Phase 5** — Add comprehensive connector authorization tests

---

## 7. TEST PLAN

### Tests to Execute (Verification)

| Test | Command | Expected |
|------|---------|----------|
| Server imports | `python -c "from modelbridge.api.server import LocalAPIServer"` | Success |
| App initialization | `python -c "from modelbridge.api.server import LocalAPIServer; s=LocalAPIServer()"` | Success |
| Route registration | `python -c "from modelbridge.api.server import _APIRequestHandler; print([m for m in dir(_APIRequestHandler) if 'connector' in m.lower()])"` | Shows connector handlers |
| Connector discovery | `curl http://localhost:8765/api/connectors` | JSON list |
| Connector health | `curl http://localhost:8765/api/connectors/github-rest/health` | Health JSON |
| Connector invoke (read) | `curl -X POST .../api/connectors/github-rest/invoke -d '{"capability":"github.repos.list"}'` | Repo list |
| Connector invoke (write) | `curl -X POST .../api/connectors/github-rest/invoke -d '{"capability":"github.issues.create"}'` | 400/501 (not implemented) |
| Missing auth | `curl http://localhost:8765/api/connectors/github-rest/invoke` | 401 |
| Missing scope | `curl -H "Authorization: Bearer read-only-token" ...` | 403 |
| Cross-agent isolation | Execute capability with wrong agent | 403/Refused |
| Audit log entries | Check audit log after requests | Entries present |

### Current Test Status
- `tests/unit/test_api.py` — Tests API server initialization and basic routes
- `tests/integration/test_native_connector.py` — Tests native connector capabilities
- `tests/contract/test_connector_contract.py` — Tests connector contract models
- **Missing**: Integration tests for HTTP connector endpoints with auth

### Server Import Verification ✓
```bash
$ python -c "from modelbridge.api.server import LocalAPIServer; print('OK')"
OK
```

---

## 8. DELIVERABLE: PROPOSED RECOVERY PLAN SUMMARY

### Current State
- `server.py` is **NOT corrupted** — 3,913 lines, matches HEAD
- Centralized authorization is **correctly implemented** at HTTP layer
- Working tree has minor additions to GitHub integration descriptor

### Historical Comparison
- No corruption found in git history for `server.py`
- Recent commits (ac51b43, 7d4e1cc) fixed mypy/ruff issues, not structural changes

### Removed Functionality
- **None** — All functionality present in HEAD

### Current Authorization Architecture
- **Correct**: Single gate at `_APIRequestHandler._check_endpoint_authorization`
- **Correct**: Declarative policies in `AuthorizationEngine`
- **Correct**: Default-deny, scope-based, audited
- **Gap**: Connector capabilities' `scopes` not enforced at HTTP layer

### Identified Vulnerabilities
1. **Generic `api.write` for all connector ops** — No per-capability granularity
2. **GitHub connector missing `scopes` on capabilities** — Contract field unused
3. **Write capabilities declared but not implemented** — Descriptor/connector mismatch

### Proposed Recovery Architecture
**No structural recovery needed.** Recommended enhancements:
1. Populate `ConnectorCapability.scopes` in all connectors
2. Validate capability scopes in `ConnectorAdapter.invoke()`
3. Optionally: Map connector capabilities to specific scopes in `_path_to_authz` (breaking)

### File-by-File Implementation Plan

| File | Lines | Action |
|------|-------|--------|
| `integrations/github.py` | Capability list | Add `scopes={Scope.READ}` to read caps, `scopes={Scope.WRITE}` to write caps |
| `integration/connectors.py` | `invoke()` method | Add scope validation against principal's authorized scopes |
| `api/server.py` | `_path_to_authz` | Optional: Return capability-specific action for `/invoke` with capability in body |

### Required Regression Tests
- All existing API tests pass
- Connector invoke with read scope succeeds
- Connector invoke with write scope fails without WRITE scope
- Unknown capability returns proper error
- Audit logs capture authorization decisions

### Risks and Dependencies
- **Risk**: Changing auth granularity breaks existing clients
- **Dependency**: All connectors must declare capability scopes
- **Mitigation**: Phase changes, maintain `api.write` as fallback

---

## CONCLUSION

The API server (`src/modelbridge/api/server.py`) is **intact and correctly architected**. The centralized authorization model is properly implemented at the HTTP handler layer with a single authorization gate, default-deny policy engine, and comprehensive audit logging.

**No restoration or recovery is required.** The previous report of a "29-line stub" was inaccurate.

**Recommended next steps** are incremental enhancements to:
1. Populate capability `scopes` in connector implementations
2. Enforce capability-level scopes at execution time
3. Add integration tests for connector authorization

---

*Report generated by Stage B.1 Investigation. No files were modified during this analysis.*
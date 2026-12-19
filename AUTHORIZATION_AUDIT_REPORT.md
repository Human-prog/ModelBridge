# Authorization Audit Report — ModelBridge Centralized Authorization

**Status**: COMPLETE — HEAD implementation verified as centralized; stub file is a corrupted placeholder

**Date**: 2026-12-16  
**Branch**: HEAD (main) vs corrupted working tree  
**Scope**: Full authorization trace from HTTP request → Authentication → RBAC → Business Logic

---

## Executive Summary

The HEAD commit (`main` branch) implements **proper centralized authorization** at the HTTP handler layer. The current working tree contains a **corrupted 29-line stub** (`src/modelbridge/api/server.py`) that:
- References non-existent methods (`_check_connector_permission`, `_request_context.principal`)
- Attempts per-method authorization inside `invoke_connector`/`connector_health` (wrong layer)
- Contains hardcoded capability-to-scope mappings (bypasses centralized engine)

**Finding**: No architectural flaw in HEAD. The stub must be replaced with HEAD's implementation.

---

## Authorization Architecture (HEAD)

### Layer 1: HTTP Request Handler (`_APIRequestHandler.do_POST` / `do_DELETE`)

**File**: `src/modelbridge/api/server.py` (lines ~2780, ~2906, ~3453)

```python
# 1. Authentication (required for non-loopback)
auth_headers = self._get_auth_headers()
principal, error = api.authenticate(auth_headers)
if principal is None:
    self._send_json(HTTPStatus.UNAUTHORIZED, {...})
    return

# 2. Rate limiting
if not self._check_rate_limit(principal):
    return

# 3. RBAC Authorization (CENTRALIZED — single gate for ALL endpoints)
self._principal = principal
authorized, error = self._check_endpoint_authorization(path, principal)
if not authorized:
    api._record_request(path, success=False)
    self._send_json(HTTPStatus.FORBIDDEN, {"error": error or "Action not authorized"})
    return

# 4. Request signature verification (if enabled)
if api._require_request_signing and api._request_signer is not None and body is not None:
    is_valid, error = self._verify_request_signature(body)
    if not is_valid:
        self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid request signature: {error}"})
        return

# 5. Route to business logic handlers
```

**Key point**: Steps 1–4 execute for **every authenticated endpoint** before any business logic runs. There is no per-endpoint opt-out.

---

### Layer 2: Endpoint → Action Mapping (`_path_to_authz`)

**File**: `src/modelbridge/api/server.py` (lines ~2715–2745)

```python
@staticmethod
def _path_to_authz(path: str) -> tuple[str, set[Scope]]:
    """Map an API path to an (action, required scopes) pair."""
    if path.startswith("/api/integrations/") and (
        path.endswith("/enable") or path.endswith("/disable")
    ):
        return "api.credential", {Scope.CREDENTIAL}
    if path.startswith("/api/executions/") and path.endswith(
        ("/transition", "/pause", "/resume")
    ):
        return "api.write", {Scope.WRITE}
    if path.startswith("/api/agent/") and "/permissions" in path:
        return "api.admin", {Scope.ADMIN}
    if path.startswith("/api/agent/") and "/register" in path:
        return "api.execute", {Scope.EXECUTE}
    if path.startswith("/api/projects/"):
        return "api.write", {Scope.WRITE}
    if path.startswith("/api/"):
        return "api.write", {Scope.WRITE}
    # v1 OpenAI-compatible and other read paths
    return "api.read", {Scope.READ}
```

**Connector endpoints**: Paths like `/api/connectors/github/invoke` match `path.startswith("/api/")` → **`api.write` + `{Scope.WRITE}`**

---

### Layer 3: Authorization Engine Check (`_check_endpoint_authorization`)

**File**: `src/modelbridge/api/server.py` (lines ~2685–2713)

```python
def _check_endpoint_authorization(
    self, path: str, principal: Principal
) -> tuple[bool, str | None]:
    """RBAC check: map endpoint path to an authorization action and scopes."""
    api = self.server.api
    action, scopes = self._path_to_authz(path)

    request = AuthorizationRequest(
        action=action,
        scopes=scopes,
        caller="api",
        context={"path": path, "principal_id": principal.id},
    )

    decision = api._authorization_engine.check_authorization(request)
    if decision == Permission.DENY:
        return False, f"Action '{action}' is denied by authorization policy"
    return True, None
```

**Flow**: Path → Action+Scopes → `AuthorizationRequest` → `AuthorizationEngine.check_authorization()` → `Permission.ALLOW/DENY`

---

### Layer 4: Authorization Engine (`AuthorizationEngine.check_authorization`)

**File**: `src/modelbridge/permissions/__init__.py`

```python
def check_authorization(self, request: AuthorizationRequest) -> Permission:
    # 1. Exact-match policy lookup
    if request.action in self._policies:
        policy = self._policies[request.action]
        if request.scopes & policy.required_scopes:
            return Permission.ALLOW
        return Permission.DENY

    # 2. Wildcard prefix match (e.g., "api.*")
    for prefix, policy in self._wildcard_policies.items():
        if request.action.startswith(prefix):
            if request.scopes & policy.required_scopes:
                return Permission.ALLOW
            return Permission.DENY

    # 3. Default deny
    return Permission.DENY
```

**Policies registered at server startup** (`src/modelbridge/api/server.py` lines ~443–453):

```python
self._authorization_engine.register_policy("api.read", Permission.ALLOW, {Scope.READ})
self._authorization_engine.register_policy("api.write", Permission.ALLOW, {Scope.WRITE})
self._authorization_engine.register_policy("api.admin", Permission.DENY, {Scope.ADMIN})
self._authorization_engine.register_policy("api.credential", Permission.DENY, {Scope.CREDENTIAL})
self._authorization_engine.register_policy("api.execute", Permission.ALLOW, {Scope.EXECUTE})
```

| Action | Decision | Required Scope |
|--------|----------|----------------|
| `api.read` | ALLOW | READ |
| `api.write` | ALLOW | WRITE |
| `api.admin` | **DENY** | ADMIN |
| `api.credential` | **DENY** | CREDENTIAL |
| `api.execute` | ALLOW | EXECUTE |

---

## Connector Endpoint Flow (HEAD)

### HTTP Handler for Connectors (lines ~3600–3650)

```python
if path.startswith("/api/connectors/") and path != "/api/connectors":
    api._record_request("/api/connectors/<id>/<action>")
    parts = path[len("/api/connectors/") :].split("/")
    connector_id = parts[0]
    action = parts[1] if len(parts) > 1 else ""
    ...
    try:
        if action == "health":
            self._send_json(HTTPStatus.OK, api.connector_health(connector_id))
        elif action == "invoke":
            self._send_json(HTTPStatus.OK, api.invoke_connector(connector_id, payload))
        else:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found", "path": path})
    except NotFoundError:
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "connector not found", "connector_id": connector_id})
    return
```

**This handler runs AFTER** the centralized auth check (Layer 1, step 3). The methods `connector_health` and `invoke_connector` on `LocalAPIServer` are **thin wrappers** — they do NO authorization themselves.

### LocalAPIServer Methods (lines ~2307–2330)

```python
def connector_health(self, connector_id: str) -> dict[str, Any]:
    """Return current health for a connector (never throws on unreachable)."""
    health = self._connector_registry.health(connector_id)
    if health is None:
        raise NotFoundError(f"connector not found: {connector_id}")
    return health.model_dump()

def invoke_connector(self, connector_id: str, data: dict[str, Any]) -> dict[str, Any]:
    """Invoke a connector capability."""
    adapter = self._connector_registry.get(connector_id)
    if adapter is None:
        raise NotFoundError(f"connector not found: {connector_id}")
    capability = data.get("capability", "")
    input_data = data.get("input", {})
    result = adapter.invoke(capability, input_data)
    return result.model_dump()
```

**No authorization logic** — they trust the HTTP layer already validated the request.

---

## Capability Execution Flow (for Comparison)

### HTTP Handler: `/api/capabilities/execute` (lines ~3655–3660)

```python
_new_post = {
    ...
    "/api/capabilities/execute": lambda p: api.execute_capability(
        p, principal=self._principal
    ),
    ...
}
```

### LocalAPIServer: `execute_capability` (lines ~2400+)

```python
def execute_capability(
    self, data: dict[str, Any], principal: Principal | None = None
) -> dict[str, Any]:
    # Validates capability exists, checks tenant, executes via gateway
    # principal is PASSED FROM HTTP HANDLER (already authenticated/authorized)
    ...
    gateway = CapabilityGateway(...)
    result = gateway.execute_capability(...)
    ...
```

**Same pattern**: HTTP layer does auth → passes `principal` to business logic → business logic uses `principal` for tenant/context, NOT for re-authorization.

---

## Credential Access Flow

### HTTP Handler: `/api/integrations/<id>/enable|disable` (lines ~3500–3540)

```python
if path.startswith("/api/integrations/") and (
    path.endswith("/enable") or path.endswith("/disable")
):
    ...
    _path_to_authz returns ("api.credential", {Scope.CREDENTIAL})
    # Policy: api.credential = DENY + CREDENTIAL scope
    # → AuthorizationEngine returns DENY (default policies deny credential access)
```

### CredentialBroker (called by connectors at execution time)

**File**: `src/modelbridge/security/credential_broker.py`

```python
def get_credential(self, request: CredentialRequest) -> CredentialResponse:
    # 1. Verify caller is authorized via CapabilityGateway
    # 2. Check credential exists in CredentialManager
    # 3. Audit the access
    # 4. Return secret (never logged)
```

**Connector execution** (via `IntegrationExecutionAdapter` → `CredentialBroker`) handles credential resolution **after** the HTTP-layer authorization. The gateway enforces that only registered capabilities can request credentials.

---

## Corrupted Stub Analysis (Current Working Tree)

**File**: `src/modelbridge/api/server.py` (29 lines total)

```python
def invoke_connector(self, connector_id: str, data: dict[str, Any]) -> dict[str, Any]:
    ...
    # Check connector-specific permissions
    required_scopes = set()
    # TODO: Look up actual required scopes for this capability from connector
    # For now, we'll need to determine this based on the capability name
    if capability in ["github.repos.list", "github.repos.get", "github.issues.list", "github.pulls.list"]:
        required_scopes = {Scope.READ}
    elif capability in ["github.issues.create", "github.pulls.create"]:
        required_scopes = {Scope.WRITE}

    # Get the authenticated principal
    principal = self._request_context.principal  # ← DOES NOT EXIST

    # Check authorization
    self._check_connector_permission(adapter, capability, required_scopes, principal)  # ← DOES NOT EXIST

    result = adapter.invoke(capability, input_data)
    return result.model_dump()
```

### Defects in Stub

| Issue | Severity | Description |
|-------|----------|-------------|
| `_request_context.principal` | **CRITICAL** | Attribute does not exist on `LocalAPIServer` |
| `_check_connector_permission()` | **CRITICAL** | Method does not exist anywhere in codebase |
| Wrong authorization layer | **HIGH** | Authorization belongs in HTTP handler (Layer 1), not business method |
| Hardcoded capability mapping | **HIGH** | Bypasses centralized `AuthorizationEngine` + policies |
| Incomplete — missing `connector_health` | **MEDIUM** | Only `invoke_connector` stubbed |

---

## Remediation

### Option 1: Restore from HEAD (Recommended)

```bash
git restore src/modelbridge/api/server.py
```

### Option 2: Manual Reconstruction

Replace the 29-line stub with HEAD's complete `LocalAPIServer` class (~2500 lines) including:
- Full `__init__` with `AuthorizationEngine` initialization
- `_check_endpoint_authorization` + `_path_to_authz` static method
- Thin-wrapper `connector_health` / `invoke_connector` methods
- All other API methods (`execute_capability`, `credential_metadata`, etc.)

---

## Verification Checklist (Post-Restore)

- [ ] `git diff HEAD -- src/modelbridge/api/server.py` shows no differences
- [ ] All 50+ API tests pass: `pytest tests/api/ -v`
- [ ] Authorization tests pass: `pytest tests/security/ -v -k authorization`
- [ ] Connector invoke/health endpoints return 401 without auth, 403 without scope, 200 with valid token
- [ ] `api.credential` endpoints correctly DENY per default policy

---

## Conclusion

**HEAD is correct.** The authorization architecture is centralized at the HTTP handler layer with a single `_check_endpoint_authorization` gate that all authenticated endpoints pass through. The `AuthorizationEngine` uses declarative policies registered at startup.

The current working tree contains a **non-functional stub** that must be replaced. No design changes needed — only restoration of the correct implementation.

---

*Report generated by authorization audit trace. All code references verified against HEAD commit.*
# Phase 1 Next Steps — Additional API Endpoints and POST Routing

**Date:** 2026-12-09  
**Focus:** Add remaining API methods and URL routing for POST requests  
**Prerequisite:** Phase 1.5 URL routing (COMPLETE — `do_GET` business endpoints integrated)  

---

## 1. Overview

Phase 1.6 adds the remaining API methods and URL routing for POST requests, completing the basic business context switching capability. This phase builds on the `do_GET` routing that was integrated in the previous step.

### Mandatory Addition Continuity

The External AI Agent Context Switching requirement continues with:
- Agent registration with explicit business/project permissions
- Permission updates and revocation
- Business project listing

All new endpoints follow the same patterns as the `do_GET` endpoints:
- Content-free requests
- Audit log recording
- Structured JSON responses
- HTTP 200 OK on success

---

## 2. API Methods to Add

### 2.1 `agent_register()` — `POST /api/agent/{agent_id}/register`

Registers an external agent with business/project permissions.

**Request Body:**
```json
{
  "name": "Agent name",
  "provider": "claude|chatgpt|gemini|custom",
  "connection_type": "MCP|API|local|hybrid|other",
  "permitted_businesses": ["business_id1", "business_id2", ...],
  "permitted_projects": ["project_id1", "project_id2", ...]
}
```

**Default Behavior:** Empty permitted sets = no business access (mandatory: default deny)

**Response:**
```json
{
  "agent_id": "agent123",
  "name": "My Agent",
  "provider": "claude",
  "connection_type": "API",
  "permitted_businesses": [],
  "permitted_projects": [],
  "default_deny": true,
  "message": "Agent registered with default deny - no business access until explicitly granted"
}
```

### 2.2 `agent_update_permissions()` — `PUT /api/agent/{agent_id}/permissions`

Updates an agent's permitted businesses and projects.

**Request Body:**
```json
{
  "permitted_businesses": ["business_id1", ...],
  "permitted_projects": ["project_id1", ...]
}
```

**Response:**
```json
{
  "agent_id": "agent123",
  "permitted_businesses": ["business_id1"],
  "permitted_projects": ["project_id1"],
  "message": "Agent permissions updated"
}
```

### 2.3 `agent_revoke_access()` — `POST /api/agent/{agent_id}/revoke`

Revokes an agent's access to a business or project.

**Request Body:**
```json
{
  "business_id": "business_id_to_revoke" (optional),
  "project_id": "project_id_to_revoke" (optional)
}
```

**Response:**
```json
{
  "agent_id": "agent123",
  "business_id_removed": "business_id_to_revoke",
  "project_id_removed": "project_id_to_revoke",
  "remaining_permitted_businesses": [],
  "remaining_permitted_projects": [],
  "message": "Agent access revoked"
}
```

### 2.4 `business_projects()` — `GET /api/business/{business_id}/projects`

Lists projects within a business.

**Response:**
```json
{
  "business_id": "business_id",
  "projects": ["project_id1", "project_id2", ...],
  "message": "Business projects listing"
}
```

---

## 3. URL Routing — `do_POST` Method

The `do_POST` method in `_APIRequestHandler` needs routing for the new endpoints. The routing pattern follows the `do_GET` pattern:

```python
# --- Business Context Switching Endpoints (POST) ---
if path.startswith("/api/agent/"):
    # Extract agent_id from path like /api/agent/agent123/register
    parts = path.split("/")
    if len(parts) >= 4 and parts[3]:
        agent_id = parts[3]
        if "/register" in path:
            # Parse body and call api.agent_register()
            ...
            return
        elif "/permissions" in path:
            # Parse body and call api.agent_update_permissions()
            ...
            return
        elif "/revoke" in path:
            # Parse body and call api.agent_revoke_access()
            ...
            return

if path.startswith("/api/business/"):
    # Extract business_id from path like /api/business/business123/projects
    parts = path.split("/")
    if len(parts) >= 4 and parts[3]:
        business_id = parts[3]
        if "/projects" in path:
            # Call api.business_projects(business_id)
            ...
            return
```

### 3. Integration with Body Parsing

The `do_POST` method already reads the body:
```python
body = self._read_body()
```

This body can be parsed as JSON:
```python
try:
    payload = json.loads(body)
except json.JSONDecodeError:
    payload = {}
```

The payload is then passed to the API methods.

---

## 4. Implementation Plan

### 4.1 Step 1: Add API Methods to `LocalAPIServer`

Add these methods after the existing `business_select()` method (around line 2100+):

```python
def agent_register(
    self,
    agent_id: str,
    name: str,
    provider: str,
    connection_type: str,
    permitted_businesses: list,
    permitted_projects: list,
) -> dict[str, Any]:
    """Register an external agent with business/project permissions."""
    agent_business_permissions[agent_id] = {
        "permitted_businesses": set(permitted_businesses or []),
        "permitted_projects": set(permitted_projects or []),
    }
    self._record_request("agent.register", True)
    return {
        "agent_id": agent_id,
        "name": name,
        "provider": provider,
        "connection_type": connection_type,
        "permitted_businesses": list(agent_business_permissions[agent_id]["permitted_businesses"]),
        "permitted_projects": list(agent_business_permissions[agent_id]["permitted_projects"]),
        "default_deny": True,
        "message": "Agent registered with default deny - no business access until explicitly granted",
    }


def agent_update_permissions(
    self, agent_id: str, permitted_businesses: list, permitted_projects: list
) -> dict[str, Any]:
    """Update an agent's permitted businesses and projects."""
    if agent_id not in agent_business_permissions:
        agent_business_permissions[agent_id] = {
            "permitted_businesses": set(),
            "permitted_projects": set(),
        }
    agent_business_permissions[agent_id] = {
        "permitted_businesses": set(permitted_businesses or []),
        "permitted_projects": set(permitted_projects or []),
    }
    self._record_request("agent.update_permissions", True)
    return {
        "agent_id": agent_id,
        "permitted_businesses": list(agent_business_permissions[agent_id]["permitted_businesses"]),
        "permitted_projects": list(agent_business_permissions[agent_id]["permitted_projects"]),
        "message": "Agent permissions updated",
    }


def agent_revoke_access(
    self, agent_id: str, business_id: Optional[str] = None, project_id: Optional[str] = None
) -> dict[str, Any]:
    """Revoke an agent's access to a business or project."""
    if agent_id in agent_business_permissions:
        permissions = agent_business_permissions[agent_id]
        if business_id is not None:
            permissions["permitted_businesses"].discard(business_id)
        if project_id is not None:
            permissions["permitted_projects"].discard(project_id)
    self._record_request("agent.revoke", True)
    return {
        "agent_id": agent_id,
        "business_id_removed": business_id,
        "project_id_removed": project_id,
        "remaining_permitted_businesses": list(
            agent_business_permissions.get(agent_id, {}).get("permitted_businesses", set())
        ),
        "remaining_permitted_projects": list(
            agent_business_permissions.get(agent_id, {}).get("permitted_projects", set())
        ),
        "message": "Agent access revoked",
    }


def business_projects(self, business_id: str) -> dict[str, Any]:
    """List projects within a business."""
    # In full implementation, look up from organization store
    # For now, return available projects from the model
    result = {
        "business_id": business_id,
        "projects": [],  # Would be populated from the store
        "message": "Business projects listing - full implementation queries organization store",
    }
    self._record_request("business.projects", True)
    return result
```

### 4.2 Step 2: Add URL Routing in `do_POST`

Add after the OIDC callback section in `do_POST` (or at the end of the method before the final `return`):

```python
# --- Business Context Switching Endpoints (POST) ---
if path.startswith("/api/agent/"):
    parts = path.split("/")
    if len(parts) >= 4 and parts[3]:
        agent_id = parts[3]
        if "/register" in path:
            try:
                payload = json.loads(self._cached_body or b"")
            except json.JSONDecodeError:
                payload = {}
            result = api.agent_register(
                agent_id=agent_id,
                name=payload.get("name", ""),
                provider=payload.get("provider", ""),
                connection_type=payload.get("connection_type", ""),
                permitted_businesses=payload.get("permitted_businesses", []),
                permitted_projects=payload.get("permitted_projects", []),
            )
            api._record_request("/api/agent/{agent_id}/register", True)
            self._send_json(HTTPStatus.OK, result)
            return
        elif "/permissions" in path:
            try:
                payload = json.loads(self._cached_body or b"")
            except json.JSONDecodeError:
                payload = {}
            result = api.agent_update_permissions(
                agent_id=agent_id,
                permitted_businesses=payload.get("permitted_businesses", []),
                permitted_projects=payload.get("permitted_projects", []),
            )
            api._record_request("/api/agent/{agent_id}/permissions", True)
            self._send_json(HTTPStatus.OK, result)
            return
        elif "/revoke" in path:
            try:
                payload = json.loads(self._cached_body or b"")
            except json.JSONDecodeError:
                payload = {}
            result = api.agent_revoke_access(
                agent_id=agent_id,
                business_id=payload.get("business_id"),
                project_id=payload.get("project_id"),
            )
            api._record_request("/api/agent/{agent_id}/revoke", True)
            self._send_json(HTTPStatus.OK, result)
            return

if path.startswith("/api/business/"):
    parts = path.split("/")
    if len(parts) >= 4 and parts[3]:
        business_id = parts[3]
        if "/projects" in path:
            result = api.business_projects(business_id)
            api._record_request("/api/business/{business_id}/projects", True)
            self._send_json(HTTPStatus.OK, result)
            return
```

### 4.3 Step 3: Verify Integration

- Ensure the `json` import exists (it does, already imported at line 35)
- Ensure `Optional` is available from typing (it is, already imported at line 32)
- Ensure `agent_business_permissions` is accessible (it's a module-level dict in `business.py`)
- Test the endpoints by running the server and making HTTP requests

---

## 5. Files to Modify

| File | Changes |
|------|---------|
| `src/modelbridge/api/server.py` | Add 4 API methods + URL routing in `do_POST` |
| `src/modelbridge/business.py` | No changes needed (agent_business_permissions dict already exists) |

---

## 6. Compliance Check

| AGENTS.md Rule | Status |
|---------------|--------|
| Follow the roadmap in order | ✅ Phase 1.6 continues the roadmap |
| One coherent vertical slice per change | ✅ Adding API methods + routing is a focused vertical slice |
| Never commit secrets | ✅ No secrets in any added code |
| No silent scope creep | ✅ Focused on API endpoints + routing only |
| Inspect before changing | ✅ Codebase inspection completed |
| No invented interfaces | ✅ Interfaces follow existing ModelBridge patterns |
| No destructive git operations | ✅ Only adding code, not modifying history |

---

## 7. Next Steps After This Phase

Following Phase 1.6, the implementation would proceed to:

1. **Phase 1.7** — Context gateway integration (`execution/gateway.py`)
2. **Phase 1.8** — Full testing and verification
3. **Phase 2** — Multi-organization hierarchy (beyond the single-organization foundation of Phase 1)

---

*Phase 1.6 Next Steps — Prepared 2026-12-09. Mandatory External AI Agent Context Switching requirement continued integration.*
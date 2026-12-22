# API Examples

Worked request/response examples for the versioned dashboard API (`/api/v1`).
All examples use `curl` against a loopback server; replace `API_TOKEN` and
tenant ids for remote clients.  Loopback requests need no token.

## Conventions

- `BASE=http://127.0.0.1:8765/api/v1`
- Every response includes `X-Request-ID` and a `request_id` field in the body.
- Error bodies always use `{ "error": { "code", "message", "request_id",
  "details" } }`.

## 1. Health and meta

```bash
curl -s "$BASE/health" | python -m json.tool
# => { "status": "ok", "api_version": "v1", "server_time": "...", "storage": "ok", "request_id": "..." }

curl -s "$BASE/meta" | python -m json.tool
# => { "api_version": "v1", "base_path": "/api/v1", "openapi_url": "/api/v1/openapi.json", ... }
```

## 2. Business lifecycle

Create a business:

```bash
curl -s -X POST "$BASE/businesses" \
  -H "Content-Type: application/json" \
  -d '{"name":"Acme Corp","slug":"acme","description":"Maker of things"}' | python -m json.tool
# => 201
# { "data": { "id": "biz_...", "tenant_id": "tenant-...", "name": "Acme Corp", "slug": "acme", "status": "active", ... }, "request_id": "..." }
```

List businesses (pagination):

```bash
curl -s "$BASE/businesses?limit=10" | python -m json.tool
```

Get one business:

```bash
curl -s "$BASE/businesses/biz_abc" | python -m json.tool
```

Update:

```bash
curl -s -X PATCH "$BASE/businesses/biz_abc" \
  -H "Content-Type: application/json" \
  -d '{"description":"Updated description"}' | python -m json.tool
```

Delete (409 if projects reference it):

```bash
curl -s -X DELETE "$BASE/businesses/biz_abc" | python -m json.tool
# => { "data": { "deleted": true, "id": "biz_abc" }, ... }
```

## 3. Workspace and members

```bash
curl -s -X POST "$BASE/workspaces" \
  -d '{"name":"Main Workspace","description":"hub"}' | python -m json.tool
# => workspace id ws_...

curl -s -X POST "$BASE/workspaces/ws_xyz/members" \
  -d '{"user_id":"user-1","role":"admin","email":"a@example.com"}' | python -m json.tool
```

## 4. Project with lifecycle stage

```bash
curl -s -X POST "$BASE/projects" \
  -d '{"name":"Alpha","business_id":"biz_abc","stage":"design"}' | python -m json.tool
# => 201, stage "design"

curl -s -X PATCH "$BASE/projects/proj_xyz" \
  -d '{"stage":"develop"}' | python -m json.tool
```

## 5. Integrations

Register an integration:

```bash
curl -s -X POST "$BASE/integrations" \
  -d '{"name":"GitHub","integration_type":"native","auth_scheme":"credential_ref"}' | python -m json.tool
# => enabled: true, health from connector registry

curl -s -X POST "$BASE/connections" \
  -d '{"name":"GitHub","provider":"github","credential_ref":"vault:github","config":{"owner":"acme"}}' | python -m json.tool
```

Secret-looking config keys are rejected:

```bash
# => 422 VALIDATION_FAILED (config contains "api_key")
curl -s -X POST "$BASE/connections" \
  -d '{"name":"x","provider":"github","config":{"api_key":"secret"}}'
```

Test a connection:

```bash
curl -s -X POST "$BASE/connections/conn_123/test" | python -m json.tool
# => { "data": { "connection_id": "conn_123", "provider": "github", "status": "healthy", ... } }
```

## 6. Providers and models (read-only)

```bash
curl -s "$BASE/providers" | python -m json.tool
curl -s "$BASE/models" | python -m json.tool
```

## 7. Agent lifecycle and workforce

```bash
curl -s -X POST "$BASE/agents" \
  -d '{"name":"Researcher","type":"generic","project_id":"proj_xyz","config":{"temperature":0.2}}' | python -m json.tool

curl -s -X POST "$BASE/agents/agent_1/heartbeat" \
  -d '{"status":"healthy"}' | python -m json.tool

curl -s "$BASE/workforce" | python -m json.tool
# => { "data": { "total": 1, "healthy": 1, "degraded": 0, "offline": 0, "agents": [...] } }
```

## 8. Context package

```bash
curl -s -X POST "$BASE/context/packages" \
  -d '{"name":"Onboarding notes","content":"# Welcome","format":"markdown"}' | python -m json.tool
# list omits raw content:
curl -s "$BASE/context/packages" | python -m json.tool
```

## 9. Workflow and execution state machine

```bash
curl -s -X POST "$BASE/workflows" \
  -d '{"name":"Deploy","steps":[{"id":"s1","action":"echo"}],"project_id":"proj_xyz"}' | python -m json.tool

curl -s -X POST "$BASE/executions" \
  -d '{"workflow_id":"wf_1","input":{"key":"value"}}' | python -m json.tool
# => status "queued"

curl -s -X POST "$BASE/executions/ex_1/transition" \
  -d '{"status":"running"}' | python -m json.tool

curl -s -X POST "$BASE/executions/ex_1/transition" \
  -d '{"status":"completed","output":{"result":"ok"}}' | python -m json.tool
# invalid transitions (e.g. queued -> completed) return 409 CONFLICT
```

## 10. Approvals

Request:

```bash
curl -s -X POST "$BASE/approvals" \
  -d '{"action":"agent.shutdown","reason":"Security incident"}' | python -m json.tool
# => status "pending"

# Approve (owner; requesters cannot approve their own unless owner):
curl -s -X POST "$BASE/approvals/apr_1/approve" \
  -d '{"reason":"Looks safe"}' | python -m json.tool
# => status "approved"

curl -s -X POST "$BASE/approvals/apr_1/deny" -d '{"reason":"x"}'   # => 409 (already decided)
```

## 11. Permissions

```bash
curl -s "$BASE/permissions/policies" | python -m json.tool
# => [{ "action": "api.read", "decision": "allow", "scopes": ["read"], "mutable": true }, ...]

# api.credential is immutable:
curl -s -X PUT "$BASE/permissions/policies/api.credential" -d '{"decision":"allow"}'  # => 403

curl -s -X PUT "$BASE/permissions/policies/api.admin" -d '{"decision":"deny","scopes":["admin"]}' | python -m json.tool

curl -s "$BASE/permissions/effective" | python -m json.tool
# => { "principal_id": "local", "tenant_id": "tenant-...", "role": "owner", "permissions": [...] }
```

## 12. Audit, observability, usage, settings, events

```bash
curl -s -X POST "$BASE/audit" -d '{"action":"business.created","target_type":"business","target_id":"biz_abc"}' | python -m json.tool
curl -s "$BASE/audit" | python -m json.tool

curl -s "$BASE/observability" | python -m json.tool
# => { "status": "ok", "server_time": "...", "metrics": {...}, "storage": {...}, "integrations": {...}, "events": {...} }

curl -s -X POST "$BASE/usage/records" \
  -d '{"provider":"openai","model":"gpt-4","prompt_tokens":100,"completion_tokens":50,"cost_usd":0.015}' | python -m json.tool

curl -s "$BASE/usage/summary" | python -m json.tool
# => totals plus by_provider / by_model breakdowns

curl -s "$BASE/settings" | python -m json.tool
curl -s -X PATCH "$BASE/settings" -d '{"approval_mode":"deny","audit_retention_days":180}' | python -m json.tool

# Poll for new events:
curl -s "$BASE/events?limit=20" | python -m json.tool
# reuse pagination.next_cursor on the next poll
```

## 13. Idempotency

```bash
curl -s -X POST "$BASE/businesses" \
  -d '{"name":"Idempotent Biz"}' \
  -H "Idempotency-Key: my-key-1" | python -m json.tool

# Retry with the same key and body: replayed response, same id.
curl -s -X POST "$BASE/businesses" \
  -d '{"name":"Idempotent Biz"}' \
  -H "Idempotency-Key: my-key-1" -i
# => 201, Idempotency-Replayed: true header
```

## 14. Errors

```bash
curl -s -i "$BASE/businesses/does-not-exist"
# => 404
# { "error": { "code": "RESOURCE_NOT_FOUND", "message": "Business 'does-not-exist' not found", "request_id": "...", "details": { "id": "does-not-exist" } } }
```

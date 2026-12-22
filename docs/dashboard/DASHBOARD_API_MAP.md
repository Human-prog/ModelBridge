# Dashboard API Map

Definitive map of the versioned dashboard API (`/api/v1/`), generated from the
route table in `src/modelbridge/dashboard_api/router.py`.  Legacy `/api/*`
routes are unchanged and remain available alongside this layer.

## Conventions

- Base path: `/api/v1` (served by the same loopback-first `LocalAPIServer` on
  port 8765 by default).
- Every response is JSON.  List responses are wrapped in
  `{ "data": [...], "pagination": {...}, "request_id": "..." }`; single-resource
  responses in `{ "data": {...}, "request_id": "..." }`.
- Errors use `{ "error": { "code", "message", "request_id", "details" } }`.
- Mutating endpoints (`POST`, `PATCH`, `PUT`, `DELETE`) accept an
  `Idempotency-Key` header for safe retries.
- Every response carries `X-Request-ID`.
- Roles: `viewer` < `member` < `admin` < `owner` (default-deny).
- `public` endpoints require no authentication.

## Endpoint reference

| Method | Path | Role | Status | Summary |
|---|---|---|---|---|
| GET | /health | public | 200 | Service liveness (no auth). |
| GET | /openapi.json | public | 200 | OpenAPI 3.1 document. |
| GET | /meta | viewer | 200 | API version, base path, capabilities. |
| GET | /overview | viewer | 200 | Consolidated dashboard snapshot (counts, statuses, recent activity). |

### Businesses

| Method | Path | Role | Status | Summary |
|---|---|---|---|---|
| GET | /businesses | viewer | 200 | List tenant businesses (paginated, filterable, searchable). |
| POST | /businesses | member | 201 | Create a business. |
| GET | /businesses/{id} | viewer | 200 | Get a business. |
| PATCH | /businesses/{id} | member | 200 | Update a business. |
| DELETE | /businesses/{id} | admin | 200 | Delete a business (409 if projects reference it). |

### Workspaces and members

| Method | Path | Role | Status | Summary |
|---|---|---|---|---|
| GET | /workspaces | viewer | 200 | List tenant workspaces. |
| POST | /workspaces | member | 201 | Create a workspace. |
| GET | /workspaces/{id} | viewer | 200 | Get a workspace. |
| PATCH | /workspaces/{id} | member | 200 | Update a workspace. |
| DELETE | /workspaces/{id} | admin | 200 | Delete a workspace (409 if projects reference it). |
| GET | /workspaces/{id}/members | viewer | 200 | List workspace members. |
| POST | /workspaces/{id}/members | admin | 201 | Add a workspace member. |
| PATCH | /workspaces/{id}/members/{member_id} | admin | 200 | Update a member's role/status. |
| DELETE | /workspaces/{id}/members/{member_id} | admin | 200 | Remove a member. |

### Tenant members

| Method | Path | Role | Status | Summary |
|---|---|---|---|---|
| GET | /members | viewer | 200 | List tenant-wide memberships. |
| POST | /members | owner | 201 | Create a tenant membership. |
| PATCH | /members/{id} | owner | 200 | Update a membership. |
| DELETE | /members/{id} | owner | 200 | Delete a membership. |

### Projects

| Method | Path | Role | Status | Summary |
|---|---|---|---|---|
| GET | /projects | viewer | 200 | List tenant projects. |
| POST | /projects | member | 201 | Create a project (stage: plan/design/develop/validate/deploy/operate/grow). |
| GET | /projects/{id} | viewer | 200 | Get a project. |
| PATCH | /projects/{id} | member | 200 | Update a project. |
| DELETE | /projects/{id} | admin | 200 | Delete a project (409 if agents/workflows reference it). |

### Integrations, providers, models

| Method | Path | Role | Status | Summary |
|---|---|---|---|---|
| GET | /integrations | viewer | 200 | List integrations (catalog + tenant enabled states + health). |
| POST | /integrations | admin | 201 | Register an integration. |
| GET | /integrations/{id} | viewer | 200 | Get an integration. |
| PATCH | /integrations/{id} | admin | 200 | Update an integration (enabled state). |
| DELETE | /integrations/{id} | admin | 200 | Delete a tenant integration state. |
| GET | /providers | viewer | 200 | List model providers with model counts. |
| GET | /models | viewer | 200 | List discovered models from the model registry. |

### Agents and workforce

| Method | Path | Role | Status | Summary |
|---|---|---|---|---|
| GET | /agents | viewer | 200 | List tenant agents (incl. project-scoped agents via project tenancy). |
| POST | /agents | member | 201 | Create an agent. |
| GET | /agents/{id} | viewer | 200 | Get an agent. |
| PATCH | /agents/{id} | member | 200 | Update an agent. |
| DELETE | /agents/{id} | admin | 200 | Delete an agent. |
| POST | /agents/{id}/heartbeat | member | 200 | Record agent heartbeat + health status. |
| GET | /workforce | viewer | 200 | Workforce summary: total / healthy / degraded / offline agents. |

### Context

| Method | Path | Role | Status | Summary |
|---|---|---|---|---|
| GET | /context/packages | viewer | 200 | List context packages (content omitted from list). |
| POST | /context/packages | member | 201 | Create a context package (content hashed, size recorded). |
| GET | /context/packages/{id} | viewer | 200 | Get a context package (content included). |
| DELETE | /context/packages/{id} | admin | 200 | Delete a context package. |

### Workflows

| Method | Path | Role | Status | Summary |
|---|---|---|---|---|
| GET | /workflows | viewer | 200 | List workflow definitions. |
| POST | /workflows | member | 201 | Create a workflow. |
| GET | /workflows/{id} | viewer | 200 | Get a workflow. |
| PATCH | /workflows/{id} | member | 200 | Update a workflow. |
| DELETE | /workflows/{id} | admin | 200 | Delete a workflow (409 if active executions reference it). |

### Executions

| Method | Path | Role | Status | Summary |
|---|---|---|---|---|
| GET | /executions | viewer | 200 | List executions. |
| POST | /executions | member | 201 | Create an execution (status: queued). |
| GET | /executions/{id} | viewer | 200 | Get an execution. |
| POST | /executions/{id}/transition | member | 200 | Transition status (queued→running→completed/failed/paused/cancelled, etc.). Invalid transitions return 409. |

### Approvals

| Method | Path | Role | Status | Summary |
|---|---|---|---|---|
| GET | /approvals | viewer | 200 | List approval requests. |
| POST | /approvals | member | 201 | Request an approval. |
| GET | /approvals/{id} | viewer | 200 | Get an approval. |
| POST | /approvals/{id}/approve | admin | 200 | Approve (requesters cannot approve their own unless owner). |
| POST | /approvals/{id}/deny | admin | 200 | Deny. |
| POST | /approvals/{id}/revoke | admin | 200 | Revoke an approved approval. |

### Permissions

| Method | Path | Role | Status | Summary |
|---|---|---|---|---|
| GET | /permissions/policies | viewer | 200 | List authorization policies (action, decision, scopes, mutable flag). |
| PUT | /permissions/policies/{action} | owner | 200 | Update a policy (`api.credential` is immutable). |
| GET | /permissions/effective | viewer | 200 | Effective permissions for the caller (principal, tenant, role). |

### Business connections

| Method | Path | Role | Status | Summary |
|---|---|---|---|---|
| GET | /connections | viewer | 200 | List business connections (no secrets; `credential_ref` only). |
| POST | /connections | admin | 201 | Create a connection (secret-looking config keys rejected). |
| GET | /connections/{id} | viewer | 200 | Get a connection. |
| PATCH | /connections/{id} | admin | 200 | Update a connection. |
| DELETE | /connections/{id} | admin | 200 | Delete a connection. |
| POST | /connections/{id}/test | admin | 200 | Test a connection via connector health check. |

### Audit

| Method | Path | Role | Status | Summary |
|---|---|---|---|---|
| GET | /audit | viewer | 200 | List audit records (append-only). |
| POST | /audit | admin | 201 | Record an audit event. |
| GET | /audit/{id} | viewer | 200 | Get an audit record. |

### Observability, usage, settings, events

| Method | Path | Role | Status | Summary |
|---|---|---|---|---|
| GET | /observability | viewer | 200 | System health, metrics, storage integrity, integration health, event totals. |
| GET | /usage/summary | viewer | 200 | Aggregated usage (requests, tokens, cost, by provider/model). |
| GET | /usage | viewer | 200 | Alias of /usage/summary. |
| GET | /usage/records | viewer | 200 | List usage records. |
| POST | /usage/records | member | 201 | Record usage (provider, model, tokens, cost). |
| GET | /settings | viewer | 200 | Tenant settings. |
| PATCH | /settings | admin | 200 | Update tenant settings. |
| GET | /events | viewer | 200 | List durable dashboard events (polling real-time contract). |
| GET | /events/{id} | viewer | 200 | Get an event. |

### Common query parameters (list endpoints)

- `limit` (1–200, default 50), `offset` (≥ 0), `cursor` (base64 offset token).
- `sort` (field, `-` prefix for descending; default `-created_at`), `order`
  (`asc` \| `desc`).
- `q` (case-insensitive search over the endpoint's searchable fields).
- `filter[field]=value` (repeatable; OR semantics within a field).

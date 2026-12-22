# Dashboard Data Model

Defines every resource persisted for the versioned dashboard API, its fields,
ownership, tenant/business scope, lifecycle, and deletion behavior.  The model
reuses the existing durable JSON persistence (`StorageEngine`, repositories,
services) under `src/modelbridge/persistence/` and adds the dashboard-specific
collections in `src/modelbridge/dashboard_api/store.py`.

## Storage conventions

- All state lives in JSON collections under the configured data directory's
  `storage` subdirectory; each collection is a separate file guarded by an
  advisory file lock with atomic writes.
- Every dashboard record carries `id` (UUID4 hex), `tenant_id`, `created_at`,
  and `updated_at` (ISO-8601 UTC).  `tenant_id` is authoritative and cannot be
  overridden by callers — this is the tenant-isolation boundary.
- Credentials, tokens, and secret values are never stored.  Connections carry a
  non-secret `credential_ref` (e.g. `vault:github`, `keyring:github`) that
  references the credential vault/keyring.
- Audit records and dashboard events are append-only through ordinary
  application operations.

## Entity reference

### Tenant (reused, existing)

Collection: `tenants`.  The multi-tenancy root from
`src/modelbridge/persistence/tenant.py`.

| Field | Type | Notes |
|---|---|---|
| id | string | Stable identifier. |
| slug | string | Human-readable, unique. |
| name | string | Display name. |
| plan | string | `free` \| `pro` \| `enterprise`. |
| status | string | `active` \| `suspended` \| `deleted`. |
| identity_provider | object\|null | OIDC config (client_secret excluded; held in keyring). |
| created_at, updated_at, deleted_at | string | Timestamps. |

Lifecycle: create → active → (suspended \| deleted).  Deleted tenants are
excluded from resolution.

### Business

Collection: `dashboard_businesses`.  A business belongs to exactly one tenant
and groups workspaces, projects, agents, and connections.

| Field | Type | Notes |
|---|---|---|
| id | string | Prefixed `biz_`. |
| tenant_id | string | Owning tenant; isolation boundary. |
| name | string | Required, 1–200 chars. |
| slug | string\|null | Optional, 1–100 chars. |
| description | string | Default "", ≤2000 chars. |
| instructions | string | Default "", ≤20000 chars. |
| status | string | `active` \| `archived`. |
| owner_id | string\|null | Principal who created it. |
| created_at, updated_at | string | Timestamps. |

Lifecycle: create → active → archived → delete.  Deletion is refused
(409 CONFLICT) when projects reference the business.  Deletion removes the
business record only; referencing projects must be removed or repointed first.

### Workspace

Collection: `workspaces` (reused storage table, tenant-scoped by the store).

| Field | Type | Notes |
|---|---|---|
| id | string | Prefixed `ws_`. |
| tenant_id | string | Owning tenant. |
| name | string | Required, 1–200 chars. |
| description | string | Default "". |
| status | string | `active` \| `archived`. |
| owner_id | string\|null | |
| created_at, updated_at | string | |

Lifecycle: create → active → archived → delete.  Deletion is refused when
projects reference the workspace.

### Membership

Collection: `dashboard_memberships`.

| Field | Type | Notes |
|---|---|---|
| id | string | Prefixed `mem_`. |
| tenant_id | string | |
| workspace_id | string\|null | Null = tenant-level membership. |
| user_id | string | Referenced account/principal id. |
| role | string | `owner` \| `admin` \| `member` \| `viewer`. |
| status | string | `active` \| `suspended`. |
| email, display_name | string\|null | |
| created_at, updated_at | string | |

Lifecycle: create → active → (suspended → active) → delete.  The last active
`owner` of a tenant cannot be demoted or removed (409).

### Project

Collection: `projects` (reused repository, tenant-scoped by the store).

| Field | Type | Notes |
|---|---|---|
| id | string | Prefixed `proj_`. |
| tenant_id | string | |
| business_id | string\|null | Must reference an existing business. |
| workspace_id | string\|null | Must reference an existing workspace. |
| name | string | Required, 1–200 chars. |
| description | string | Default "". |
| stage | string | `plan` \| `design` \| `develop` \| `validate` \| `deploy` \| `operate` \| `grow`. |
| status | string | `active` \| `archived`. |
| created_at, updated_at | string | |

Lifecycle: create → ...stage transitions... → archive → delete.  Deletion is
refused when agents or workflows reference the project.

### Agent

Collection: `agents` (reused repository, tenant-scoped via project or direct
tenant_id).

| Field | Type | Notes |
|---|---|---|
| id | string | Stable id. |
| tenant_id | string | |
| project_id | string\|null | |
| name | string | |
| type | string | Default "generic". |
| status | string | `created` \| `running` \| ... |
| health_status | string | `healthy` \| `degraded` \| `unhealthy` \| `unknown` \| `offline`. |
| last_heartbeat | string\|null | |
| owner_id | string\|null | |
| config | object | {}. |
| created_at, updated_at | string | |

Lifecycle: create → heartbeat updates `last_heartbeat`/`health_status`.  Agents
are tenant-scoped: an agent belongs to a tenant when its project's tenant
matches, or when `tenant_id` is set directly.

### Context package

Collection: `dashboard_context_packages`.

| Field | Type | Notes |
|---|---|---|
| id | string | Prefixed `ctx_`. |
| tenant_id | string | |
| name | string | Required, 1–200 chars. |
| source | string | Default "manual". |
| format | string | `text` \| `json` \| `markdown` \| `yaml` \| `xml`. |
| content | string | Stored, excluded from list responses. |
| content_hash | string | SHA-256 of content. |
| size_bytes | integer | Byte size of content. |
| provenance | object | {}. |
| created_at, updated_at | string | |

Lifecycle: create → read → delete.  Content is never included in list
responses; retrieve the single item for content.

### Workflow

Collection: `workflows` (reused repository, tenant-scoped).

| Field | Type | Notes |
|---|---|---|
| id | string | |
| tenant_id | string | |
| project_id | string\|null | |
| name | string | |
| steps | array | ≥ 1 step. |
| status | string | `draft` \| `active` \| `paused` \| `archived`. |
| created_at, updated_at | string | |

Lifecycle: create → update → archive → delete.  Deletion is refused while
active (queued/running/paused) executions reference it.

### Execution

Collection: `executions` (reused repository, tenant-scoped).

| Field | Type | Notes |
|---|---|---|
| id | string | |
| tenant_id | string | |
| workflow_id | string | References a workflow. |
| status | string | `queued` \| `running` \| `completed` \| `failed` \| `paused` \| `cancelled`. |
| input | object | {}. |
| output | object\|null | |
| error | string\|null | |
| created_at, updated_at | string | |

State machine (server-enforced): queued → {running, cancelled}; running →
{completed, failed, paused, cancelled}; paused → {running, cancelled};
completed/failed/cancelled are terminal.  Outputs may be redacted by the
frontend before display; the backend stores what the service layer receives.

### Approval

Collection: `dashboard_approvals`.

| Field | Type | Notes |
|---|---|---|
| id | string | Prefixed `apr_`. |
| tenant_id | string | |
| action | string | Required, ≤120 chars. |
| resource_type, resource_id | string\|null | |
| requested_by | string | Principal id of the requester. |
| status | string | `pending` \| `approved` \| `denied` \| `revoked`. |
| reason | string | |
| decided_by, decided_at | string\|null | |
| expires_at | string\|null | |
| metadata | object | {}. |
| created_at, updated_at | string | |

Lifecycle: requested → pending → {approved, denied} → (revoked from approved).
Requesters cannot approve their own requests unless they hold the `owner`
role.  Decisions are final: approved/denied/revoked records cannot be
re-decided (409).

### Permission policy

Policies live in the existing `AuthorizationEngine` (reused) and are exposed
via `/api/v1/permissions/policies`.  Each policy: `action` → (`allow`\|`ask`\|`deny`, scopes).  `api.credential` is immutable through the dashboard API.

### Connection

Collection: `dashboard_connections`.

| Field | Type | Notes |
|---|---|---|
| id | string | Prefixed `conn_`. |
| tenant_id | string | |
| name | string | Required, 1–200 chars. |
| provider | string | Required, ≤120 chars. |
| category | string | Default "custom". |
| status | string | `configured` \| `connected` \| `error` \| `disabled`. |
| credential_ref | string\|null | Must start with `vault:` or `keyring:`. |
| config | object | {}; secret-looking keys are rejected. |
| last_checked_at | string\|null | |
| created_at, updated_at | string | |

Lifecycle: create → update → test (updates `status`/`last_checked_at`) →
delete.  No credential values are stored or returned.

### Usage record

Collection: `dashboard_usage`.

| Field | Type | Notes |
|---|---|---|
| id | string | Prefixed `use_`. |
| tenant_id | string | |
| provider | string | Required, ≤120 chars. |
| model | string | Required, ≤200 chars. |
| prompt_tokens | integer | Default 0. |
| completion_tokens | integer | Default 0. |
| total_tokens | integer | prompt + completion. |
| cost_usd | number | Default 0.0 (recorded value, never invented). |
| recorded_at | string | |
| metadata | object | {}. |
| created_at, updated_at | string | |

Lifecycle: create only (append-only usage log).  Summaries are computed on
read.

### Settings

Collection: `dashboard_settings`.  One record per tenant, `id == tenant_id`.

| Field | Type | Notes |
|---|---|---|
| tenant_id | string | Also the record id. |
| display_name | string | Default "". |
| default_workspace_id | string\|null | Must reference an existing workspace. |
| approval_mode | string | `allow` \| `ask` \| `deny`. |
| audit_retention_days | integer | 1–3650. |
| notifications | object | {}. |
| feature_flags | object | {}. |
| updated_at | string | |

Lifecycle: get (creates defaults on first read) → update.

### Event

Collection: `dashboard_events`.  Append-only log emitted by every mutating
service operation.

| Field | Type | Notes |
|---|---|---|
| id | string | Prefixed `evt_`. |
| tenant_id | string | |
| type | string | e.g. `business.created`, `approval.approved`, `execution.completed`. |
| resource_type, resource_id | string\|null | |
| actor | string\|null | Principal id. |
| payload | object | {}. |
| created_at, updated_at | string | |

### Audit record

Collection: `audits` (reused, append-only repository).

| Field | Type | Notes |
|---|---|---|
| id | string | Prefixed `audit_`. |
| tenant_id | string | |
| action | string | |
| actor | string\|null | |
| target_type, target_id | string\|null | |
| metadata | object | Content-free: identifiers and outcomes only. |
| created_at | string | |

### Idempotency key

Collection: `idempotency_keys`.

| Field | Type | Notes |
|---|---|---|
| id | string | SHA-256 of `tenant\|principal\|key`. |
| tenant_id | string | |
| principal_id | string | |
| key_hash | string | SHA-256 of the idempotency key. |
| request_fingerprint | string | SHA-256 of method+path+body. |
| status_code | integer | |
| response | object | The stored response envelope. |
| created_at, updated_at | string | |

## Indexes and integrity

Collections are small JSON files; reads filter in memory by `tenant_id`.  No
cross-collection foreign keys are enforced by storage; services validate
references (business/workspace membership, project existence, active
memberships) and return 404/409 accordingly.  Storage integrity is verified
via `verify_integrity()` / `doctor_check()` and exposed through
`GET /observability`.

## Relationships

```
tenant
├─ businesses (tenant_id)
├─ workspaces (tenant_id)
├─ memberships (tenant_id, workspace_id)
├─ projects (tenant_id, business_id, workspace_id)
├─ context packages (tenant_id)
├─ workflows (tenant_id, project_id)
├─ executions (tenant_id, workflow_id)
├─ approvals (tenant_id)
├─ connections (tenant_id)
├─ usage records (tenant_id)
├─ settings (tenant_id == id)
├─ events (tenant_id)
├─ audit records (tenant_id)
└─ agents (tenant_id via project or directly)
```

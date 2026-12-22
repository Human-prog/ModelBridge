# Frontend Integration Contract

This is the stable contract between the ModelBridge dashboard frontend and the
versioned backend (`/api/v1`).  A frontend developer should be able to read
this document, import the generated TypeScript types, initialize a client,
authenticate, and drive the dashboard without ever reading Python code.

## Where the contract lives

- `src/modelbridge/dashboard_api/schemas.py` — Pydantic v2 request/response
  schemas (the authoritative Python definition).
- `src/modelbridge/dashboard_api/openapi.json` — OpenAPI 3.1 document generated
  from the route table and schemas (regenerated with
  `scripts/dashboard-api/generate_contract_types.py`).
- `src/modelbridge/dashboard_api/types.ts` — TypeScript interfaces generated
  from the OpenAPI schemas.
- `scripts/dashboard-api/generate_contract_types.py` — codegen script; re-run
  whenever routes or schemas change.
- `docs/dashboard/API_EXAMPLES.md` — worked request/response examples.

## Base path and transport

- Base path: `/api/v1` on the ModelBridge API host (loopback `127.0.0.1:8765`
  by default; remote access requires explicit opt-in).
- Transport: HTTPS or HTTP over TCP, JSON request/response bodies.
- No WebSocket or custom protocol is required; real-time updates use polling
  against `/events` (see `docs/dashboard/REALTIME_EVENTS.md`).

## Request envelope

All requests are `Content-Type: application/json`.  Mutating endpoints accept
the idempotency header:

| Header | Purpose |
|---|---|
| `Idempotency-Key` | Client-generated key (1–200 chars).  Identical retries of a successful mutation replay the stored response instead of re-executing. |
| `X-Request-ID` | Optional client correlation id (echoed on the response). |
| `X-Tenant-ID` / `X-Tenant-Slug` | Tenant resolution (defaults resolved by the server). |
| `Authorization: Bearer <token>` | Required for remote (non-loopback) clients. |
| `X-TOTP` | Required when 2FA is enabled for remote clients. |

## Response envelope

List responses:

```json
{
  "data": [ ... ],
  "pagination": {
    "limit": 50,
    "offset": 0,
    "total": 123,
    "has_more": true,
    "next_cursor": "ey..."
  },
  "request_id": "req_..."
}
```

Single-resource responses:

```json
{
  "data": { ... },
  "request_id": "req_..."
}
```

Deletion responses:

```json
{
  "data": { "deleted": true, "id": "..." },
  "request_id": "req_..."
}
```

Error responses (all failures, including 4xx and 500):

```json
{
  "error": {
    "code": "RESOURCE_NOT_FOUND",
    "message": "Business 'biz-123' not found",
    "request_id": "req_...",
    "details": { "id": "biz-123" }
  }
}
```

Internal stack traces and credential material are never included.

## Collection behaviors

Every list endpoint supports:

- `limit` (1–200, default 50) and `offset` (≥ 0), or a `cursor` returned by a
  previous page's `pagination.next_cursor`.
- `sort=<field>` (prefix `-` for descending; default `-created_at`) and
  `order=asc\|desc`.
- `q=<text>` — case-insensitive search over the endpoint's searchable fields.
- `filter[<field>]=<value>` — repeatable equality filters (OR within a field,
  AND across fields).

Responses are sorted server-side before paging.

## Resource reference

| Resource | Create | Read | List | Update | Delete | Auth |
|---|---|---|---|---|---|---|
| Businesses | POST /businesses | GET /businesses/{id} | GET /businesses | PATCH /businesses/{id} | DELETE /businesses/{id} | member+ |
| Workspaces | POST /workspaces | GET /workspaces/{id} | GET /workspaces | PATCH /workspaces/{id} | DELETE /workspaces/{id} | member+ |
| Members | POST /members | GET /members/{id} | GET /members | PATCH /members/{id} | DELETE /members/{id} | owner+ |
| Workspace members | POST /workspaces/{id}/members | — | GET /workspaces/{id}/members | PATCH /workspaces/{id}/members/{member_id} | DELETE ... | admin+ |
| Projects | POST /projects | GET /projects/{id} | GET /projects | PATCH /projects/{id} | DELETE /projects/{id} | member+ |
| Integrations | POST /integrations | GET /integrations/{id} | GET /integrations | PATCH /integrations/{id} | DELETE /integrations/{id} | admin+ |
| Providers | — | — | GET /providers | — | — | viewer |
| Models | — | — | GET /models | — | — | viewer |
| Agents | POST /agents | GET /agents/{id} | GET /agents | PATCH /agents/{id} | DELETE /agents/{id} | member+ |
| Agent heartbeat | POST /agents/{id}/heartbeat | — | — | — | — | member |
| Workforce | — | GET /workforce | — | — | — | viewer |
| Context packages | POST /context/packages | GET /context/packages/{id} | GET /context/packages | — | DELETE /context/packages/{id} | member+ / admin delete |
| Workflows | POST /workflows | GET /workflows/{id} | GET /workflows | PATCH /workflows/{id} | DELETE /workflows/{id} | member+ / admin delete |
| Executions | POST /executions | GET /executions/{id} | GET /executions | POST /executions/{id}/transition | DELETE /executions/{id} | member+ |
| Approvals | POST /approvals | GET /approvals/{id} | GET /approvals | POST /approvals/{id}/{approve,deny,revoke} | DELETE /approvals/{id} | member+ / admin decisions |
| Permission policies | — | — | GET /permissions/policies | PUT /permissions/policies/{action} | — | owner+ |
| Connections | POST /connections | GET /connections/{id} | GET /connections | PATCH /connections/{id} | DELETE /connections/{id} | admin+ |
| Connection test | POST /connections/{id}/test | — | — | — | — | admin |
| Audit | POST /audit | GET /audit/{id} | GET /audit | — | — | admin+ / viewer read |
| Observability | — | GET /observability | — | — | — | viewer |
| Usage records | POST /usage/records | — | GET /usage/records | — | — | member+ |
| Usage summary | — | GET /usage/summary | — | — | — | viewer |
| Settings | — | GET /settings | — | PATCH /settings | — | admin+ |
| Events | — | GET /events/{id} | GET /events | — | — | viewer |

Roles: `viewer` < `member` < `admin` < `owner`; default-deny.

## Client sketch

`src/modelbridge/dashboard_api/types.ts` contains generated interfaces
(`BusinessOut`, `ProjectOut`, `AgentOut`, `ApprovalOut`, …) plus
`ListEnvelope<T>` and `ErrorDetail`.  A minimal client:

```ts
import type { BusinessOut, ListEnvelope } from "./types";

class DashboardClient {
  constructor(private baseUrl = "/api/v1", private token?: string) {}

  async getBusinesses(): Promise<ListEnvelope<BusinessOut>> {
    const res = await fetch(`${this.baseUrl}/businesses`, {
      headers: this.headers(),
    });
    if (!res.ok) throw await this.error(res);
    return res.json();
  }

  private headers(): HeadersInit {
    const h: HeadersInit = { "Content-Type": "application/json" };
    if (this.token) h["Authorization"] = `Bearer ${this.token}`;
    return h;
  }

  private async error(res: Response): Promise<Error> {
    const body = (await res.json().catch(() => ({}))) as {
      error?: { code: string; message: string };
    };
    return new Error(body.error?.message ?? `HTTP ${res.status}`);
  }
}
```

Loopback clients do not need a token; remote clients obtain one through the
existing auth flows (see `docs/dashboard/AUTHENTICATION_CONTRACT.md`).

## Versioning

The API version is `v1`.  Backward-compatible changes are made within `v1`;
incompatible changes introduce `/api/v2/` alongside it.  The OpenAPI document
is regenerated on every contract change and checked into the repo.

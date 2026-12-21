# Dashboard Backend Requirements

This document defines the backend requirements for the ModelBridge dashboard
and the status of each requirement against the implemented versioned API
(`/api/v1`).  It is the source of truth for what the eventual frontend may
rely on.  The backend is implemented in `src/modelbridge/dashboard_api/`
and mounted on the existing `LocalAPIServer` without touching any legacy
`/api/*` routes.

## Requirement status key

- **Implemented** — endpoint, schema, authorization, and tests exist.
- **Partial** — read surface exists; write or real-time surface is limited.
- **Not implemented** — no backend contract yet.

## Dashboard requirements matrix

| Dashboard section | Required resources | Required APIs | Real-time updates | Authorization | Status |
|---|---|---|---|---|---|
| Overview | businesses, workspaces, projects, agents, workflows, executions, approvals, integrations, audit events, usage, health | `GET /overview` | Yes (poll `/events`) | Business (tenant) | Implemented |
| Businesses | business records, memberships | `GET/POST/PATCH/DELETE /businesses` | Optional | Account / tenant | Implemented |
| Workspaces | workspace records, memberships | `GET/POST/PATCH/DELETE /workspaces`, `.../workspaces/{id}/members` | Optional | Tenant / admin | Implemented |
| Projects | project records, lifecycle stage | `GET/POST/PATCH/DELETE /projects` | Optional | Business | Implemented |
| Integrations | catalog descriptors, enabled states, health | `GET/POST/PATCH/DELETE /integrations`, `POST /integrations/{id}/test` | Yes (poll `/events`) | Business / admin | Partial |
| Models and providers | provider cards, model registry | `GET /providers`, `GET /models` | Yes (poll) | Business | Partial |
| Agents | agent records, health, heartbeat | `GET/POST/PATCH/DELETE /agents`, `POST /agents/{id}/heartbeat`, `GET /workforce` | Yes | Business | Implemented |
| Workforce | agent teams, health counts | `GET /workforce` | Yes | Business | Partial |
| Context | context packages, content hash, provenance | `GET/POST/DELETE /context/packages` | Optional | Scoped / tenant | Implemented |
| Workflows | definitions, steps, status | `GET/POST/PATCH/DELETE /workflows` | Yes | Business | Implemented |
| Execution | execution records, state machine | `GET/POST/DELETE /executions`, `POST /executions/{id}/transition` | Yes | Business | Implemented |
| Approvals | approval requests, decisions | `GET/POST/DELETE /approvals`, `POST /approvals/{id}\|approve\|deny\|revoke` | Yes | Business | Implemented |
| Permissions | authorization policies, effective grants | `GET /permissions/policies`, `PUT /permissions/policies/{action}`, `GET /permissions/effective` | Optional | Administrative | Partial |
| Business connections | connection records, credential refs | `GET/POST/PATCH/DELETE /connections`, `POST /connections/{id}/test` | Yes | Business / admin | Partial |
| Audit | append-only audit records | `GET/POST/DELETE /audit`, `GET /audit/{id}` | Optional | Business | Implemented |
| Observability | health, metrics, storage integrity | `GET /observability`, `GET /health` | Yes | Administrative | Implemented |
| Usage and cost | usage records, summaries | `GET/POST /usage/records`, `GET /usage/summary` | Optional | Business | Partial |
| Settings | tenant settings | `GET/PATCH /settings` | Optional | Account / business | Implemented |
| Events | append-only event log | `GET /events`, `GET /events/{id}` | Yes | Business | Implemented |

## Functional requirements implemented

- **Consistent API layer**: versioned REST at `/api/v1/`, uniform request/response
  envelopes, uniform error envelope (`{ error: { code, message, request_id,
  details } }`).
- **Authentication**: loopback principal for trusted local clients; bearer
  session tokens for remote clients; principal carries no credential material.
- **Authorization**: default-deny, role-based (viewer < member < admin < owner),
  enforced server-side on every protected route; explicit tenant membership
  checks; cross-tenant isolation verified by tests.
- **Validation**: Pydantic v2 request schemas with `extra="forbid"`; unknown
  fields rejected with `422 VALIDATION_FAILED`.
- **Pagination/filtering/sorting/search**: `limit`, `offset`, `cursor`,
  `filter[field]`, `sort`, `order`, `q` on every list endpoint.
- **Stable IDs**: UUID4-based identifiers; `created_at` / `updated_at` on
  every record; timestamps are ISO-8601 UTC.
- **Idempotency**: `Idempotency-Key` header on mutating methods; identical
  retries replay the stored response.
- **Correlation**: `X-Request-ID` request/response header; audit records and
  events carry actor, target type/target id, and timestamps.
- **Audit logging**: every mutating service operation writes an audit record
  and a durable dashboard event; audit metadata is content-free (identifiers
  and outcomes only, no secrets).
- **Secret handling**: configuration fields named like secrets
  (`api_key`, `password`, `token`, `secret`, `client_secret`, …) are rejected;
  connections carry a non-secret `credential_ref` (`vault:` or `keyring:`) only.
- **Tenancy**: every dashboard resource carries `tenant_id`; reads are
  tenant-scoped and never return another tenant's data.

## Non-functional requirements

- Loopback-only deployment by default (preserved from the legacy server);
  remote access requires explicit opt-in and bearer authentication.
- Rate limiting applies to remote principals on `/api/v1`.
- Request signing (if configured) applies to `/api/v1` just like legacy routes.
- CORS allows only explicitly configured origins; never reflects `*`.
- No credentials, tokens, or secret values appear in API responses or events.

## Requirements not yet implemented

| Section | Gap |
|---|---|
| Integrations | OAuth/credential exchange flows, connector invocation, execution/error history, disconnect/revoke lifecycle. |
| Models and providers | Provider configuration CRUD, model registration, default/fallback routing configuration. |
| Workforce | Team/delegation entities, role-based task assignment beyond agent health counts. |
| Permissions | Full ALLOW/ASK/ASK enrollment UI surface; v1 exposes policy CRUD over the existing engine. |
| Business connections | Explicit B2B provider/consumer approval flow, shared capability registration. |
| Usage and cost | Real provider cost metadata, measured-vs-estimated distinction, quota alerts. |

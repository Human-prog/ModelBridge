# Feature Completion Matrix

Per-dashboard-section readiness for frontend development.  A section is
**READY FOR FRONTEND** only when its API contract, backend behavior,
authorization, and tests are in place.

## Readiness key

- **READY FOR FRONTEND** — contract implemented, authorized, tested.
- **PARTIALLY READY** — read surface implemented; writes/events/real-time
  limited or not yet connected.
- **NOT IMPLEMENTED** — no backend contract yet.
- **BLOCKED** — contract exists but depends on work outside this mission.

## Matrix

| Dashboard section | Status | Backend contract | Notes |
|---|---|---|---|
| Overview | READY FOR FRONTEND | `GET /overview`, `GET /health`, `GET /events` | Aggregated snapshot: counts, execution status, agent health, pending approvals, enabled integrations, recent activity, health. |
| Businesses | READY FOR FRONTEND | `GET/POST/PATCH/DELETE /businesses` | Full lifecycle, tenant isolation, delete guards. |
| Workspaces | READY FOR FRONTEND | `GET/POST/PATCH/DELETE /workspaces`, members endpoints | Full lifecycle, membership roles, last-owner protection. |
| Projects | READY FOR FRONTEND | `GET/POST/PATCH/DELETE /projects` | Lifecycle stages, business/workspace linking, delete guards. |
| Integrations | PARTIALLY READY | `GET/POST/PATCH/DELETE /integrations`, `POST /test` | Catalog, enabled states, health, test. Missing: OAuth flows, invocation, execution history, disconnect/revoke. |
| Models / Providers | PARTIALLY READY | `GET /providers`, `GET /models` | Read-only listing from registry/catalog. Missing: provider configuration, model registration, routing defaults. |
| Agents | READY FOR FRONTEND | `GET/POST/PATCH/DELETE /agents`, heartbeat, workforce | Full lifecycle, tenant scoping, heartbeat, health summary. |
| Workforce | PARTIALLY READY | `GET /workforce` | Agent health totals. Missing: teams, delegation, task assignment entities. |
| Context | READY FOR FRONTEND | `GET/POST/DELETE /context/packages` | CRUD, content hash, provenance, content excluded from lists. |
| Workflows | READY FOR FRONTEND | `GET/POST/PATCH/DELETE /workflows` | Definitions with steps, active-execution delete guard. |
| Execution | READY FOR FRONTEND | `GET/POST/DELETE /executions`, transition | Persistent state machine, terminal states, invalid transitions rejected. |
| Approvals | READY FOR FRONTEND | `GET/POST/DELETE /approvals`, approve/deny/revoke | Server-side decisions, requester self-approval block, replay protection. |
| Permissions | PARTIALLY READY | `GET/POST/PATCH/DELETE /permissions/policies`, `GET /permissions/effective` | Policy CRUD over existing engine; `api.credential` immutable. Missing: ALLOW/ASK/DENY enrollment UI surface. |
| Business connections | PARTIALLY READY | `GET/POST/PATCH/DELETE /connections`, `POST /test` | CRUD, credential_ref-only, health test. Missing: B2B approval flow, shared capabilities. |
| Audit | READY FOR FRONTEND | `GET/POST/DELETE /audit` | Append-only, actor/target metadata, content-free. |
| Observability | READY FOR FRONTEND | `GET /observability`, `GET /health` | Health, metrics, storage integrity, integration health, event totals. |
| Usage / Cost | PARTIALLY READY | `GET/POST /usage/records`, `GET /usage/summary` | Recorded usage and summaries. Missing: provider cost metadata, measured-vs-estimated, quota alerts. |
| Settings | READY FOR FRONTEND | `GET/PATCH /settings` | Tenant settings with validation. |
| Events | READY FOR FRONTEND | `GET /events`, `GET /events/{id}` | Durable polling log with cursor recovery. |

## Summary

- READY FOR FRONTEND: 13 sections
- PARTIALLY READY: 7 sections
- NOT IMPLEMENTED: 0 sections
- BLOCKED: 0 sections

## Known limitations

1. Integration catalog reachability is descriptor metadata only; `connected`
   status reflects the last connector health check, not a live subscription.
2. Usage cost values are whatever the caller records; the backend does not
   compute provider prices.
3. The role model (`viewer/member/admin/owner`) is the v1 dashboard model;
   it maps onto but does not replace the existing `AuthorizationEngine`
   policies.
4. Real-time is polling-based; see `docs/dashboard/REALTIME_EVENTS.md`.
5. Two external items are BLOCKED for the overall product (not this mission):
   public frontend deployment (duplicate Cloudflare Workers) and D1
   waitlist data — documented separately and outside the backend scope.

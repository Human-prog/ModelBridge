# ModelBridge — Backend Capability Assessment (Phase 3)

**Status:** COMPLETED (repository-backed assessment; no features claimed without verification)
**Target:** `src/modelbridge/api/server.py` (LocalAPIServer, ~1,220 lines) + CLI/platform/provider modules
**Served at:** http://127.0.0.1:8765 (loopback-only); dashboard at :8766
**Date:** 2026-12-03
**Method:** read the full API server request-handler routing (do_GET/do_POST) and LocalAPIServer class; searched repo for database/migration/worker/persistence code — none found

---

## How to read this report

- **Implemented:** endpoint exists and is backed by real code (verified by reading server.py).
- **Partial:** endpoint exists but is in-memory only (no persistence, no execution engine, state lost on restart).
- **Frontend-only:** dashboard has a nav route/page for it, but there is no matching backend endpoint or the route-view section is missing.
- **Missing:** no endpoint and no backend support; identified as a gap.

---

## API surface (verified from source)

**GET endpoints:**
`/health`, `/healthz`, `/`, `/api/status`, `/api/providers`, `/api/platforms`, `/api/models`, `/v1/models`, `/api/diagnostics`, `/api/audit`, `/api/agents`, `/api/context/packages`, `/api/context/transfers`, `/api/context/archives`, `/api/context/transformations`, `/api/workflows`, `/api/integrations`, `/api/permissions`, `/api/notifications`, `/api/workspaces`, `/api/analytics/metrics`, `/api/analytics/cost`, `/api/switch/preview`

**POST endpoints:**
`/api/add-key` (returns HTTP 410 — plaintext credential API **removed**), `/api/agents` (register_agent), `/api/context/packages` (create_context_package), `/api/context/transfers` (create_context_transfer), `/api/workflows` (create_workflow), `/api/integrations` (register_integration), `/api/switch/approve`, `/v1/chat/completions` (streaming)

**Notable absence:** no workflow execute/pause/resume/cancel/checkpoints, no agent heartbeat/health/task-assignment endpoints, no context transform/compress/filter endpoint, no permission evaluation/revocation endpoint, no notification/workspace/create endpoints.

---

## Capability inventory

### A. Implemented (real backend code)

| Capability | Endpoints | Notes |
|---|---|---|
| Local API server | `/health`, `/healthz`, `/`, all above | `ThreadingHTTPServer` on a background thread; loopback-only by default |
| Authentication | `authorize()` | Loopback is token-free; non-loopback requires `--allow-remote` + bearer token (`MODELBRIDGE_API_TOKEN`) and refuses to bind otherwise |
| Health / status | `/health`, `/api/status` | `/health` → `{"status":"ok"}`; `/api/status` → full status document |
| Provider registry & cards | `/api/providers` | Identity metadata only; `discover()` deliberately NOT called (local-first, no network probes) |
| Model discovery & list | `/v1/models`, `/api/models` | Bounded 2s provider discovery; durable `ModelRegistry` (file-based) for stored models; stale/reason tracking |
| Platform detection & cards | `/api/platforms` | `describe()` + `detect()` per platform; opencode detected, openclaw available |
| OpenAI-compatible chat | `/v1/chat/completions` | Streaming (SSE) chat completions routed through the ModelBridge routing engine |
| Switch preview / approve | `/api/switch/preview`, `/api/switch/approve` | Transaction-backed config switch (provider/model/platform) with outcome payload |
| Diagnostics | `/api/diagnostics` | Content-free diagnostics document; includes provider/platform cards + registry stats |
| Audit logging | `/api/audit` + `AuditExtension` | Content-free request auditing to a file (`audit_path`); `log_routing_decision` used by model listing |
| Metrics | `/api/analytics/metrics` | `MetricTracker` request outcomes; explicitly **process-local, in-memory, resets on restart** |
| Cost estimation | `/api/analytics/cost` | Planning estimates from `_TOKEN_PRICING` per 1K tokens; labeled estimates only |
| Agent registration + list | `POST /api/agents`, `GET /api/agents` | `register_agent()` stores into in-memory `_agents` dict |
| Workflow create + list | `POST /api/workflows`, `GET /api/workflows` | `create_workflow()` stores into in-memory `_workflows` dict |
| Integration registration + list | `POST /api/integrations`, `GET /api/integrations` | `register_integration()` stores into in-memory `_integrations` dict |
| Context packages + transfers | `POST /api/context/packages`, `POST /api/context/transfers`, GET list | `create_context_package` / `create_context_transfer` into in-memory lists |
| Context archives / transformations | `GET /api/context/archives`, `GET /api/context/transformations` | List-only (no create/transform endpoint) |
| Permissions | `GET /api/permissions` | List only (in-memory `_permissions`) |
| Notifications | `GET /api/notifications` | List only (in-memory `_notifications`) |
| Workspaces | `GET /api/workspaces` | Default workspace only (hard-coded `[{"id":"default","name":"Default Workspace"}]`) |

### B. Partially implemented (in-memory, no persistence / no execution)

All v1.0.0 feature registries are declared as plain Python dicts/lists (`_agents`, `_workflows`, `_integrations`, `_context_packages`, `_context_transfers`, `_context_archives`, `_transformations`, `_notifications`, `_workspaces`, `_permissions`) with the source comment **"In-memory registries for v1.0.0 features."**

- **Agents:** register + list only. No heartbeat, health check, task assignment, availability, failure reporting, or communication events.
- **Workflows:** create + list only. **No execution engine** — no run/pause/resume/cancel/checkpoints/approval-gate/failure-handling/retry endpoints. Execution IDs, lifecycle, dependency resolution, and agent assignment do not exist in the backend.
- **Context transformation:** archives/transformations are list-only. No transform, compress, filter, validate, versioning, or provenance endpoints.
- **Permissions:** list only. No allow/deny/approval policy evaluation, no temporary grants, no revocation, no permission-audit events, no enforcement (frontend visibility is not authorization).
- **Metrics / cost:** in-memory only, reset on restart; cost figures are planning estimates, not actuals.

### C. Frontend-only (dashboard UI without a matching backend)

- **Capabilities** — nav link `#capabilities` has no `route-capabilities` section (empty page; see MQ-001).
- **Credentials** — nav link `#credentials` has no section; the backend credential API (`/api/add-key`) was intentionally removed (HTTP 410). Credentials are managed via the `modelbridge credential store` CLI, not the dashboard.
- **API** — nav link `#api` has no `route-api` section (empty page).
- **system-health** — nav links to `#system-health` but the section id is `route-health` (ID mismatch; empty page).
- **audit-logs** — nav link `#audit-logs` has no section (empty page); audit data exists at `/api/audit` but is not surfaced on a dedicated route.
- **Light theme** — not implemented (only Dark — Midnight / Dark — Ink).
- **Context transformation engine** UI and **workflow execution** UI have no backend endpoints.

### D. Missing (gaps to plan)

- Workflow execution engine (run/pause/resume/cancel/checkpoints/approval gates/retry)
- Agent lifecycle & execution tracking (heartbeat, health, task assignment, runtimes: Hermes/OpenCode/custom)
- Context transformation/compression engine (structured context, provenance, versioning)
- Execution observability (OpenTelemetry foundation, traces, timelines, error tracking)
- Permission enforcement engine (project/agent/integration/capability allow/deny/approval, revocation, audit events)
- Persistence layer (database + migrations) for all v1.0.0 in-memory registries
- Background worker / job queue for async execution
- Multi-runtime agent adapters

---

## Architectural limitations (verified)

- **Single-process, in-memory state** for agents/workflows/integrations/context/permissions/notifications/workspaces — lost when the API process restarts. Only the model registry and audit log are file-durable.
- **No database, no migrations, no background worker/job queue** anywhere in the repo (searched `*.py` for sqlite/migration/worker/persistence — none).
- **Loopback-only by default** — remote binding is opt-in (`--allow-remote`) and requires a bearer token; this is a deliberate security control and should not be weakened.
- **Metrics are process-local and non-persistent** (reset on restart); cost is estimated, not actual.
- **No agent runtime adapters** — the backend has no concept of Hermes/OpenCode/custom runtimes.

---

## What works today / what remains unavailable

**Works today:** API + dashboard on production ports (loopback-only), health/status, provider/model/platform discovery and cards, durable model registry with stale tracking, streaming OpenAI-compatible chat completions, switch preview/approve, diagnostics, content-free audit logging, in-memory metrics/cost estimates, agent/workflow/integration/context CRUD (list/create) as in-memory stores.

**Remains unavailable (no backend):** workflow execution, agent lifecycle/execution tracking, context transformation/compression, permission enforcement, execution observability, persistence, background execution, multi-runtime adapters, light theme.

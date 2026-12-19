# ModelBridge — Development Roadmap (Phase 4)

**Status:** COMPLETED (combines Phases 1–3 findings; priorities per assignment)
**Source reports:** docs/PRODUCTION_VERIFICATION.md, docs/FRONTEND_QA_REPORT.md, docs/BACKEND_CAPABILITY_ASSESSMENT.md
**Date:** 2026-12-03
**Constraint:** no unrealistic completion dates; milestones have measurable completion criteria; existing frontend architecture and startup mechanism preserved; no public exposure, no router port forwarding, no weakened security

---

## Prioritized capability scores

| # | Capability | User value | Differentiation | Technical complexity | Dependencies | Risk | Priority |
|---|---|---|---|---|---|---|---|
| 1 | Production deployment reliability (pid file, clean startup on 8765/8766) | High | — | Low | None | Low | 1 |
| 2 | Critical frontend QA corrections (dangling nav routes MQ-001) | Medium | — | Low | None | Low | 2 |
| 3 | Workflow execution foundation (execute/pause/resume/cancel/checkpoints) | High | High | High | Persistence layer | Medium | 3 |
| 4 | Agent lifecycle & execution tracking (heartbeat, health, runtimes) | High | High | High | Persistence + #3 | Medium | 4 |
| 5 | Context transformation engine (transform/compress/filter/provenance) | Medium | Very High | Medium | Persistence | Low | 5 |
| 6 | Execution observability (OpenTelemetry optional, traces, timelines) | Medium | Medium | Medium | #3/#4 | Low | 6 |
| 7 | Advanced permission enforcement (allow/deny/approval/revocation/audit) | High | High | Medium | Persistence | Medium | 7 |

Dependency note: persistence (database + migrations) is a prerequisite for #3–#7 but is not scored as a standalone user-facing feature; it is folded into the "Next development milestone."

---

## Milestone 1 — Immediate fixes (no new backend features)

**Goal:** make the current production deployment reliable and correct the frontend QA defects; do not introduce new backend contracts.

**Items:**
1.1 Production deployment reliability
- Confirm the normal `modelbridge serve` CLI writes `config_dir/server.pid` and binds 127.0.0.1:8765 (API) + 127.0.0.1:8766 (Dashboard).
- Document the running-instance caveat: the instance currently serving 8765/8766 (PID 19240) was launched via `uv`/mb-venv outside the normal CLI and writes no `server.pid`; do not terminate it, do not start a second instance on the same ports.
- Keep loopback-only default; remote binding remains opt-in (`--allow-remote` + bearer token). Do not expose publicly or use router port forwarding.

1.2 Critical frontend QA corrections
- Fix MQ-001: add the missing `route-capabilities`, `route-system-health` (or retarget the nav link to `#health`), `route-credentials`, `route-audit-logs`, `route-api` sections, or remove/disable the dangling nav links. (P2)
- Fix MQ-004: confirm each async route (agents, context-packages, transfers, workflows, integrations, permissions, notifications, workspaces, archives, transformations) resolves from "Loading …" to data or a clean empty state; add a load timeout/fallback. (P2)
- MQ-002 (no light theme; theme-toggle behavior) and MQ-003 (command-palette list rendering) are P3 — defer to the next milestone.

**Measurable completion criteria:**
- `modelbridge serve` starts cleanly on 127.0.0.1:8765 + :8766 and writes `config_dir/server.pid`.
- All 22 nav routes render a view (no empty/broken pages).
- Zero JS console errors across full route sweep + theme + viewport changes.
- No horizontal overflow at desktop/tablet/mobile.
- "Approve change" remains disabled until preview (P0 guard preserved).

---

## Milestone 2 — Next development milestone: persistence + workflow execution foundation

**Goal:** add a durable storage layer and the first real backend execution capability (workflows), turning in-memory v1.0.0 registries into persisted, restart-safe state.

**Items:**
2.1 Persistence layer
- Add a database (SQLite is appropriate for single-laptop/VTAM deployment) + migrations for agents, workflows, integrations, context packages/transfers/archives/transformations, permissions, notifications, workspaces.
- Migrate the in-memory registries to read/write through the persistence layer; state survives API restart.

2.2 Workflow execution foundation
- `POST /api/workflows/{id}/execute` → returns an execution ID.
- Execution lifecycle: queued → running → paused → completed/failed/cancelled.
- Task and subtask tracking, dependency resolution, agent assignment (initial: single agent), execution checkpoints.
- Pause, resume, cancellation; failure handling + retry policies; execution history.
- Approval gate hook (integrate with existing `/api/switch/approve` pattern where a switch is part of a workflow).

**Measurable completion criteria:**
- Database + migrations exist; all v1.0.0 registries persist across an API restart.
- A workflow can be created, executed (execution ID returned), paused, resumed, and cancelled via API; state reflected in `GET /api/workflows/{id}`.
- Checkpoints and retry policy observable in execution history.
- No data loss on `modelbridge serve` restart.

---

## Milestone 3 — Medium-term capabilities

**Goal:** agent lifecycle, context transformation, and observability — the core ModelBridge differentiators.

**Items:**
3.1 Agent lifecycle & execution tracking
- Agent registration, runtime identification, availability, health (heartbeat).
- Agent task assignments, failure reporting, communication events, execution history.
- Adapter-based architecture for different runtimes (Hermes, OpenCode, custom); do not assume identical capabilities across runtimes.

3.2 Context transformation engine
- Context package creation, validation, filtering, transformation, compression.
- Context metadata, source/destination compatibility, transfer history, transformation history, versioning, provenance.
- Error handling; structured context representation (task state, relevant files, decisions, constraints, unresolved work).
- Make context portable between agents/model environments without blindly passing full conversation histories.

3.3 Execution observability
- Workflow/agent/task/integration events, execution timelines, error tracking, performance metrics, execution traces, resource usage, cost tracking.
- Evaluate OpenTelemetry as an instrumentation foundation (optional, not mandatory).
- Integrate Langfuse and similar systems without making them mandatory dependencies.
- Keep security audit logs separate from ordinary telemetry.

**Measurable completion criteria:**
- Agents register with a runtime, report heartbeat/health, and receive task assignments via API.
- A context package can be transformed (e.g., compressed/filtered) and transferred between two agents with provenance and versioning recorded.
- Execution traces and timelines are queryable via API; audit log remains a separate, tamper-evident store.

---

## Milestone 4 — Longer-term capabilities

**Goal:** advanced permission enforcement and production-grade operations.

**Items:**
4.1 Permission enforcement
- Project-level, agent-level, integration-level, capability-level permissions.
- Allow/deny/approval policies, permission evaluation, temporary grants, revocation.
- Permission audit events; centralized capability control (e.g., Coordinator→Calendar allowed, Researcher→Calendar denied).
- Never rely on frontend visibility/hidden buttons as authorization.

4.2 Operations & reliability
- Multi-tenant workspaces beyond "default."
- Credential management surface on the dashboard (replacing the removed `/api/add-key` plaintext API, wired to `modelbridge credential store`).
- Backup/restore of the persistence layer; migration path from in-memory v1.0.0 state.

**Measurable completion criteria:**
- A permission allow/deny decision is enforced by the backend (not the frontend) for at least one project/agent/integration combination.
- Revocation takes effect on subsequent API calls.
- Workspaces CRUD (create/list/switch) via API.

---

## What works today vs. what needs backend implementation vs. what should be built next

| Category | Status |
|---|---|
| Works today | API + dashboard on loopback ports 8765/8766; health/status; provider/model/platform cards; durable model registry; streaming chat completions; switch preview/approve; diagnostics; content-free audit logging; in-memory metrics/cost; agent/workflow/integration/context CRUD (in-memory) |
| Fixed in this phase | PRODUCTION_VERIFICATION.md + FRONTEND_QA_REPORT.md + BACKEND_CAPABILITY_ASSESSMENT.md written; no code changes made (baseline preserved) |
| Remains unavailable (no backend) | Workflow execution; agent lifecycle/execution tracking; context transformation/compression; permission enforcement; execution observability; persistence; background execution; multi-runtime adapters; light theme |
| Needs backend implementation | Milestones 2–4 (persistence, workflow engine, agent runtime adapters, context engine, observability, permission enforcement) |
| Should be built next | Milestone 1 immediate fixes (deployment reliability + dangling nav routes), then Milestone 2 (persistence + workflow execution foundation) |

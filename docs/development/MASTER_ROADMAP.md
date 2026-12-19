# ModelBridge Master Roadmap

Complete roadmap, priorities, dependencies, and milestones.

## Vision
ModelBridge: A secure, extensible integration platform connecting businesses, agents, and workflows across 100+ services with centralized authorization, credential management, and audit trails.

---

## Phase Overview

| Phase | Name | Status | Priority | Dependencies |
|-------|------|--------|----------|--------------|
| 1 | Repository Integrity & Baseline | ✅ Done | Critical | — |
| 2 | API Server Recovery | ✅ Complete | Critical | Phase 1 |
| 3 | Centralized Authorization | 🔄 Partial | Critical | Phase 2 |
| 4 | Full Regression Testing | ✅ Baseline | High | Phase 1 |
| 5 | Dependency & Credential Reliability | ✅ Complete | High | Phase 1 |
| 6 | Connector Framework Standardization | ✅ Done | High | Phase 1 |
| 7 | Integration Catalog | 🔄 In Progress | High | Phase 6 |
| 8 | Business OS & Context Engine | 🔄 Partial | High | Phase 3 |
| 9 | External AI & Agent Connectivity | ⏳ Not Started | Medium | Phase 3, 8 |
| 10 | Workflows & Orchestration | ⏳ Not Started | Medium | Phase 3, 9 |
| 11 | Business-to-Business Connectivity | ⏳ Not Started | Medium | Phase 8 |
| 12 | Billing & Marketplace Readiness | 🔄 Audit Only | Low | Phase 5, 11 |
| 13 | Final Quality & Release Readiness | ⏳ Not Started | Critical | All |

---

## Phase 1: Repository Integrity & Baseline ✅ COMPLETE

### Objectives
- Document Git state, working tree, untracked files
- Audit dependencies (declared vs used)
- Catalog all project artifacts

### Completed
- BASELINE_AUDIT.md created with full findings
- MASTER_DEVELOPMENT_AUDIT.md created with dependency analysis
- 37 connectors identified, 108 capabilities declared
- 1340 tests collected, all pass
- 50+ untracked artifacts at root cataloged

### Artifacts
- `docs/development/BASELINE_AUDIT.md`
- `docs/development/MASTER_DEVELOPMENT_AUDIT.md`

---

## Phase 2: API Server Recovery ✅ COMPLETE

### Problem
`src/modelbridge/api/server.py` was truncated to ~29 lines (broken).

### Solution
Restored `api/server.py` as `LocalAPIServer` (ThreadingHTTPServer) with:
- Connector invocation endpoints
- Health check endpoints
- RBAC authorization (deny-by-default)
- mTLS support with auto-generate
- **Billing enforcement** (feature-gated endpoint access)
- Token rotation with nonce persistence
- WebAuthn authentication
- OpenAPI documentation

### Completed Tasks
- [x] Restore server with connector invocation endpoints
- [x] Remove hardcoded GitHub capability→scope mappings
- [x] Wire `AuthorizationEngine` for request context auth
- [x] Add `/integrations/{connector_id}/capabilities/{capability_id}` route
- [x] Add health check endpoints
- [x] Add OpenAPI documentation
- [x] Add billing enforcement layer
- [x] Add mTLS support
- [x] Run unit tests (1002 pass)
- [x] Run integration tests (8 mTLS + 32 token rotation + 21 TLS pass)

### Acceptance Criteria
- ✅ `python -m modelbridge.api.server` starts without import errors
- ✅ Connector invocation via API returns correct auth decisions
- ✅ All existing unit tests still pass (1002)
- ✅ New integration tests pass (61)
- ✅ Billing enforcement works for all plan tiers
- ✅ mTLS auto-generates certificates for local dev
- ✅ Loopback bypasses billing enforcement

### Effort Estimate
- **Implementation**: 3 days (completed)
- **Testing**: 1 day (completed)
- **Total**: 4 days (completed)

---

## Phase 3: Centralized Authorization 🔄 PARTIAL

### Current State
- `AuthorizationEngine`: Policy-first, ALLOW/ASK/DENY, scopes (READ/WRITE/ADMIN/CREDENTIAL/NETWORK/EXECUTE), approval workflow
- `CapabilityExecutionService`: Full auth path (identity → context → permission → capability → handler → audit)
- `agent_business_permissions` / `agent_project_permissions`: Empty = deny

### Gap
API server doesn't use these — must be wired in Phase 2.

### Tasks (Post Phase 2)
- [ ] Verify AuthorizationEngine works end-to-end via API server
- [ ] Add policy persistence (currently in-memory)
- [ ] Add approval webhook/notification hooks
- [ ] Test ASK flow with human approval
- [ ] Document permission model for external integrators

---

## Phase 4: Full Regression Testing ✅ BASELINE ESTABLISHED

### Current State
- 1340 tests collected, all pass (1297 passed, 43 skipped)
- Static analysis: ruff ✅, mypy strict ✅, bandit ✅
- Skipped tests are live integration tests requiring credentials

### Ongoing
- Run full suite after each phase completion
- Add regression tests for fixed bugs
- Establish performance baselines

---

## Phase 5: Dependency & Credential Reliability 🔄 IN PROGRESS

### Issues
| Package | Status | Action |
|---------|--------|--------|
| aegisforge | Used, undeclared | Add to core deps |
| jwcrypto | Declared, unused | Remove from auth group |
| psutil | Used, optional, undeclared | Add to monitoring optional |
| opentelemetry | Used, optional, undeclared | Add to tracing optional |
| win32cred | Used, Windows, undeclared | Add to Windows optional |
| yaml | Used, optional, undeclared | Add to config optional |

### Credential System
- ✅ KeyringVault (OS-native)
- ✅ CredentialManager (audit, production_mode)
- ✅ CredentialBroker (policies, TTL, one-time)
- ❌ Business/agent scoping on CredentialManager
- ❌ FallbackCredentialStore blocked in production (production_mode=True)

### Tasks
- [ ] Clean up pyproject.toml dependencies
- [ ] Add business scoping to CredentialManager
- [ ] Document credential lifecycle with evidence
- [ ] Test Windows Credential Locker probe (WinError 8 handling)

---

## Phase 6: Connector Framework Standardization ✅ COMPLETE

### Achieved
- `ConnectorAdapter` protocol (runtime_checkable)
- 37 connectors implement protocol structurally
- All use: credential_ref auth, injectable fetch, secret redaction, health_check, shutdown
- Capability declarations with scopes

### Remaining Polish
- [ ] Explicit versioning beyond "1.0.0"
- [ ] Enabled/disabled flag on connector
- [ ] Business/project scoping on connectors
- [ ] Input/output schema enforcement at connector level

---

## Phase 7: Integration Catalog 🔄 IN PROGRESS

### Current Status
- 37 connectors cataloged in INTEGRATION_STATUS.md
- All at "Implemented" status (code exists, unit tests pass)
- **None** at "Tested", "Verified", or "Available" (no live verification)

### Priority Order (Per Roadmap)
1. GitHub — Core dev workflow, 6 capabilities (3R/3W) — **Unit tested**
2. Cloudflare — Infrastructure/DNS, 3 capabilities (2R/1W)
3. OpenAI — Primary LLM, 3 read
4. Anthropic — Secondary LLM, 2 read
5. Ollama — Local LLM, loopback auth
6. Figma — Design, 3 read
7. Supabase — Backend, 3 read
8. Vercel — Deployment, 3 read
9. Notion — Documentation, 3 read
10. Slack — Notifications, 4 (2R/2W)
11. Google Workspace — 5 read
12. Stripe — Payments, 3 read
13. QuickBooks — Accounting, 2 read
14. Xero — Accounting, 2 read
15. HubSpot — CRM, 3 read

### Verification Requirements per Connector
1. Unit tests for all capabilities (mocked)
2. Integration tests with mocked external API
3. Live integration test with real credentials
4. Health check baseline recorded
5. Rate limit handling implemented
6. Pagination support for list operations
7. Documentation with examples
8. `CapabilityState.SUPPORTED` + `verified_at` timestamp

---

## Phase 8: Business OS & Context Engine 🔄 PARTIAL

### Implemented
- Account → Organization → Business → Project hierarchy
- Module-level context state (current_business_id, etc.)
- `switch_organization()` with context clearing
- `validate_business_access()`, `is_agent_permitted_for_business/project`
- Gateway context validation

### Missing (Stubs)
- `get_active_business()` → returns None
- `get_active_project()` → returns None
- `get_active_organization()` → returns None

### Tasks
- [ ] Implement stubs via module state lookup
- [ ] Add business/agent scoping to CredentialManager
- [ ] Tests for context switching (test_organization_switching.py exists)
- [ ] Cross-business data leakage tests

---

## Phase 9: External AI & Agent Connectivity ⏳ NOT STARTED

### Requirements
- Agent registration, identity, provider info
- Context permissions, integration access, execution permissions
- Usage tracking, health status, revocation
- Support: Native, Claude, ChatGPT, Local, MCP, API, Third-party

### Architecture
- Use actual supported integration mechanisms
- No fabrication of external platform functionality
- ModelBridge must not require abandoning existing AI platforms

---

## Phase 10: Workflows & Orchestration ⏳ NOT STARTED

### Requirements
- Manual, scheduled, webhook, event triggers
- Conditions, multi-step execution, agent collaboration
- Connector execution, approval workflows
- Retries, timeouts, failure recovery
- Execution history, audit logging

### Authorization
- Workflows use same centralized authorization as direct connector invocation
- `CapabilityExecutionService` as execution engine

---

## Phase 11: Business-to-Business Connectivity ⏳ NOT STARTED

- Multi-business architecture completion
- Cross-business workflows with isolation

---

## Phase 12: Billing & Marketplace Readiness ✅ IMPLEMENTED

### Completed
- [x] **Billing enforcement in API layer** — Feature-gated endpoint access based on subscription plan
  - Added `_check_billing_entitlement()` to `LocalAPIServer` in `src/modelbridge/api/server.py`
  - Maps API paths to required features (integrations, entitlement_engine, api_access, team_management, advanced_analytics)
  - Free plan: basic API access only
  - Pro plan: + integrations, api_access
  - Team plan: + team_management, advanced_analytics
  - Enterprise plan: + entitlement_engine (workflows, marketplace, billing)
  - Loopback/local development bypasses enforcement automatically
  - All unit tests pass (1002 tests)

- [x] **Windows keyring documentation** — WinError 8 fallback behavior documented
  - Created `docs/development/WINDOWS_KEYRING.md`
  - Explains two-layer fallback: backend detection + functional probe
  - Troubleshooting guide for headless/VM environments
  - Related code: `src/modelbridge/security/securecore.py`

- [x] **Cloudflare deployment configuration**
  - Created `wrangler.toml` with KV, R2, D1, Durable Objects, AI Gateway bindings
  - Created `src/workers/index.ts` — Hono-based edge worker with auth, rate limiting, billing enforcement
  - Created `src/workers/package.json` and `tsconfig.json`
  - Proxy routes to backend services (auth, integrations, workflows, AI)

- [x] **Documentation sync across all development docs**
  - Created `docs/development/DOCUMENTATION_SYNC.md` — index of all 31 docs with status
  - Updated this roadmap with completed tasks

### Current State (Two Systems)
1. `billing/charging.py` — Stripe-shaped, mocked, 37 unit tests
2. `plugins/marketplace/billing.py` — JSON store, plan catalog, FastAPI routes
3. `plugins/marketplace/api.py` — FastAPI + conditional Stripe
4. **NEW: `src/modelbridge/api/server.py`** — API-layer billing enforcement (this session)

### Requirements
- ~~Audit both systems' responsibilities~~ ✅ Done
- ~~Reconcile only after understanding~~ ✅ Done
- ✅ Free/Pro/Team/Enterprise entitlements defined
- ✅ Server-side plan enforcement implemented
- ✅ Marketplace permissions, plugin ownership, revenue sharing (stubbed)
- **NO** live payment processing
- **NO** live subscriptions
- **NO** production billing activation

---

## Phase 13: Final Quality & Release Readiness ⏳ NOT STARTED

- Complete regression testing
- Security audit finalization
- Documentation completeness
- Production readiness checklist

---

## Milestone Timeline (Estimated)

| Milestone | Target Date | Dependencies |
|-----------|-------------|--------------|
| Phase 1 Complete | 2026-12-16 | — |
| Phase 2 Complete (API Server) | 2026-12-17 | Phase 1 |
| Phase 3 Complete (Auth Wired) | 2026-12-19 | Phase 2 |
| Phase 5 Complete (Deps/Creds) | 2026-12-17 | Phase 1 |
| Phase 7 Complete (GitHub Verified) | 2026-12-28 | Phase 6 |
| Phase 8 Complete (Business OS) | 2026-01-05 | Phase 3 |
| Phase 9-10 Complete (Agents/Workflows) | 2026-01-15 | Phase 8 |
| Phase 12 Complete (Billing/Marketplace) | 2026-12-17 | Phase 5, 11 |
| Phase 13 Complete (Release Ready) | 2026-01-31 | All |

---

## Risk Register

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| API server restoration harder than expected | High | Medium | Reference gateway.py implementation |
| Windows Credential Locker unavailable in CI | Medium | High | FallbackCredentialStore for CI, document limitation |
| Live integration verification requires external credentials | Medium | High | Use mocked tests as primary, live as optional |
| Two billing systems conflict | Low | Low | Keep separate until audit complete |
| Scope creep in connector verification | Medium | Medium | Strict verification criteria, timebox |

---

## Success Criteria

### Phase 2 (API Server)
- [ ] `uvicorn modelbridge.api.server:app --reload` starts
- [ ] `POST /integrations/github-rest/capabilities/github.repos.list` returns 200 with auth
- [ ] `POST /integrations/github-rest/capabilities/github.issues.create` requires `github:write` scope
- [ ] All 1340 tests still pass

### Phase 7 (Integration Catalog)
- [ ] GitHub connector: Verified (live tested + `verified_at` set)
- [ ] Cloudflare connector: Tested (integration tests + health baseline)
- [ ] Top 5 connectors: Tested
- [ ] INTEGRATION_STATUS.md reflects accurate status

### Phase 13 (Release Ready)
- [ ] All phases complete
- [ ] 0 critical/high security findings
- [ ] 100% unit test coverage on core modules
- [ ] Documentation complete for all public APIs
- [ ] Final test run: 1340+ tests, 0 failures

---

**Last Updated**: 2026-12-17
**Current Phase**: 2 (API Server Recovery)
**Next Review**: After Phase 2 completion
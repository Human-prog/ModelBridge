# ModelBridge Python → Rust Migration Map

**Date:** 2026-12-17  
**Status:** Phase 0 — Architecture Audit Complete  
**Reference:** Python implementation at `src/modelbridge/` (HEAD: d08a5eb)

## Migration Priority Definitions

| Priority | Meaning |
|---|---|
| **Critical** | Must be migrated before general feature expansion (security, auth, authorization, tenancy, credentials) |
| **High** | Core platform functionality (business, projects, connectors, integrations, models, workflows) |
| **Medium** | Supporting infrastructure (dashboard frontend, CLI, events, monitoring) |
| **Low** | Research/prototyping (retained in Python) |

## Component Migration Map

| Existing Component | Current Language | Target Language | Dependencies | Migration Priority | Status |
|---|---|---|---|---|---|
| API server (`api/server.py`) | Python | Rust | Auth, permissions, services, persistence | Critical | Pending |
| Authentication (`auth/service.py`, `auth/account.py`) | Python | Rust | Sessions, tokens, email | Critical | ✅ Ported |
| Authorization (`permissions/__init__.py`, `permissions/hierarchical.py`) | Python | Rust | Principal, scopes | Critical | ✅ Ported |
| Tenant isolation (`api/middleware/tenant.py`, `api/middleware/tenant_context.py`) | Python | Rust | Business context, services | Critical | ✅ Ported |
| Credential management (`security/credentials.py`, `security/redaction.py`) | Python | Rust | Encryption, keyring | Critical | ✅ Ported |
| TOTP 2FA (`auth/totp.py`) | Python | Rust | Auth service | Critical | ✅ Ported |
| WebAuthn (`auth/webauthn.py`) | Python | Rust | Auth service | Critical | Pending |
| OIDC (`auth/oidc.py`) | Python | Rust | Auth service | Critical | Pending |
| mTLS (`security/tls.py`) | Python | Rust | Auth service | Critical | Pending |
| Token rotation (`security/token_rotation.py`) | Python | Rust | Auth service | Critical | Pending |
| Request signing (`security/request_signer.py`) | Python | Rust | Auth service | Critical | Pending |
| Rate limiting (`api/server.py` — `TokenBucketRateLimiter`) | Python | Rust | Auth service | Critical | Pending |
| Persistence layer (`persistence/storage.py`, `persistence/repositories.py`) | Python | Rust (SQLx) | Database | High | ✅ Ported (database crate) |
| Profile store (`core/profiles.py`) | Python | Rust | Database, credentials | High | ✅ Ported (core crate) |
| Compatibility engine (`core/compatibility.py`) | Python | Rust | Providers, platforms | High | ✅ Ported (core crate) |
| Transaction engine (`core/transactions.py`) | Python | Rust | Auth, permissions, database | High | ✅ Ported (core crate, trait + default) |
| Adapter registries (`core/registry.py`) | Python | Rust | Providers, platforms | High | ✅ Ported (core crate) |
| Business management (`business.py`, `workspaces/service.py`) | Python | Rust | Database | High | ✅ Ported (business crate) |
| Project management (`persistence/services.py` — projects repo) | Python | Rust | Database, tenancy | High | ✅ Ported (projects crate) |
| Context Engine (`context/`) | Python | Rust | Business/project data | High | ✅ Ported |
| Connector framework (`integration/`) | Python | Rust | Capability system | High | Pending |
| Integrations (`integrations/`) | Python | Rust | Provider APIs | High | Pending |
| Workflow engine (`workflow/`, `orchestration/engine.py`) | Python | Rust | Execution gateway | High | Pending |
| Execution gateway (`execution/gateway.py`) | Python | Rust | Permissions, capability catalog | High | Pending |
| Model registry (`core/models.py`) | Python | Rust | Providers | High | Pending |
| Provider adapters (`providers/`) | Python | Rust | Model registry | High | Pending |
| Platform adapters (`platforms/`) | Python | Rust | Configuration engine | High | Pending |
| Audit logging (`security/audit.py`, `persistence/services.py` — audits) | Python | Rust | Database | High | Pending |
| CLI (`cli.py`, `cli/`) | Python | Rust | Core services | Medium | Pending |
| Dashboard (`dashboard/`, `frontend/`) | HTML/JS | TypeScript | API | High | Pending |
| API client | Python | TypeScript | API | High | Pending |
| Research tooling | Python | Python | Research libraries | Low | Retained |
| Profiling/diagnostics | Python | Python | Research libraries | Low | Retained |

## Detailed Python Module Inventory

### `src/modelbridge/auth/` (6 files)

| File | Responsibility | Target Crate | Priority |
|---|---|---|---|
| `__init__.py` | Principal value object, credential resolution, TOTP/WebAuthn imports | `modelbridge-auth` | Critical |
| `account.py` | Account model, storage serialization, business_ids | `modelbridge-auth` | Critical |
| `service.py` | AuthService: signup/login/verify/session/refresh/password reset/verify email | `modelbridge-auth` | Critical |
| `totp.py` | TOTPState, replay protection, compute/verify/generate secret | `modelbridge-auth` | Critical |
| `webauthn.py` | WebAuthn/FIDO2 registration and authentication ceremonies | `modelbridge-auth` | Critical |
| `oidc.py` | OIDC client, authorization code flow, token exchange, JWKS | `modelbridge-auth` | Critical |

### `src/modelbridge/api/` (2 files + middleware)

| File | Responsibility | Target Crate | Priority |
|---|---|---|---|
| `server.py` | LocalAPIServer: HTTP handler, auth gate, RBAC, routing, OIDC/WebAuthn endpoints, business endpoints | `modelbridge-api` | Critical |
| `middleware/tenant.py` | TenantMiddleware: resolution, membership validation, quota | `modelbridge-tenancy` | Critical |
| `middleware/tenant_context.py` | TenantContext: thread-local request-scoped tenant | `modelbridge-tenancy` | Critical |

### `src/modelbridge/permissions/` (2 files)

| File | Responsibility | Target Crate | Priority |
|---|---|---|---|
| `__init__.py` | AuthorizationEngine: policies, ALLOW/ASK/DENY, scopes, approval records | `modelbridge-permissions` | Critical |
| `hierarchical.py` | HierarchicalPermissionEngine: workspace/project/agent/task grants, intersection rule | `modelbridge-permissions` | Critical |

### `src/modelbridge/security/` (14 files)

| File | Responsibility | Target Crate | Priority |
|---|---|---|---|
| `tls.py` | MTLSConfig, certificate management | `modelbridge-auth` | Critical |
| `token_rotation.py` | TokenManager: rotation, grace period, validation | `modelbridge-auth` | Critical |
| `request_signer.py` | RequestSigner: HMAC-based request signing | `modelbridge-api` | Critical |
| `credentials.py` | CredentialManager: credential references, keyring | `modelbridge-credentials` | Critical |
| `redaction.py` | Secret redaction for logs/diagnostics | `modelbridge-audit` | Critical |
| `audit.py` | AuditLog: append-only audit records | `modelbridge-audit` | Critical |
| `sandbox.py` | Sandbox policy, policy engine | `modelbridge-core` | Medium |
| `charging.py` | Billing charging (no callers — dead code) | N/A | Remove |

### `src/modelbridge/business/` (3 files)

| File | Responsibility | Target Crate | Priority |
|---|---|---|---|
| `business.py` | Business context, agent/project permission checks | `modelbridge-business` | High |
| `workspaces/service.py` | WorkspaceService: workspace/membership/team management | `modelbridge-business` | High |

### `src/modelbridge/persistence/` (6 files)

| File | Responsibility | Target Crate | Priority |
|---|---|---|---|
| `storage.py` | StorageEngine: JSON file storage, atomic writes, locking | `modelbridge-database` | High |
| `repositories.py` | Repositories: tenant, project, agent, workflow, execution, audit repos | `modelbridge-database` | High |
| `services.py` | Services: business validation, execution state machine, tenant service | `modelbridge-database` | High |
| `tenant.py` | Tenant model, IdentityProvider, TenantRepository | `modelbridge-tenancy` | Critical |

### `src/modelbridge/integration/` (11 files)

| File | Responsibility | Target Crate | Priority |
|---|---|---|---|
| `connectors.py` | ConnectorAdapter protocol | `modelbridge-connectors` | High |
| `execution_adapter.py` | IntegrationExecutionAdapter | `modelbridge-connectors` | High |
| `health.py` | HealthService | `modelbridge-connectors` | High |
| `native_connector.py` | NativeConnector | `modelbridge-connectors` | High |
| `rest_connector.py` | RESTConnector | `modelbridge-connectors` | High |
| `graphql_connector.py` | GraphQLConnector | `modelbridge-connectors` | High |
| `openapi_connector.py` | OpenAPIConnector | `modelbridge-connectors` | High |
| `mcp_client.py` | MCPClientConnector | `modelbridge-connectors` | High |
| `plugin_connector.py` | PluginConnector | `modelbridge-connectors` | High |
| `registry.py` | ConnectorRegistry | `modelbridge-connectors` | High |

### `src/modelbridge/integrations/` (39 files)

37 concrete connector implementations + registry. Target: `modelbridge-integrations` crate, Priority: High.

### `src/modelbridge/core/` (9 files)

| File | Responsibility | Target Crate | Priority | Status |
|---|---|---|---|---|
| `transactions.py` | Transaction engine (dry-run, approval, backup, apply, verify, rollback, audit) | `modelbridge-core` | High | ✅ Ported (trait + default impl) |
| `profiles.py` | Profile store | `modelbridge-core` | High | ✅ Ported |
| `models.py` | Model registry | `modelbridge-models` | High | Pending |
| `compatibility.py` | Compatibility engine | `modelbridge-core` | High | ✅ Ported |
| `registries.py` | Provider/platform registries | `modelbridge-core` | High | ✅ Ported |
| `errors.py` | Error types | `modelbridge-common` | High | ✅ Ported |

### `src/modelbridge/execution/` (2 files)

| File | Responsibility | Target Crate | Priority |
|---|---|---|---|
| `gateway.py` | CapabilityExecutionService: capability execution with auth and audit | `modelbridge-execution` | High |

### `src/modelbridge/workflow/` (5 files)

| Responsibility | Target Crate | Priority |
|---|---|---|
| Workflow engine (sequential/parallel) | `modelbridge-workflows` | High |

### `src/modelbridge/orchestration/` (2 files)

| File | Responsibility | Target Crate | Priority |
|---|---|---|---|
| `engine.py` | Workflow engine | `modelbridge-workflows` | High |

### `src/modelbridge/agents/` (5 files + adapters)

| Responsibility | Target Crate | Priority |
|---|---|---|
| Agent registry, discovery, capabilities, adapters | `modelbridge-agents` | High |

### `src/modelbridge/providers/` (4 dirs + files)

| Responsibility | Target Crate | Priority |
|---|---|---|
| Provider protocol + Ollama, OpenAI-compatible, GitHub adapters | `modelbridge-models` | High |

### `src/modelbridge/platforms/` (4 dirs + files)

| Responsibility | Target Crate | Priority |
|---|---|---|
| Platform protocol + OpenCode, OpenClaw, Cursor adapters | `modelbridge-core` | High |

### `src/modelbridge/contracts/` (11 files)

Versioned data structures (provider, platform, profile, model, operation, compatibility). Target: Shared contracts crate (Rust serde + TypeScript generated schemas). Priority: High.

### `src/modelbridge/cli/` (13 files)

Typer CLI entry point. Target: Rust CLI (`apps/modelbridge-server` or separate crate). Priority: Medium.

### `src/modelbridge/dashboard/` (1 file)

Embedded dashboard. Target: TypeScript frontend (Phase 11). Priority: High.

### `src/modelbridge/plugins/marketplace/` (5 files)

Billing API, marketplace API, CLI. Target: `modelbridge-billing` crate (part of `modelbridge-business`). Priority: High.

### `src/modelbridge/capability/` (1 file)

CapabilityCatalog. Target: `modelbridge-connectors` or `modelbridge-execution`. Priority: High.

### `src/modelbridge/sdk/` (3 files)

Python SDK. Target: TypeScript SDK (generated from API contracts). Priority: Medium.

### `src/modelbridge/utils/` (2 files)

Filesystem helpers. Target: `modelbridge-common`. Priority: Medium.

### `src/modelbridge/events/` (2 files)

Event bus. Target: `modelbridge-common` or `modelbridge-execution`. Priority: Medium.

### `src/modelbridge/monitoring/` (2 files)

Monitoring. Target: `modelbridge-audit` or separate observability crate. Priority: Medium.

### `src/modelbridge/observability/` (1 file)

Observability. Target: `modelbridge-audit`. Priority: Medium.

### `src/modelbridge/logging/` (4 files)

Logging. Target: `modelbridge-common` (tracing). Priority: Medium.

### `src/modelbridge/release/` (1 file)

Release tooling. Target: Rust cargo release. Priority: Medium.

### `src/modelbridge/communication/` (1 file)

Email communication. Target: `modelbridge-auth` (for verification emails). Priority: Critical.

### `src/modelbridge/orchestration/` (2 files)

Orchestration engine. Target: `modelbridge-workflows`. Priority: High.

### `src/modelbridge/workspaces/` (2 files)

Workspace service (already under business.py). Target: `modelbridge-business`. Priority: High.

### `src/modelbridge/config/` (2 files)

Path resolution. Target: `modelbridge-common`. Priority: Medium.

### `src/modelbridge/skill/` (directory)

Impeccable skill files. Target: Retained as-is (not part of migration). Priority: N/A.

### `src/workers/` (directory)

Background workers. Target: `modelbridge-execution` or separate worker crate. Priority: Medium.

## Components Retained in Python

| Component | Reason |
|---|---|
| `src/modelbridge/skill/` | Impeccable skill — not part of ModelBridge platform |
| Research/prototyping scripts | Legitimate Python research use |
| Data analysis tools | Optional research workloads |

## Components Removed (Dead Code)

| Component | Reason |
|---|---|
| `security/charging.py` | No callers — dead code |

## Migration Order (by Priority)

### Phase 3 — Security First (Critical)
1. ✅ `modelbridge-auth` — Authentication (Principal, sessions, tokens, TOTP, JWT) — 19 tests pass
2. ✅ `modelbridge-permissions` — Authorization (ALLOW/ASK/DENY, scopes, hierarchical) — 8 tests pass
3. ✅ `modelbridge-tenancy` — Tenant isolation (resolution, membership, context cleanup) — 7 tests pass
4. ✅ `modelbridge-credentials` — Credential management (fail-closed store/revoke/rotate/redact; OS-keyring integration pending) — 6 tests pass
5. [ ] Port WebAuthn registration/authentication
6. [ ] Port OIDC authorization code flow
7. [ ] Port mTLS client certificate auth
8. [ ] Port token rotation with grace period

### Phase 5 — Core Platform (High)
9. ✅ `modelbridge-database` — Persistence (SQLx, SQLite) — 3 tests pass
10. ✅ `modelbridge-core` — Core domain:
    - ✅ Profiles: `ConnectionProfile`, `ProfileStore` with CRUD, validation, tenant isolation
    - ✅ Compatibility engine: `evaluate_compatibility` with all 6 evaluation rules
    - ✅ Registries: `AdapterRegistry`, `ProviderRegistry`, `PlatformRegistry`
    - ✅ Transactions: `TransactionManager` trait, `DefaultTransactionManager`, operation types
    - **29 tests pass**
11. ✅ `modelbridge-business` — Business/project management:
    - ✅ Entities: Account, Organization, Business, Project
    - ✅ Session context switching with context invalidation
    - ✅ Agent permissions with default-deny model
    - ✅ Workspace CRUD and membership management
    - ✅ Team management with ownership transfer
    - **41 tests pass**
12. ✅ `modelbridge-projects` — Project management:
    - ✅ Project model: `Project`, `ProjectStage` enum — 4 tests pass
    - [x] Project repository: CRUD, tenant-scoped listing, count, delete — 11 tests pass
    - [x] Project service: validation, tenant isolation, delete guards — 5 tests pass
    - **15 tests pass**
13. ✅ `modelbridge-context` — Context Engine:
    - [x] Models: `ContextPackage`, `ContextSource`, `ContextTransferStatus`, `TransformationType`, `ContextPreservationStatus` — 6 tests pass
    - [x] Store: `SQLiteContextStore` — store/retrieve/delete/list/count/health — 8 tests pass
    - [x] Ingestion: `ContextIngester` — validate and create canonical ContextPackage — 5 tests pass
    - [x] Normalization: `ContextNormalizer` — sort keys, canonical form — 3 tests pass
    - [x] Transform: `LossAwareTransformer` — transform, recover_original, verify_chain — 9 tests pass
    - [x] Delivery: `ContextDeliveryService`, `DeliveryResult` — 4 tests pass
    - [x] Access control: `ContextAccessController`, `AccessPolicy` — 6 tests pass
    - [x] Audit: `ContextAuditLog` — append-only redaction, events — 3 tests pass
    - [x] OTEL: `init_otel`, `trace_context_operation`, `tracer` — 2 tests pass
    - **40 tests pass**
14. [ ] `modelbridge-models` — Model registry, providers
15. [ ] `modelbridge-connectors` — Connector framework
16. [ ] `modelbridge-integrations` — Tier 1-4 integrations
17. [ ] `modelbridge-execution` — Execution gateway
18. [ ] `modelbridge-workflows` — Workflow engine
19. [ ] `modelbridge-agents` — Agent infrastructure
20. [ ] `modelbridge-audit` — Audit logging

### Phase 11 — Frontend (High)
16. TypeScript dashboard + API client

### Phase 12 — Desktop (Optional)
17. C# .NET MAUI desktop (evaluation only)

## Open Questions / Blockers

- **SQL vs JSON**: SQL schema designed (accounts, sessions, tenants, audit_log, profiles tables in `modelbridge-database`). Data migration strategy from JSON stores still pending.
- **Connector classes**: 37 concrete connector implementations need Rust equivalents with provider-specific auth.
- **Dashboard**: Existing HTML/JS dashboard needs TypeScript/React migration preserving visual design.
- **CLI**: Typer-based CLI needs Rust equivalent (clap).
- **WebAuthn/OIDC**: Need maintained Rust crates with protocol compatibility.

# ModelBridge Polyglot Target Architecture

**Date:** 2026-12-17  
**Status:** Phase 0 — Architecture Audit Complete  
**Baseline commit:** d08a5eb (HEAD)

## Overview

ModelBridge transitions from a Python-centered application to a **Rust-first, multi-language AI infrastructure platform**. Each language is assigned a clear technical responsibility:

| Language | Responsibility | Status |
|---|---|---|
| **Rust** | Primary backend: API server, auth, authorization, RBAC, tenant isolation, credential management, business/project management, context engine, connector framework, integration execution, workflow orchestration, execution gateway, audit logging, persistence interfaces | Migration in progress |
| **TypeScript** | Frontend: dashboard, web app, API client, business/project/integration/agent/model/workflow interfaces | Existing HTML/JS, to be migrated |
| **Python** | Restricted supporting role: scientific research, AI/ML experimentation, model evaluation, prototyping, temporary legacy compatibility | Currently primary backend |
| **SQL** | Persistence: PostgreSQL (production), SQLite (local dev), via SQLx migrations | Currently JSON file stores |
| **C#** | Optional desktop application (.NET MAUI) | Not yet evaluated |

## Target Architecture Diagram

```
                    MODELBRIDGE USER
                           |
              +------------+-------------+
              |                          |
         TypeScript Frontend         Rust CLI
              |                          |
              +------------+-------------+
                           |
                    Rust API Server (Axum)
                           |
              +------------+-------------+-------------+
              |                          |             |
       Auth Service              Authz Service     Tenant Service
       (JWT, sessions, TOTP,     (RBAC, scopes,      (resolution, membership,
        WebAuthn, mTLS, OIDC)      hierarchical)       cleanup)
              |                          |             |
              +------------+-------------+-------------+
                           |
                    Business/Project/Context Service
                           |
              +------------+-------------+-------------+
              |                          |             |
       Connector Framework     Integration Framework  Workflow Engine
       (REST, GraphQL,          (Tier 1-4 providers)  (agents, execution)
        OpenAPI, MCP, Native)                            |
                           |                             |
              +------------+-------------+-------------+
              |                          |             |
     Model Registry          Credential Store       Audit Log
     (routing, health)       (encryption, keyring)   (append-only, redacted)
                           |
                    SQL Persistence Layer
                    (PostgreSQL / SQLite, SQLx)
```

## Language Boundaries

### Rust — Authoritative Backend

Rust owns all critical platform behavior:

1. **API server** — Axum-based HTTP server with authentication middleware, rate limiting, RBAC enforcement, request signing
2. **Authentication** — JWT tokens, session persistence/revocation, TOTP, WebAuthn, OIDC, mTLS
3. **Authorization** — Principal, roles, scopes, Permission (ALLOW/ASK/DENY), hierarchical permissions, capability authorization
4. **Tenant isolation** — Tenant resolution, membership validation, business/project context, context cleanup
5. **Credential management** — Encryption/decryption, key management, rotation, revocation, redaction, OS keyring integration
6. **Business/project management** — CRUD, ownership, membership, quotas
7. **Context Engine** — Business/project/agent/task context, context switching, invalidation
8. **Connector framework** — REST, GraphQL, OpenAPI, MCP, Native, Plugin connectors
9. **Integration framework** — Tier 1-4 provider integrations
10. **Workflow engine** — Sequential/parallel workflows, triggers, conditions, retries, cancellation, recovery
11. **Execution gateway** — Capability execution with authorization and audit
12. **Audit logging** — Append-only, redacted, structured
13. **Persistence** — SQLx with PostgreSQL/SQLite, reversible migrations

### TypeScript — Frontend

1. **Dashboard** — Business switching, project switching, integrations, permissions, agents, models, workflows, execution monitoring
2. **API client** — Typed client using generated API schemas (Zod validation)
3. **State management** — TanStack Query, React Router

### Python — Restricted Supporting Role

1. **Scientific research** — AI/ML experimentation, model evaluation
2. **Prototyping** — Temporary legacy compatibility during migration
3. **Data analysis** — Optional research workloads

Python must NOT be required to run the primary ModelBridge backend.

### SQL — Persistence

1. **PostgreSQL** — Production deployment
2. **SQLite** — Local development
3. **SQLx** — Rust database access with migrations

### C# — Optional Desktop

1. **.NET MAUI** — Windows desktop client (evaluated after Rust API stability)

## Security Guarantees (Preserved from Python Reference)

- Default deny for all sensitive operations
- ASK treated as denied until explicit approval
- Principal scope validation on every request
- Business/project/agent/connector-level authorization
- No connector executes before authorization succeeds
- Token hashes stored (not plaintext)
- Single-use tokens with expiration
- Constant-time comparisons
- Session revocation state persisted
- Refresh token rotation
- No plaintext secrets in logs or API responses
- Fail closed when secure storage unavailable

## Module Mapping (Python → Rust Crates)

See `docs/migration/PYTHON_TO_RUST_MIGRATION_MAP.md` for the complete component-by-component mapping.

## Build & Runtime

```
rust/
├── Cargo.toml (workspace)
├── crates/
│   ├── modelbridge-core/
│   ├── modelbridge-api/
│   ├── modelbridge-auth/
│   ├── modelbridge-permissions/
│   ├── modelbridge-tenancy/
│   ├── modelbridge-credentials/
│   ├── modelbridge-database/
│   ├── modelbridge-business/
│   ├── modelbridge-projects/
│   ├── modelbridge-context/
│   ├── modelbridge-connectors/
│   ├── modelbridge-integrations/
│   ├── modelbridge-models/
│   ├── modelbridge-agents/
│   ├── modelbridge-execution/
│   ├── modelbridge-workflows/
│   ├── modelbridge-audit/
│   └── modelbridge-common/
├── apps/
│   └── modelbridge-server/
└── tests/
```

Python package (`src/modelbridge/`) is preserved during migration for reference and legacy compatibility. TypeScript frontend lives in a separate directory (to be created during Phase 11).

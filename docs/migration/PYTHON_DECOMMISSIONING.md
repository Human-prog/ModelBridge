# ModelBridge Python Decommissioning Plan

**Date:** 2026-12-17  
**Status:** Draft — Phase 0  
**Reference:** Python implementation at `src/modelbridge/`

## Decommissioning Principles

1. **No deletion without replacement** — Python code is removed only after its Rust/TypeScript replacement is verified.
2. **Security parity first** — No critical authorization, tenant isolation, credential enforcement, or core business logic depends on Python after its Rust replacement is verified.
3. **Documented boundaries** — Retained Python components have explicit ownership boundaries and documented interfaces.
4. **Legacy inventory** — All Python dependencies classified by purpose.

## Python Dependency Classification

| Dependency | Purpose | Classification | Action |
|---|---|---|---|
| `bcrypt` | Password hashing | Required by auth (migrating to Rust) | Remove after Rust auth |
| `httpx` | HTTP client | Required by connectors (migrating to Rust) | Remove after Rust connectors |
| `json5` | JSON5 parsing | Required by config | Remove after Rust config |
| `keyring` | OS keyring access | Required by credentials (migrating to Rust) | Remove after Rust credentials |
| `pydantic` | Data validation | Required by models/contracts | Remove after Rust contracts |
| `platformdirs` | Platform directories | Required by paths | Remove after Rust paths |
| `qrcode` | QR code generation | Optional | Retain if used |
| `rich` | CLI formatting | Required by CLI (migrating to Rust) | Remove after Rust CLI |
| `typer` | CLI framework | Required by CLI (migrating to Rust) | Remove after Rust CLI |
| `authlib` | OIDC/JOSE | Required by auth (migrating to Rust) | Remove after Rust auth |
| `webauthn` | WebAuthn | Required by auth (migrating to Rust) | Remove after Rust auth |
| `jwcrypto` | JWT/JWK | Optional (unused) | Remove |
| `cryptography` | Cryptography | Required by TLS/auth (migrating to Rust) | Remove after Rust crypto |
| `argon2-cffi` | Password hashing | Required by auth (migrating to Rust) | Remove after Rust auth |
| `fastapi` | API framework | Required by marketplace API (migrating to Rust) | Remove after Rust API |
| `uvicorn` | ASGI server | Required by marketplace API (migrating to Rust) | Remove after Rust API |
| `stripe` | Stripe API | Required by marketplace billing | Remove after Rust billing |
| `pyjwt` | JWT | Required by auth/marketplace (migrating to Rust) | Remove after Rust auth |
| `sigstore` | Code signing | Optional | Remove if unused |

## Python Components — Decommissioning Order

### Phase 13A: Non-Critical Components (Safe to remove after Rust replacement)

| Component | Rust Replacement | Verification Required |
|---|---|---|
| `cli.py` / `cli/` | Rust CLI (`clap`) | CLI parity tests |
| `sdk/` | TypeScript SDK | SDK compatibility tests |
| `utils/` | `modelbridge-common` | Utility parity tests |
| `config/` | `modelbridge-common` | Path resolution tests |
| `events/` | `modelbridge-common` or `modelbridge-execution` | Event bus tests |
| `logging/` | `modelbridge-common` (tracing) | Logging parity tests |
| `monitoring/` | `modelbridge-audit` | Monitoring tests |
| `observability/` | `modelbridge-audit` | Observability tests |
| `release/` | Rust cargo release | Release process tests |
| `communication/` | `modelbridge-auth` | Email verification tests |
| `skill/` | Retained (Impeccable skill) | N/A |

### Phase 13B: Core Components (Require Rust replacement first)

| Component | Rust Replacement | Verification Required |
|---|---|---|
| `auth/` | `modelbridge-auth` | Full auth test suite |
| `permissions/` | `modelbridge-permissions` | Authorization test suite |
| `api/middleware/tenant.py` | `modelbridge-tenancy` | Tenant isolation tests |
| `api/middleware/tenant_context.py` | `modelbridge-tenancy` | Tenant context tests |
| `security/` | `modelbridge-auth` / `modelbridge-credentials` / `modelbridge-audit` | Security tests |
| `business.py` / `workspaces/` | `modelbridge-business` | Business management tests |
| `persistence/` | `modelbridge-database` | Persistence tests |
| `integration/` | `modelbridge-connectors` | Connector tests |
| `integrations/` | `modelbridge-integrations` | Integration tests |
| `core/` | `modelbridge-core` | Core tests |
| `execution/` | `modelbridge-execution` | Execution tests |
| `workflow/` / `orchestration/` | `modelbridge-workflows` | Workflow tests |
| `agents/` | `modelbridge-agents` | Agent tests |
| `providers/` | `modelbridge-models` | Provider tests |
| `platforms/` | `modelbridge-core` | Platform tests |
| `contracts/` | Shared contracts (serde + Zod) | Contract compatibility tests |
| `capability/` | `modelbridge-connectors` or `modelbridge-execution` | Capability tests |

### Phase 13C: API Server (Last — requires all dependencies)

| Component | Rust Replacement | Verification Required |
|---|---|---|
| `api/server.py` | `modelbridge-api` | Full API test suite |
| `dashboard/` | TypeScript frontend | Dashboard tests |

## Retained Python Components (Permanent)

| Component | Reason |
|---|---|
| `src/modelbridge/skill/` | Impeccable skill — not part of ModelBridge platform |
| Research/prototyping scripts | Legitimate Python research use |
| Data analysis tools | Optional research workloads |
| ML experimentation | Specialized AI/ML workloads |

## Verification Checklist Per Component

For each Python component being decommissioned:

- [ ] Identify current responsibility
- [ ] Identify Rust/TypeScript replacement
- [ ] Verify functional parity (same inputs → same outputs)
- [ ] Verify security parity (same security guarantees)
- [ ] Verify API compatibility (same endpoints, same contracts)
- [ ] Verify database compatibility (same schema, same data)
- [ ] Verify integration behavior (same connectors, same providers)
- [ ] Verify tests pass (Rust test suite covers same cases)
- [ ] Update imports and references
- [ ] Remove obsolete Python code only after all dependencies migrated

## Final State

At the end of decommissioning:

- Python is **not required** to launch the primary ModelBridge backend
- The Rust server is independently executable
- Remaining Python responsibilities are documented
- Legacy dependencies are understood and classified
- No critical security responsibilities depend on Python

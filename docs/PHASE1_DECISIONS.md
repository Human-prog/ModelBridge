# Phase 1 Architectural Decisions

*Reference: Security research findings (10 decisions needed for ModelBridge integration)*

---

## Decision 1: Tenant Isolation Model

### Options

| Model | Description | Pros | Cons |
|-------|-------------|------|------|
| **A. Shared Identity + PAB** (Google Cloud) | Single auth identity per org; PAB scopes access per tenant | Simple auth, leverages Google Workspace | Vendor lock-in; PAB complexity; not portable |
| **B. Tenant-Scoped Identities** | Each tenant gets own identity provider (OIDC/SAML); tokens scoped to tenant | Portable, standards-based, clear boundaries | More complex token management; per-tenant config |
| **C. Dedicated Deployments** | Separate ModelBridge instance per tenant (K8s namespace, VM, container) | Strongest isolation; no cross-tenant blast radius | High ops cost; not viable for SaaS free tier |

### Recommendation: **B — Tenant-Scoped Identities**

**Rationale:**
- Aligns with security research Decision 1 (multi-tenant isolation)
- Works with OS-native credential storage (Decision 8)
- Enables mTLS + capability manifests per tenant (Decision 2)
- Compatible with local dev mode (loopback = implicit tenant)
- Portable across clouds; no vendor lock-in

**Implementation:**
```
Tenant Registry (API)
├── tenant_id (UUID)
├── slug (human-readable: "acme-corp")
├── identity_provider (OIDC config: issuer, client_id, jwks_uri)
├── mTLS CA bundle (for remote agent auth)
├── capability_manifest (approved MCP tools, scopes)
├── entitlements (plan: free/pro/enterprise)
└── created_at / updated_at
```

**Local Dev Fallback:** When `host == loopback`, auto-create implicit tenant `local-dev` with no auth required.

---

## Decision 2: Dashboard Auth — Local vs Remote

### Current State
- Dashboard binds to `127.0.0.1:8766` only
- No authentication on dashboard routes
- API on `127.0.0.1:8765` accepts requests from dashboard (same origin)

### Requirements
| Context | Auth Mechanism |
|---------|----------------|
| Local dev (loopback) | None — implicit trust |
| Remote dashboard (team/shared) | mTLS client cert + capability manifest |
| Embedded in other apps | Signed capability tokens (short-lived) |

### Recommendation: **Hybrid — Keep Loopback-Only for Local; Add mTLS for Remote**

**Architecture:**
```
┌─────────────────────────────────────────────────────────────┐
│                    Dashboard Server                          │
│  ┌──────────────────┐  ┌────────────────────────────────┐  │
│  │  Local Mode      │  │  Remote Mode (opt-in)          │  │
│  │  • bind 127.0.0.1│  │  • bind 0.0.0.0 (flag)         │  │
│  │  • no auth       │  │  • mTLS required               │  │
│  │  • implicit      │  │  • capability manifest check   │  │
│  │    tenant        │  │  • tenant-scoped sessions      │  │
│  └──────────────────┘  └────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────┘
```

**Implementation Plan:**
1. Add CLI flags: `--dashboard-host`, `--dashboard-mtls`, `--dashboard-capabilities`
2. New `RemoteDashboard` class extending `LocalDashboard` with:
   - mTLS cert verification middleware
   - Capability manifest validation per request
   - Tenant resolution from client cert CN / SAN
3. Capability manifest format (JSON, signed):
   ```json
   {
     "tenant_id": "uuid",
     "capabilities": ["models:read", "models:write", "providers:manage"],
     "expires_at": "2026-12-15T00:00:00Z",
     "signature": "..."
   }
   ```

**Local dev unchanged** — zero config, zero auth, same as today.

---

## Decision 3: Credential Storage — OS-Native Vault

### Options
| Store | Platform | API | Notes |
|-------|----------|-----|-------|
| Windows Credential Manager | Windows | `wincred` / `keyring` | Already used in ModelBridge CLI |
| macOS Keychain | macOS | `keyring` / `security` CLI | Native, user-unlock required |
| Secret Service (libsecret) | Linux | `keyring` / `dbus` | GNOME Keyring, KWallet |
| **keyring (Python)** | Cross-platform | Unified abstraction | **Recommended** |

### Recommendation: **Python `keyring` — Cross-Platform Abstraction**

**Rationale:**
- Already a dependency (used in CLI for API keys)
- Handles all three platforms with single API
- Supports backend selection (can force specific backend if needed)
- Integrates with OS unlock prompts (biometric, password)

**What to Store:**
| Credential | Key Format | Scope |
|------------|------------|-------|
| OAuth access/refresh tokens | `modelbridge/oauth/{provider}/{tenant_id}` | Per-tenant |
| mTLS client cert/key | `modelbridge/mtls/{tenant_id}/cert`, `.../key` | Per-tenant |
| API keys (provider) | `modelbridge/provider/{provider}/{tenant_id}` | Per-tenant |
| Dashboard session tokens | `modelbridge/session/{tenant_id}/{session_id}` | Ephemeral |

**Implementation:**
```python
# src/modelbridge/auth/vault.py
import keyring

SERVICE = "modelbridge"


def store_oauth_tokens(tenant_id: str, provider: str, access: str, refresh: str):
    keyring.set_password(SERVICE, f"oauth/{provider}/{tenant_id}/access", access)
    keyring.set_password(SERVICE, f"oauth/{provider}/{tenant_id}/refresh", refresh)


def get_oauth_tokens(tenant_id: str, provider: str) -> tuple[str, str] | None:
    access = keyring.get_password(SERVICE, f"oauth/{provider}/{tenant_id}/access")
    refresh = keyring.get_password(SERVICE, f"oauth/{provider}/{tenant_id}/refresh")
    return (access, refresh) if access and refresh else None
```

**Migration:** Existing `.env` / config file credentials → one-time import on first run, then delete from disk.

---

## Decision 4: Entitlement Enforcement — Gateway Middleware vs Per-Service

### Options

| Approach | Description | Pros | Cons |
|----------|-------------|------|------|
| **API Gateway Middleware** | Single middleware layer validates tenant, plan, quotas before routing | Centralized, consistent, easy to audit | Single point of failure; all traffic hits it |
| **Per-Service Enforcement** | Each service handler checks entitlements | Decoupled, service-owned logic | Duplication risk; inconsistent if not careful |
| **Hybrid** | Gateway: tenant resolution + auth; Services: feature/quota checks | Best of both | Slightly more complex |

### Recommendation: **Hybrid — Gateway for Auth/Tenant; Services for Features/Quotas**

**Architecture:**
```
Request → [Gateway Middleware] → [Route Handler] → Response
              │                        │
              ├─ Validate JWT/mTLS     ├─ Check feature flag
              ├─ Resolve tenant_id     ├─ Check quota
              ├─ Attach tenant ctx     ├─ Enforce plan limits
              └─ Reject if invalid       └─ Return 402/403 if exceeded
```

**Implementation Layers:**

1. **Gateway Middleware** (`src/modelbridge/server/middleware/tenant.py`):
   ```python
   async def tenant_middleware(request, call_next):
       # 1. Extract auth: Bearer token OR mTLS client cert
       # 2. Validate → tenant_id
       # 3. Load tenant record (cache)
       # 4. Attach to request.state.tenant
       # 5. If invalid → 401
       # 6. Proceed
   ```

2. **Entitlement Service** (`src/modelbridge/auth/entitlements.py`):
   ```python
   class Entitlements:
       def check(self, tenant: Tenant, feature: str) -> bool
       def check_quota(self, tenant: Tenant, resource: str, amount: int) -> bool
       def increment_usage(self, tenant: Tenant, resource: str, amount: int)
   ```

3. **Route-Level Decorators** (minimal boilerplate):
   ```python
   @require_entitlement("models:write")
   @require_quota("api_calls", 1)
   async def create_model(request): ...
   ```

**Why not pure gateway?** Model-specific limits (e.g., "max 5 concurrent fine-tunes") live in model service, not gateway.

**Why not pure per-service?** Auth/tenant resolution would be duplicated everywhere.

---

## Decision Matrix Summary

| Decision | Choice | Key Files to Create/Modify |
|----------|--------|---------------------------|
| 1. Tenant Isolation | Tenant-Scoped Identities | `models/tenant.py`, `migrations/...`, `server/middleware/tenant.py` |
| 2. Dashboard Auth | Hybrid (local=none, remote=mTLS) | `dashboard/remote.py`, `dashboard/__init__.py` (CLI flags) |
| 3. Credential Storage | Python `keyring` | `auth/vault.py`, migrate CLI config import |
| 4. Entitlement Enforcement | Hybrid (gateway + service) | `server/middleware/tenant.py`, `auth/entitlements.py`, decorators |

---

## Implementation Order (Phase 1 Sprint)

| Week | Focus | Deliverable |
|------|-------|-------------|
| 1 | Tenant models + migrations + middleware | `tenant_id` on all API requests |
| 2 | Dashboard remote mode + mTLS | `--dashboard-mtls` flag works |
| 3 | Credential vault integration | OAuth tokens stored in OS keyring |
| 4 | Entitlement service + decorators | Feature flags + quotas enforced |
| 5 | Landing page → tenant onboarding flow | "Create Workspace" → API → Dashboard |
| 6 | Integration testing + docs | All 4 decisions verified end-to-end |

---

## Resolved Questions (7 AM Check-in)

| Question | Decision |
|----------|----------|
| **OIDC Providers** | **Google + Microsoft Entra ID** (Day 1); generic OIDC later |
| **mTLS CA** | **Auto-generate per tenant** (mirror API server's CertificateAuthority) |
| **Free Tier Limits** | **1 account / tenant, 3 projects, 2 connections** |
| **Migration Path** | **Deferred** — design after core multi-tenant works |

---

*Decisions recorded: 2026-12-09. Next: Implementation sprint planning.*
# ModelBridge API Compatibility

**Date:** 2026-12-17  
**Status:** Draft — Phase 0  
**Reference:** Python API server at `src/modelbridge/api/server.py`

## API Surface

### Authentication Endpoints (Public — Pre-Auth)

| Method | Path | Description | Auth Required |
|---|---|---|---|
| POST | `/auth/signup` | Create account | No |
| POST | `/auth/login` | Authenticate and get session token | No |
| POST | `/auth/verify-session` | Validate session token | No |
| POST | `/auth/refresh-session` | Rotate session token | No |
| POST | `/auth/request-password-reset` | Request password reset | No |
| POST | `/auth/reset-password` | Reset password with token | No |
| POST | `/auth/logout` | Revoke session | No |
| POST | `/auth/verify-email` | Verify email with token | No |
| POST | `/auth/webauthn/authenticate/complete` | Complete WebAuthn login | No |
| POST | `/auth/oidc/token` | OIDC token exchange | No |
| GET | `/auth/webauthn/authenticate/begin` | Begin WebAuthn login | No |
| GET | `/auth/oidc/authorize` | OIDC authorization | No |
| GET | `/auth/oidc/login` | OIDC login (per-tenant) | No |
| GET | `/auth/oidc/providers` | List OIDC providers | No |
| GET | `/auth/oidc/jwks` | OIDC JWKS | No |
| GET | `/auth/oidc/.well-known/openid-configuration` | OIDC discovery | No |

### Protected Endpoints (Auth Required)

| Method | Path | Description | Required Scope |
|---|---|---|---|
| POST | `/auth/webauthn/register/complete` | Complete WebAuthn registration | `api.credential` |
| POST | `/auth/webauthn/credentials/delete` | Delete WebAuthn credential | `api.credential` |
| GET | `/auth/webauthn/register/begin` | Begin WebAuthn registration | `api.read` |
| GET | `/auth/webauthn/credentials` | List WebAuthn credentials | `api.read` |
| POST | `/auth/oidc/logout` | OIDC logout | `api.write` |
| POST | `/auth/oidc/session` | OIDC session info | `api.read` |
| POST | `/api/business/<id>/projects` | Business projects | `api.write` |
| DELETE | `/api/projects/<id>` | Delete project | `api.write` |
| DELETE | `/api/executions/<id>` | Cancel execution | `api.write` |
| GET | `/api/projects/<id>` | Get project | `api.read` |
| GET | `/auth/webauthn/register/begin` | Begin registration | `api.read` |
| GET | `/auth/webauthn/credentials` | List credentials | `api.read` |
| GET | `/api/status` | Server status | `api.read` |
| GET | `/api/providers` | Provider cards | `api.read` |
| GET | `/api/platforms` | Platform cards | `api.read` |
| GET | `/api/models` | List models | `api.read` |
| GET | `/api/diagnostics` | Diagnostics | `api.read` |
| GET | `/api/audit` | Audit summary | `api.read` |
| GET | `/api/agents` | List agents | `api.read` |
| GET | `/api/context/packages` | Context packages | `api.read` |
| GET | `/api/context/transfers` | Context transfers | `api.read` |
| GET | `/api/context/archives` | Context archives | `api.read` |
| GET | `/api/context/transformations` | Transformations | `api.read` |
| GET | `/api/workflows` | List workflows | `api.read` |
| GET | `/api/integrations` | List integrations | `api.read` |
| GET | `/api/integrations/health` | Integration health | `api.read` |
| GET | `/api/integrations/credential-metadata/<ref>` | Credential metadata | `api.read` |
| GET | `/api/integrations/<id>` | Integration detail | `api.read` |
| GET | `/api/integrations/<id>/capabilities` | Integration capabilities | `api.read` |
| POST | `/api/integrations/<id>/enable` | Enable integration | `api.credential` |
| POST | `/api/integrations/<id>/disable` | Disable integration | `api.credential` |
| POST | `/api/agent/<id>/register` | Register agent | `api.execute` |
| POST | `/api/agent/<id>/permissions` | Agent permissions | `api.admin` |
| GET | `/api/permissions` | List permissions | `api.read` |
| GET | `/api/notifications` | List notifications | `api.read` |
| GET | `/api/workspaces` | List workspaces | `api.read` |
| GET | `/api/projects` | List projects | `api.read` |
| GET | `/api/connectors` | List connectors | `api.read` |
| GET | `/api/tenants` | List tenants | `api.read` |
| GET | `/api/tenants/<id>` | Get tenant | `api.read` |
| GET | `/api/executions` | List executions | `api.read` |
| GET | `/api/audits` | List audits | `api.read` |
| GET | `/api/analytics/metrics` | Analytics metrics | `api.read` |
| GET | `/api/analytics/cost` | Analytics cost | `api.read` |
| GET | `/api/switch/preview` | Switch preview | `api.read` |
| GET | `/` | API root | `api.read` |
| POST | `/v1/chat/completions` | Chat completion | `api.read` |
| POST | `/api/capabilities/execute` | Execute capability | `api.execute` |

### Health Endpoints (Public)

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Health check |
| GET | `/healthz` | Health check (alias) |

## Authorization Model

### Permission Decisions

| Decision | Meaning |
|---|---|
| `ALLOW` | Action permitted without further approval |
| `ASK` | Action requires explicit approval before execution (treated as denied until approved) |
| `DENY` | Action is forbidden |

### Scopes

| Scope | Description |
|---|---|
| `read` | Read-only operations |
| `write` | Write operations (config changes, profile switches) |
| `admin` | Administrative operations (rollback, migrations) |
| `credential` | Credential/secret operations |
| `network` | Network operations (remote API calls) |
| `execute` | Capability execution (running a registered handler) |

### Default Policies

| Action | Decision | Required Scopes |
|---|---|---|
| `api.read` | ALLOW | `{read}` |
| `api.write` | ALLOW | `{write}` |
| `api.admin` | DENY | `{admin}` |
| `api.credential` | DENY | `{credential}` |
| `api.execute` | ALLOW | `{execute}` |
| `capability.execute` | ALLOW | `{execute}` |

### Principal Sources

| Source | Description | Default Scopes |
|---|---|---|
| `loopback` | Local direct request | `{read, write, execute, credential}` |
| `remote` | Remote bearer token | `{read}` |
| `mtls` | mTLS client certificate | `{read, write}` |
| `oidc` | OIDC authenticated | `{read}` |
| `webauthn` | WebAuthn authenticated | `{read}` |

## Compatibility Guarantees

1. **No breaking changes without version bump** — Breaking API changes create a new endpoint or require a new version header.
2. **Request/response contracts** — All JSON bodies follow strict schemas; unknown fields are rejected.
3. **Authentication context preserved** — The authenticated principal is available to all downstream handlers via request context.
4. **Authorization cannot be bypassed** — `_check_endpoint_authorization` runs for every authenticated endpoint before business logic.
5. **Tenant isolation** — Tenant context is request-scoped and cleared after each request; no cross-tenant leakage.

## Rust Migration Target

| Python Component | Rust Equivalent | Compatibility Notes |
|---|---|---|
| `LocalAPIServer` | `modelbridge-api::server::ApiServer` | Axum-based, same route table |
| `authenticate()` | `modelbridge-auth::authenticate()` | Same Principal model |
| `_check_endpoint_authorization()` | `modelbridge-permissions::authorize()` | Same ALLOW/ASK/DENY decisions |
| `_path_to_authz()` | `modelbridge-permissions::path_to_authz()` | Same action/scope mapping |
| `Principal` | `modelbridge-auth::Principal` | Same fields: id, source, scopes, roles, totp_verified, metadata |

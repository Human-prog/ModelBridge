# Authentication Contract

Defines how clients authenticate to the ModelBridge versioned dashboard API
(`/api/v1`).  Authentication reuses the existing local API server's principal
model; no new authentication system is created.

## Principal model

Every request resolves to a `Principal`:

| Field | Meaning |
|---|---|
| `id` | Stable non-secret identifier (salted hash for remote tokens; `local` for loopback). |
| `source` | `loopback` \| `remote` \| `mtls` \| `oidc` \| `webauthn`. |
| `totp_verified` | Whether TOTP 2FA was validated (remote only). |
| `metadata` | Additional context (OIDC claims, WebAuthn info). |

Principals never carry credentials, tokens, or secrets.

## Authentication methods

### 1. Loopback (trusted local client)

Requests from loopback hosts resolve to a single `local` principal (`source =
"loopback"`) with no token required.  This preserves the existing loopback
trust model and is how a locally-hosted dashboard talks to the API.  Loopback
principals resolve to the `owner` role for the default tenant.

### 2. Bearer session token (remote client)

Remote requests require `Authorization: Bearer <session-token>`.  The server
validates the token through its rotation-aware token manager; the principal id
is a salted hash of the token — the raw token is never stored or logged.
Invalid or missing tokens resolve to no principal (fail-closed, `401`).

### 3. mTLS client certificate

When mTLS is enabled and client certificates are required, the certificate
subject CN is used as the principal identifier (`source = "mtls"`).

### 4. OIDC

Existing `/auth/oidc/*` routes (authorize, callback, token, userinfo, JWKS,
well-known, per-tenant login/logout/session) are unchanged and remain usable
for remote OIDC login.  Session cookies (`session_id`, HttpOnly, Secure,
SameSite=Lax) may be used by browser clients.

### 5. WebAuthn (passkeys)

Existing `/auth/webauthn/*` routes (register/complete, authenticate/complete,
credentials, delete) are unchanged.

### 6. Password auth, reset, verification

Existing `/auth/signup`, `/auth/login`, `/auth/verify-session`,
`/auth/refresh-session`, `/auth/request-password-reset`,
`/auth/reset-password`, `/auth/logout`, `/auth/verify-email` are unchanged.

## Login rate limiting and trusted proxy identity

Password login is protected by an independent per-IP attempt budget and a
separate account lockout. The auth service also carries per-IP limits for
signup and password-reset requests; those are not part of this contract's login
behavior.

### Per-IP budget and account lockout

| Control | Limit | Window | Counting rule |
|---|---|---|---|
| Login per-IP budget | 10 attempts | 5 minutes | Pre-checked per request; failed attempts (unknown email, wrong password, locked account) are recorded. Successful logins do not consume budget and reset the account's failure counter. |
| Account lockout | 5 failures | 30 minutes | Per account; lock expiry is stored as a timestamp and survives restarts. |

When the per-IP budget is exhausted, login returns HTTP 429 with an `error`
body and a `Retry-After` header set to `300` (the full 5-minute window). The
per-IP counters live in memory in the auth service: they reset when the process
restarts and are not shared across multiple auth-server instances. A
horizontal deployment needs a shared store (for example, Redis) before these
limits behave like a single-instance limit.

### Trusted proxy identity

By default the server uses the direct peer address as the client IP for rate
limiting. `X-Forwarded-For` is not trusted by default because a direct client
can set it and thereby choose the rate-limit key.

When the server is deployed behind a trusted proxy, enable the server's
trusted-proxy setting (`trust_forwarded_for`). The trusted edge must overwrite
or append to `X-Forwarded-For` so the first comma-separated entry is the
original client; the server uses that first entry. Do not enable this setting
on a directly exposed listener: a client-supplied header would otherwise
control which IP bucket a request is charged to.

## Session handling

- Session tokens are bearer tokens sent in the `Authorization` header.
- Tokens support rotation with a grace period; multiple valid tokens are
  accepted during rotation.
- TOTP 2FA, when enabled, requires a valid `X-TOTP` code for remote clients;
  the principal carries `totp_verified = true`.
- Logout invalidates the session server-side.
- Sessions time out (default 24 hours); refresh via `/auth/refresh-session`.

## Tenant resolution

Tenant context is resolved per request in this order:

1. `X-Tenant-ID` header (explicit tenant id).
2. `X-Tenant-Slug` header (human-readable slug).
3. Subdomain from `Host` (disabled by default).
4. Default tenant (local development).

Only active tenants resolve.  The resolved tenant id is available as
`X-Tenant-ID` on requests and is stored on every dashboard record.

## Authorization (default-deny)

After authentication, every `/api/v1` request is authorized by the caller's
role in the resolved tenant:

| Role | Rank | Typical use |
|---|---|---|
| viewer | 1 | Read-only access. |
| member | 2 | Read + create/update own business resources. |
| admin | 3 | Member + deletes, integrations, connections, settings. |
| owner | 4 | Admin + membership management, permission policies. |

Loopback principals are `owner`.  Remote principals resolve role through
tenant memberships (`dashboard_memberships`) or an account grant
(`business_ids` includes the tenant).  No membership → `403 FORBIDDEN`
(default-deny).  Authorization is enforced server-side on every route; the
frontend is never the security boundary.

## What the frontend must never do

- Never store raw tokens in local storage without considering XSS exposure;
  prefer HttpOnly session cookies where available.
- Never send credential values (API keys, passwords, secrets) to `/api/v1`;
  connections use `credential_ref` only.
- Never infer access from possession of an id; every request is re-checked
  for tenant membership and role.

# API Contracts

## Communication Protocol

REST/JSON for all external API compatibility.

## Authentication

- Bearer token (JWT) via `Authorization: Bearer <token>` header
- mTLS client certificate for mutual TLS
- WebAuthn for passwordless authentication
- OIDC for third-party identity providers

## Authorization

All requests require:
1. Authentication (valid principal)
2. Authorization (RBAC check — deny-by-default)
3. Billing entitlement (feature-gated access — after RBAC)

## Error Format

```json
{
  "error": "Human-readable error message",
  "code": "ERROR_CODE",
  "details": {}
}
```

HTTP status codes:
- 200 OK
- 201 Created
- 400 Bad Request
- 401 Unauthorized
- 403 Forbidden (RBAC or billing denial)
- 404 Not Found
- 409 Conflict
- 429 Too Many Requests
- 500 Internal Server Error

## Billing Entitlement Headers

No special headers. Billing is enforced based on:
- Request path (matched against feature map)
- Tenant plan (from tenant context)
- Principal source (loopback bypass for local dev)

## Versioning

API paths use `/v1/` prefix for OpenAI-compatible endpoints and `/api/` prefix for ModelBridge-native endpoints. Breaking changes require a new version.

## See Also

- `docs/architecture/POLYGLOT_ARCHITECTURE.md` — Language assignments and rules
- `docs/architecture/MIGRATION_MATRIX.md` — Subsystem boundaries and contracts
- `docs/security/SECURITY_STATUS.md` — Security controls
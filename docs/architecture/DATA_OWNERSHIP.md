# Data Ownership

## Data Owners by Subsystem

| Subsystem | Data Owner | Storage | Rust Migration Target |
|-----------|-----------|---------|----------------------|
| Authentication | modelbridge-auth | Keyring + file store | modelbridge-credentials |
| Authorization | modelbridge-auth | Policy engine | modelbridge-permissions |
| Business/Accounts | modelbridge-business | File/SQL | modelbridge-business |
| Credentials | modelbridge-credentials | Keyring (OS vault) | modelbridge-credentials |
| Context | modelbridge-context | In-memory + file | modelbridge-context |
| Connectors | modelbridge-integrations | File store | modelbridge-integrations |
| Marketplace | modelbridge-marketplace | JSON store | modelbridge-marketplace |
| Audit Logs | modelbridge-audit | File log | modelbridge-audit |
| AI/ML Data | Python (supporting) | File store | N/A (stays Python) |

## Rules

1. **No duplicate sources of truth** — Each piece of data has exactly one owner
2. **No duplicated permission authorities** — One authoritative authorization system
3. **No incompatible database schemas** — Schema changes must be backward compatible
4. **Preserve existing user data** — No destructive migrations
5. **Reversible schema migrations** — Rollback path for every migration

## Credential Ownership

Credentials are owned by the tenant that created them. Cross-tenant credential access is denied by default. Credential references (not raw values) are shared between subsystems.

## Data Migration

When migrating a subsystem to Rust:
1. Python implementation retains data ownership until Rust parity verified
2. Rust implementation reads/writes same storage layer during transition
3. After verification, Rust becomes authoritative owner
4. Python code path retained as rollback until owner confirms stability
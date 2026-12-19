# Migration Matrix

| Subsystem | Current Implementation | Target Language | API Contract | Data Owner | Status | Tests | Rollback |
|-----------|----------------------|-----------------|--------------|------------|--------|-------|----------|
| API Server & Control Plane | `src/modelbridge/api/server.py` (LocalAPIServer) | Rust | REST/JSON | modelbridge-api | Not started | 1020 unit | Python fallback |
| Authorization & Permissions | `src/modelbridge/permissions/` | Rust | REST/JSON (allow/ask/deny) | modelbridge-auth | Not started | AuthorizationEngine tests | Python fallback |
| Credential Management | `src/modelbridge/security/securecore.py` | Rust | Credential ref ops (store/get/delete) | modelbridge-credentials | Not started | KeyringVault tests | Python fallback |
| Business OS | `src/modelbridge/api/middleware/tenant.py` | Rust | Tenant resolution, membership | modelbridge-business | Not started | Tenant middleware tests | Python fallback |
| Context Engine | `src/modelbridge/api/middleware/tenant.py` + context | Rust | Context resolution, isolation | modelbridge-context | Not started | Context tests | Python fallback |
| Execution Gateway | `src/modelbridge/execution/gateway.py` | Rust | Connector invocation | modelbridge-execution | Not started | CapabilityExecutionService tests | Python fallback |
| Connector Framework | `src/modelbridge/integrations/` | Rust | Capability declarations, invocation | modelbridge-integrations | Not started | Connector tests | Python fallback |
| Agents & Workflows | Stubs in `src/modelbridge/` | Rust | Agent registration, workflow execution | modelbridge-agents | Not started | Agent/workflow tests | Python fallback |
| Audit Logging | `src/modelbridge/api/server.py` + audit | Rust | Audit event records | modelbridge-audit | Not started | Audit tests | Python fallback |
| Storage/Persistence | `src/modelbridge/persistence/` | Rust | SQL schema, migrations | modelbridge-storage | Not started | Persistence tests | Python fallback |
| Marketplace | `src/modelbridge/plugins/marketplace/` | Rust | Marketplace API routes | modelbridge-marketplace | Not started | 49 marketplace tests | Python fallback |
| AI/ML Processing | Python (supporting role) | Python | N/A (stays Python) | N/A | Supporting | N/A | N/A |

## Status Definitions

- **Not started**: No Rust code exists for this subsystem
- **Audited**: Python implementation reviewed and documented
- **In progress**: Rust implementation underway
- **Implemented**: Rust code exists and compiles
- **Unit tested**: Rust unit tests pass
- **Integration tested**: Rust integration tests pass
- **Regression verified**: Behavioral equivalence with Python baseline confirmed
- **Live verified**: Tested against live external services
- **Blocked**: Cannot proceed without owner decision or external dependency
- **Complete**: Fully migrated, Python code retired, rollback path documented

## Notes

- Python must not remain a competing authority for core permissions, credentials, business isolation, or platform execution
- Python remains for AI/ML workloads, model-specific processing, research, specialized data processing
- No duplicate sources of truth, no duplicated permission authorities, no incompatible database schemas
- Rollback path: Python implementation remains active until Rust parity verified
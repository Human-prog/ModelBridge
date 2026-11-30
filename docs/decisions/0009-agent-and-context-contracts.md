# ADR-0009: Agent and context contracts (Phase 1)

- Status: accepted (2026-11-28)
- Context: Phase 1 (Architecture Consolidation)

## Context

The master project development prompt (v1.0.0 target) introduces two new
first-class contract surfaces that ModelBridge v0.6.0 did not define:

1. **Agent contracts** — agent registration, health, capabilities, and
   communication.  Required by Phase 4 (Agent Registry) and by the Context
   Engine (source/destination agents).
2. **Context contracts** — the canonical context representation, transfer
   records, and transformation records.  Required by Phase 5 (Context Engine)
   and Phase 6 (Context Transfer).

The existing in-flight `context/` package (`src/modelbridge/context/`) already
defined a `ContextPackage` Pydantic model, but it was not a versioned contract
module under `contracts/`.  The agent surface had no contract at all.

## Decision

1. Add `src/modelbridge/contracts/agent_v1.py` defining `AgentDescriptor`,
   `AgentHealth`, `AgentRegistration`, `AgentCapability`, `AgentCommunicationMessage`
   and supporting enums (`AgentFramework`, `AgentHealthStatus`,
   `ContextFormat`, `CapabilityState`).
2. Add `src/modelbridge/contracts/context_v1.py` defining the canonical
   `ContextPackage`, `ContextTransfer`, `TransformationRecord` and supporting
   enums (`ContextSource`, `TransformationType`,
   `ContextPreservationStatus`, `ContextTransferStatus`).
3. Both modules follow the existing contract invariants: frozen Pydantic models,
   `extra="forbid"`, explicit `schema_version`, `SCHEMA_VERSION` constant,
   `__all__` export list, and no credential values.
4. Agent and context identifiers are opaque strings; model identifiers are
   verbatim; capability absence is `UNKNOWN`.
5. Create a minimal `src/modelbridge/agents/` package skeleton (base adapter
   protocol, in-memory registry) so the contract has a concrete implementation
   target.  Full registry, discovery, capability matching and communication
   land in Phase 4.
6. The in-flight `context/` package remains as the implementation; the
   contract module is the stable boundary.  The implementation may import from
   the contract; the contract must not import from the implementation.

## Consequences

- Phase 4 (Agent Registry) and Phase 5 (Context Engine) now have a stable
  contract to build against.
- The `context/` package's `ContextPackage` and the contract's `ContextPackage`
  are parallel definitions; a future migration should align them (the
  implementation should import from the contract).  Tracked as technical debt.
- No API endpoints, storage, or dashboard pages are added in this phase; those
  land in Phases 4-6.
- `docs/contracts/README.md`-style documentation should be updated to list the
  new modules (follow-up).

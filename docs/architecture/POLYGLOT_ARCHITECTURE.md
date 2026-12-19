# Polyglot Architecture

## Language Assignments

| Technology | Responsibility | Priority |
|------------|---------------|----------|
| Rust | Core backend and control plane | Primary |
| TypeScript | Frontend and dashboard | Primary |
| React | Frontend framework | Primary |
| Python | AI/ML, research, specialized processing | Supporting |
| SQL | Persistent business and platform data | Primary |
| WebAssembly | Sandboxed third-party extension runtime | Later |
| Lua | Lightweight embedded scripting | Conditional |
| NATS | Event-driven messaging | Conditional |
| Elixir | Distributed coordination | Experimental |
| C# | Windows desktop client | Future |

## Rust Must Eventually Own

- Core API and backend control plane
- Authentication and authorization
- Permission and policy enforcement
- Credential management
- Business and workspace management
- Project management and isolation
- Context Engine
- Integration and connector orchestration
- Agent registration and execution governance
- Workflow orchestration
- Audit logging
- Core execution services
- Usage and entitlement enforcement

## Python Must Become

A supporting language for:
- AI/ML workloads
- Model-specific processing
- Research and experimentation
- Specialized data processing
- Optional isolated AI services

Python must not remain a competing authority for core permissions, credentials, business isolation, or platform execution.

## Architectural Rules

1. Build a modular monolith before introducing microservices
2. Avoid unnecessary language proliferation
3. Maintain one authoritative authorization system
4. Never allow two independent permission engines to make conflicting decisions
5. Define stable contracts between languages
6. Preserve existing user data
7. Do not migrate databases simply to satisfy an architectural preference
8. Do not introduce NATS, Elixir, or Lua into production without a demonstrated requirement
9. Use WebAssembly for third-party extension isolation only after the core execution architecture is stable
10. Preserve the ability to roll back individual migration stages

## Communication Contracts

### Primary: REST/JSON

Used for all external API compatibility and inter-service communication.

### Internal: gRPC/Protobuf

Only when a concrete requirement justifies the additional complexity.

### No Duplicate Sources of Truth

Each piece of data has exactly one owner. No duplicated permission authorities. No incompatible database schemas.

## Subsystem Boundaries

See `docs/architecture/MIGRATION_MATRIX.md` for the full migration matrix with subsystem boundaries, API contracts, data owners, and rollback strategies.

## Versioning

API contracts are versioned. Breaking changes require a new API version. Backward compatibility is maintained for at least one previous version.
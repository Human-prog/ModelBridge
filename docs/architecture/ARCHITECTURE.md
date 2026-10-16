# ModelBridge Architecture

## Product mission

ModelBridge minimizes the manual work of switching AI models, providers,
hosting methods and development platforms, and routes tasks to suitable
models. The primary product is the **model connection, routing and switching
engine**; every other subsystem must directly support it or provide a
foundation for doing it safely.

The reference workflow:

```
discover providers -> discover models -> choose model + platform
  -> evaluate compatibility -> preview change -> approve
  -> backup -> apply -> verify -> (rollback on failure) -> audit record
```

## Two tracks

### Track A - ModelBridge Core (primary product)

- **CLI** (`src/modelbridge/cli.py`): the user surface since Phase 1; the local
  API (Phase 9) and dashboard (Phase 18) call the same core services.
- **Core orchestrator** (`core/`): registries, compatibility evaluation and
  the configuration transaction engine (plan -> approve -> backup -> apply ->
  validate -> verify -> rollback -> audit orchestration in
  `core/transactions.py`).
- **Contracts** (`contracts/`): versioned data structures exchanged between
  core and adapters.
- **Provider adapters** (`providers/`): model sources (Ollama since Phase 2;
  generic OpenAI-compatible servers since Phase 5 with a loopback-first
  credential policy - decision 0006).
- **Platform adapters** (`platforms/`): destinations (OpenCode first).
- **Profiles** (`core/profiles.py`, Phase 3): named provider/model/platform
  connections persisted as one versioned JSON document
  (`<config_dir>/profiles.json`; decision 0004). Safe to serialize, never
  containing secrets; the CLI resolves names to profiles and the transaction
  engine plans against them.
- **Model registry** (`core/models.py`, Phase 4): durable, provider-agnostic
  record of discovered models - verbatim identifiers, discovered facts,
  provenance, fingerprint, first/last seen, staleness - persisted as one
  versioned JSON document (`<config_dir>/models.json`; decision 0005).
  Written only by refreshes; read by inspection and, later, routing/selection.

### Track B - Security and integrity (supporting)

- **Redaction** (`security/redaction.py`, Phase 1): keeps credential material
  out of logs, diagnostics and serialized results.
- **SecureCore** (Phase 8): OS-native credential storage; profiles hold
  references, never values.
- **CodeShield** (Phase 20): build/release integrity (checksums, signing,
  verification). Obfuscation is evaluated only when justified and is never
  described as encryption.
- **KernelGuard** (Phase 15): read-only system security posture diagnostics
  through supported OS interfaces; never changes settings.

The tracks share contracts and tests but are not tightly coupled: the switching
engine is testable without a desktop UI, GitHub authentication, or privileged
OS access.

## System overview

```
                    MODELBRIDGE USER
                           |
             +-------------+-------------+
             |                           |
          CLI                        Dashboard (Phase 18)
             |                           |
             +-------------+-------------+
                           |
                    CORE ORCHESTRATOR
                           |
        +------------------+-------------------+
        |                  |                   |
  Profile Manager   Compatibility Engine   Diagnostics
  Model Registry
        |                  |                   |
        +------------------+-------------------+
                           |
                  ADAPTER REGISTRIES
              (ProviderRegistry / PlatformRegistry)
                           |
              +------------+------------+
              |                         |
       PROVIDER ADAPTERS          PLATFORM ADAPTERS
       Ollama (P2)                OpenCode (P2)
       OpenAI-compatible (P5)     OpenClaw (P6)
       Hosted APIs (P8+)          Cursor (P7)
              |                         |
              +------------+------------+
                           |
                 CONFIGURATION TRANSACTION   (core/transactions.py)
             +-------------+--------------+
          Preview        Backup        Approval
             +-------------+--------------+
                           |
                      Apply change
                           |
                      Verify result
                 +---------+----------+
               Success             Failure
                 |                    |
             Record result        Rollback
                                      |
                              Redacted diagnostics
```

## Architectural rules

1. **No platform-specific logic in the core orchestrator.** The core requests
   standardized operations from adapters. Provider adapters describe model
   endpoints and capabilities; platform adapters describe configuration
   mechanisms, plans, validation, application, verification and restore.
2. **Capability detection, not assumption.** Platforms and models declare what
   they support; unknown is a first-class state that never silently becomes
   "supported" (or "unsupported").
3. **Contracts are versioned and strict.** Pydantic models are frozen and reject
   unknown fields; breaking changes create a new schema module. See
   `contracts/README.md`.
4. **Configuration changes are transactions.** Preview, approval, backup,
   minimal change, validation, verification, rollback and audit are defined in
   `docs/security/CONFIGURATION_CHANGE_POLICY.md`. Restoring a recorded backup
   (`modelbridge rollback`) runs the same transaction with the recorded backup
   as the change source and a fresh safety backup as the recovery point.
5. **Secrets never leave secure storage.** Profiles carry credential
   *references*; logs and results are redacted; OS-native storage arrives in
   Phase 8.
6. **Honest status.** Unsupported, unknown, unavailable and misconfigured are
   distinct states in the compatibility contract and in status reporting.

## Extension points

| What | Where | How |
| --- | --- | --- |
| New provider | `providers/<name>/` | Implement `providers.base.ProviderAdapter`; register in `core.registry.create_provider_registry()` |
| New platform | `platforms/<name>/` | Implement `platforms.base.PlatformAdapter`; register in `core.registry.create_platform_registry()` |
| New contract version | `contracts/<name>_v2.py` | Add module + decision record; keep v1 importable |
| New compatibility rule | `core/compatibility.py` | Add rule + finding code + tests; document severity effect |

## Repository layout

```
modelbridge/
├── pyproject.toml            packaging, ruff/mypy/pytest configuration
├── src/modelbridge/          the installable package
│   ├── cli.py                Typer CLI
│   ├── config/paths.py       per-user application directories
│   ├── contracts/            versioned schemas (provider, platform, profile,
│   │                         model, operation, compatibility) - see ADR-0001
│   ├── core/                 errors, registries, compatibility engine, transaction engine,
│   │                         profile store, model registry
│   ├── providers/            provider protocol + Ollama and OpenAI-compatible adapters
│   ├── platforms/            platform protocol + OpenCode adapter
│   ├── security/             redaction, audit log; SecureCore/CodeShield/KernelGuard later
│   └── utils/                filesystem helpers (snapshots, atomic writes, hashing)
├── tests/                    unit, contract, integration, security, fixtures
├── docs/                     roadmap, phase status, architecture, security, integrations, decisions
├── scripts/                  (no contents yet; added when needed)
└── .github/                  CI, security workflow, templates
```

Substantial deviations from earlier proposals are recorded in
`docs/decisions/`.

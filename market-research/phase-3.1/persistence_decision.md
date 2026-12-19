Persistence Architecture Assessment
==================================

MarketBridge Phase 3.1 — Task 5
Status: Decision document only. No implementation performed.
Date: 2026-12-03

1. Executive Summary
--------------------

ModelBridge currently persists user state via a JSON-based file store
(`src/modelbridge/persistence/__init__.py`, class `PersistenceStore`). The
in-memory registries in `LocalAPIServer` (`src/modelbridge/api/server.py`) hold
runtime state that is lost on restart. This document compares three local
persistence options — (1) SQLite, (2) the existing in-memory architecture,
(3) an append-only JSONL/event log — and recommends a path forward without
implementing anything yet.

2. Current State
-----------------

2.1 In-memory registries (LocalAPIServer)
- Stored models, provider cards, platform cards, diagnostics, workflow state
- All held in Python dicts/lists; lost when the process exits
- No cross-process sharing; each `modelbridge serve` starts empty
- `PersistenceStore` (JSON) exists separately for credentials/profile data and
  is used by the credential store, not for API/runtime state

2.2 PersistenceStore (JSON-based)
- Atomic write via temp-file + rename (avoids partial writes)
- `doctor_check()` validates integrity; `CorruptionError` raised on bad JSON
- `MigrationManager` handles schema migrations
- Stores to a single JSON file under the platform config dir
- Survives restarts for the data it holds (credentials, profiles)
- Does NOT store API/runtime state (models, providers, diagnostics)

3. Option Comparison
---------------------

Criterion | (1) SQLite | (2) Existing in-memory | (3) JSONL event log
--- | --- | --- | ---
Reliability | ACID transactions, WAL mode, crash-safe | Lost on restart; no durability | Append-only; resilient to partial writes
Security | File-level permissions; SQL injection risk if unsanitized | No file exposure; state in RAM | Append-only; no updates/deletes (audit-friendly)
Complexity | Medium (schema, migrations, connection pooling) | Low (already implemented, works) | Low-medium (simple append/read)
Portability | Single file, serverless, works on Windows/Linux/macOS | N/A (in-process only) | Single file, works everywhere
Maintenance | Migration management, vacuuming, backup strategy | None (stateless) | Log rotation/compaction needed
Restart survival | Yes (file-backed) | No | Yes (replay from log)
Concurrent access | Built-in locking | Single process only | Single writer (append)
Cross-process | Yes (multiple readers, one writer) | No | Yes (append-only, multiple readers)

4. What State Disappears After Restart
---------------------------------------

From the in-memory architecture (LocalAPIServer), the following is lost on
every restart:

- Registered provider cards and their endpoints
- Registered platform cards and configuration semantics
- Stored model listings (fetched from providers at startup)
- Diagnostics snapshots
- Workflow definitions and in-flight workflow state
- Switch preview/approve pending state

From the existing JSON PersistenceStore, the following SURVIVES restart:

- OS-native credential store references (keyring IDs)
- Profile data
- Last-known configuration (if written to disk)

5. Recommendation
------------------

Adopt a hybrid approach:

1. Keep in-memory registries for runtime/API state (fast, ephemeral, rebuilt
   from provider discovery on each start). This matches the "local-first,
   connect-on-demand" design.

2. Extend the existing JSON PersistenceStore (or add a SQLite-backed store
   behind the same interface) for durable user data: credentials, profiles,
   configuration, license state, and audit logs.

3. Do NOT introduce SQLite for runtime API state — the complexity (schema
   migrations, connection management, locking) is not justified for state that
   is repopulated from provider discovery on every start.

4. If durable workflow history or audit trails are required later, layer an
   append-only JSONL event log on top of the JSON store.

Decision: Defer implementation. Keep current in-memory + JSON PersistenceStore
architecture. Re-evaluate after Phase 8 (credentials) and Phase 12 (workflows)
are implemented.

6. Risks and Open Questions
----------------------------

- Design partners have reported state resetting on restart (in-memory only).
- No migration path exists if a future SQLite store replaces the JSON store.
- Backup/restore procedure for the JSON store is undocumented.
- Concurrent `modelbridge serve` instances may race on the JSON file.

7. References
-------------

- `src/modelbridge/persistence/__init__.py` — PersistenceStore, MigrationManager
- `src/modelbridge/api/server.py` — LocalAPIServer in-memory registries
- `market-research/phase-3.1/versioning_decision.md` — version source of truth
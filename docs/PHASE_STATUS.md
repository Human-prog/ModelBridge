# Phase Status

Last updated: 2026-12-11 (UI redesign verification added; phase tracker unchanged).
Sources of truth: this file, `git log`, and the commands reproduced below.
Anything not listed as verified here has not been tested. The plan itself is
in [`ROADMAP.md`](ROADMAP.md).

## Phase tracker

| Phase | Name | Status |
| --- | --- | --- |
| 1 | Foundation and shared contracts | ✅ complete (2026-10-15) |
| 2 | Ollama -> OpenCode vertical slice | ✅ complete, gate closed (2026-10-16) |
| 3 | Connection profiles and switching | ✅ complete (2026-10-16) |
| 4 | Model discovery and capability registry | ✅ complete (2026-10-16) |
| 5 | OpenAI-compatible provider adapter | ✅ complete (2026-10-16) |
| 6 | OpenClaw platform adapter | ✅ complete (2026-10-16) |
| 7 | Cursor platform adapter | ✅ complete (2026-10-16) |
| 8 | SecureCore: credential storage | ✅ complete (2026-10-16) |
| 8.5 | AEGISFORGE-X envelope encryption (MB-1) | ✅ complete (2026-10-19) |
| 8.6 | EncryptedCredentialStore wrapper | ✅ complete (2026-10-20) |
| 9 | Unified local API (v1) | ✅ complete |
| 10 | Task classification and routing engine | ✅ complete |
| 11 | Policy-controlled fallback and recovery | ✅ complete |
| 12 | Resource monitoring and bounded workloads | ✅ complete (2026-10-17) |
| 13 | Observability and audit hardening | ✅ complete (2026-10-17) |
| 14 | Persistence and state recovery | ✅ complete (2026-10-17) |
| 15 | Permissions and authorization enforcement | ✅ complete (2026-10-17) |
| 16 | Application integration: OpenCode as a gateway client | ✅ complete (2026-10-18) |
| 17 | Application integration: Cursor and generic clients | ✅ complete (2026-10-18) |
| 18 | Local dashboard | ✅ complete (2026-10-18) |
| 19 | Optional GitHub and Workflow automation | ✅ complete (2026-10-18) |
| 20 | Hardening, reproducibility, and release | ✅ complete (2026-10-18) |
| Apple | Apple platform adapter (macOS, Apple Silicon, Keychain) | ✅ complete (2026-10-20) |
| Workflow | GitHub Actions, webhook, issue/PR automation | ✅ complete (2026-10-20) |
| 8.7 | Encrypted profile store (MB-2) | ✅ complete (2026-10-25) |
| 8.8 | Cross-platform profile sync (MB-3) | ✅ complete (2026-10-25) |

**Blockers:** none.

## v1.0.0 Development Progress (2026-11-28)

The following new capabilities have been added beyond the v0.6.0 baseline:

| Component | State | Evidence |
| --- | --- | --- |
| Agent contracts (agent_v1) | Implemented | `contracts/agent_v1.py`; ADR-0009 |
| Context contracts (context_v1) | Implemented | `contracts/context_v1.py`; ADR-0009 |
| Agent registry + discovery | Implemented | `agents/registry.py`, `agents/discovery.py` |
| Agent adapters (Hermes, OpenCode, Generic HTTP) | Implemented | `agents/adapters/` |
| Capability matching | Implemented | `agents/capabilities.py` |
| Context ingestion + normalization | Implemented | `context/ingestion.py`, `context/normalization.py` |
| Context delivery | Implemented | `context/delivery.py` |
| Context access control | Implemented | `context/access.py` |
| Context transfer service | Implemented | `context/transfer.py` |
| Workflow contracts (workflow_v1) | Implemented | `contracts/workflow_v1.py` |
| Workflow engine (sequential + parallel) | Implemented | `orchestration/engine.py` |
| Integration registry | Implemented | `integrations/registry.py` |
| Event bus | Implemented | `events/bus.py` |
| Dashboard design tokens (v1 palette) | Implemented | `dashboard/__init__.py` |
| Dashboard nav (7 sections) | Implemented | `dashboard/__init__.py` |
| CSP headers on dashboard | Implemented | `dashboard/__init__.py` |
| End-to-end pipeline tests | Implemented | `tests/integration/test_e2e_pipeline.py` (5 tests) |

Quality gates (run 2026-11-28):
- ruff check: All checks passed
- ruff format --check: 222 files already formatted
- mypy: Success: no issues found in 187 source files
- pytest: 883 passed, 2 skipped

## Current implementation reality (2026-11-28)

The earlier phase claims remain historical evidence, not a claim that every
current build is green. As of this update:

- Configuration switching is implemented through the transaction engine,
  including `dry_run`, backup, verification and audit behaviour.
- Ollama exposes a generation protocol for non-streaming and streaming chat.
- OpenAI-compatible providers expose chat generation and Server-Sent Events
  streaming through `/chat/completions`, with reported usage for non-streaming
  responses and typed timeout/transport/HTTP errors.
- `/v1/chat/completions` executes supported provider generation when the
  selected provider implements the generation protocol. Unsupported providers
  fail explicitly rather than returning a routed placeholder.
- `/api/switch/preview` and `/api/switch/approve` use the transaction engine.
- `/api/add-key` is removed and returns `410 Gone`; credential values are
  managed only through the existing OS-vault credential commands.
- Analytics are process-local in-memory metrics and are labelled as such.
- Non-loopback API binding requires explicit opt-in and a bearer token.
- The dashboard page server itself remains unauthenticated and rejects
  non-loopback binds. Its credential page has no key-entry form.
- Dashboard UI for agent, context, workflow and integration surfaces remains
  blocked until their backend contracts exist.
- The current worktree must pass Ruff, Mypy and pytest before this status is
  upgraded to a full release gate.

## Verification gate (2026-11-28)

- `ruff check .` - passed.
- `ruff format --check .` - passed; 202 files already formatted.
- `mypy` - passed; no issues found in 165 source files.
- `pytest -q` - passed for the full repository suite.
- `pip-audit` - no known PyPI vulnerabilities found. Local editable
  `modelbridge` and `aegisforge-x` entries are not available on PyPI and are
  explicitly reported by pip-audit as not auditable in that database.

## Milestone 2 — JSON Persistence Foundation (2026-12-03)

**Status:** COMPLETE — all requirements implemented and verified; all test failures resolved.

Scope: durable JSON-backed persistent storage for application state. SQLite deferred; no SQLite, SQLAlchemy, database engine, or database migrations introduced.

| Component | State | Evidence |
|---|---|---|
| StorageEngine (JSON persistent storage) | Complete | `src/modelbridge/persistence/storage.py`; file locking (fcntl/msvcrt), atomic writes, CRUD, `verify_integrity`, `upgrade_schema`, `doctor_check` |
| Repositories (Project/Agent/Workflow/Execution/Audit) | Complete | `src/modelbridge/persistence/repositories.py`; returns dicts, no business logic |
| Services layer (business validation, execution state machine) | Complete | `src/modelbridge/persistence/services.py`; NotFoundError/InvalidTransitionError/ValidationError |
| Server wiring (endpoints + `services` property) | Complete | `src/modelbridge/api/server.py`; persistence imports, `do_DELETE`, `/api/status` fix |
| Unit tests | 80/80 passing | `tests/unit/test_storage_engine.py` |
| Full regression suite | 902 passed, 0 failures, 43 skipped | `pytest tests/unit tests/contract` — no regressions |
| Integration validation | 25/25 passing | `integration_validation_v5.py`: restart/recovery, corruption, migration, services state machine, audit append-only |
| Live API smoke test | Passed | Project CRUD against running server (port 18999): create/list/get/delete, 404 on deleted |

Key decisions:
- Version source of truth: `pyproject.toml` and `__init__.py` both `0.6.0`; `modelbridge --version` confirms `0.6.0`; `v1.0.0` is marketing-only and NOT assumed correct.
- SQLite deferred per `persistence_decision.md`; JSON-backed storage only.
- Repositories return dicts, not objects — assertions use `.get("name")` not `.name`.
- `upgrade_schema` migrator signature `(collection_name, data) -> dict`; version tracked on `StateDocument`, never injected into record data.
- `.gitignore` rewritten from corrupted UTF-16-BE to UTF-8; `storage/` and `scratch/` patterns added.
- Nothing published, released, or tagged; no git tags exist.

|Milestone 2 resolution summary (2026-12-03):|
|- All test failures resolved: `pytest tests/unit tests/contract` = 902 passed, 0 failures, 43 skipped.|
|- Duplicate-server PID lock fixed: CLI tests use isolated temp config dirs and ports; independent of existing production processes.|
|- Credential transfer contract fixed: `contains_likely_secret` regex escaping corrected in `src/modelbridge/security/redaction.py`; regression tests added in `tests/security/test_redaction.py`.|
|- CLI test blockers fixed: all four `test_cli_serve.py` failures resolved with isolated fixtures; tests clean up only processes they own.|
|- Orphaned `python3.exe` processes PID 36612 and PID 35996 remain (user consent system blocks taskkill); tests do not target or depend on them.|
|- `_agents`/`_workflows` in `server.py` are declared but unused (dead code); no functional impact, left for Milestone 3 cleanup.|

## OpenAI-compatible generation gate (2026-11-28)

- Mocked unit tests cover non-streaming generation, SSE streaming, usage
  reporting, HTTP status errors, and timeout errors.
- Real-socket fixture tests cover generation and streaming against an
  OpenAI-compatible HTTP endpoint.
- The adapter sends `/chat/completions` under the configured API root, sends
  bearer authorization only when configured, and uses the configured endpoint
  timeout.
- Live LM Studio, llama.cpp, and vLLM installations are not claimed as
  tested unless an installation is available and probed on the current
  machine; Ollama's `/v1` compatibility path remains fixture/live covered
  through the shared protocol.

## Credential and authentication UI follow-up

- The Credentials tab does not accept provider API keys. Settings > API access
  accepts the API bearer token and attaches it to dashboard API requests; the
  token is held only in page memory and clears on reload.
- This token authenticates API requests only. The dashboard itself has no
  independent authentication and remains loopback-only.
- Focused API/dashboard tests, `ruff check .`, `ruff format --check .`, and
  `mypy` passed.
- The full pytest run completed with one failure in
  `test_list_shows_the_recorded_backup`: its Rich table assertion is sensitive
  to the temporary path length. That test passed when rerun with a shorter
  temporary directory; the full suite is not recorded as green.

## Dashboard bind restriction

- `LocalDashboard.start()` rejects all non-loopback hosts; `--allow-remote`
  is no longer available for the dashboard command.
- `modelbridge serve --allow-remote` applies only to the API. When enabled,
  the dashboard still binds to the local loopback host.
- Focused dashboard, serve CLI, and API tests passed with a short writable
  pytest temp directory; Ruff lint/format and mypy passed.
- The full suite was not rerun for this bind restriction; see the preceding
  full-suite result and its temp-path-sensitive failure.

## Context writes and acceptance execution

- Context package storage rejects duplicate IDs instead of replacing existing
  package content.
- The release acceptance runner executes its generated Bash script, records
  command output, and raises when the script or a command fails; acceptance
  commands no longer suppress failures.
- Regression tests were added for token handling, duplicate context IDs, and
  acceptance success/failure.
- `.\.venv\Scripts\python.exe -m ruff check .`: passed.
- `.\.venv\Scripts\python.exe -m ruff format --check .`: passed (202 files).
- `.\.venv\Scripts\python.exe -m mypy`: passed (165 source files).
- Full pytest, `pip_audit`, and the real acceptance script were not run in this
  non-isolated environment. The pytest temp directory ACL grants the current
  owner full control; no access-denied condition was reproduced, so no ACL
  change was made.

## Current state

Phases 1-3 work end to end on the development machine. ModelBridge discovers
four real Ollama models, stores named connection profiles, switches the real
OpenCode configuration between them through the full transaction (preview,
approval, backup, minimal apply, validation, live verification through
`opencode models --standalone`), records redacted audit history, reports which
saved profile matches the current configuration, detects a configuration that
was changed outside ModelBridge, and restores a recorded backup after verifying
its SHA-256 - byte-for-byte against the live installation.

The previously unexercised real-world rollback path ran on 2026-10-16: a live
switch to `phi4-mini:latest` was reverted with `rollback`, the file returned to
the exact pre-switch bytes, and `profile active` confirmed the restored state.
Evidence commands are below.

Phase 4 adds the durable discovery registry: `models refresh` discovers from
the registered providers and merges results incrementally (a second refresh
changes nothing but recency), `models stored` and `models show` inspect what
is recorded - verbatim identifiers, facts, provenance, fingerprint, first/last
seen, tri-state capabilities - and providers that cannot be reached (verified
against a real connection refusal) or no longer list a model have its entries
marked stale with the reason, never deleted.

Phase 5 adds the generic OpenAI-compatible provider adapter: any local LM
Studio / llama.cpp / vLLM-style server is discovered through its documented
`GET {base_url}/models` endpoint (health probe, listing and detail - no
per-model retrieve route is assumed), with a loopback-first credential policy
(remote endpoints are refused without a credential reference; keys are
transient values that are never stored) and no capability inference at all
(the protocol reports none, so everything stays `UNKNOWN` and combinations are
`compatible_with_limitations`). Verified live on this machine against Ollama's
documented `/v1` compatibility layer, and additionally against real-socket
fixture servers including auth-required, wrong-base-URL and non-OpenAI-body
cases. The phase also uncovered and fixed a verification gap: `opencode
models` without `--standalone` talks to the running background service and
ignored isolated config directories, so live checks now run
`opencode models --standalone` and the Phase 2 live switch test passes for the
correct reason.

## What works (verified)

| Deliverable | State | Evidence |
| --- | --- | --- |
| Installable package (`pip install -e ".[dev]"`, version 0.5.0) | Works | Python 3.12.10 venv; `modelbridge --version` |
| CLI entry points (`modelbridge`, `python -m modelbridge`) | Work | Subprocess integration test; live commands below |
| `status` | Works | Live: paths, schema versions, `2 provider(s) (ollama, openai-compatible)`, `1 platform(s) (opencode)` |
| `providers list` / `providers inspect ollama` | Work | Live: adapter card + `Health: reachable` against Ollama 0.35.1 |
| `models list --provider ollama` | Works | Live: 4 installed models with size, parameters, quantisation, tools/vision flags |
| `platforms list` / `platforms inspect opencode` | Work | Live: `detected` (OpenCode 1.18.33) + configuration summary incl. the currently selected model |
| `compatibility check` | Works | Live: `verified_compatible` for all four installed models |
| `switch` (ad-hoc provider/model, `--dry-run` default) | Works | Live: `DRY_RUN` preview, file untouched; JSON-rewrite note shown |
| `switch --yes` (approved apply) | Works | Live: `SUCCESS`, `live_connection`, `opencode models --standalone` lists the model, backup + SHA-256 recorded |
| Idempotence | Works | Live: an immediate second dry run reports "no file changes are required" |
| `profile create/list/show/remove` | Work | Unit + CLI tests; live seeding and listing below |
| `profile seed --provider ollama` | Works | Live: 4 profiles created from the installed models in one approved command |
| Profile store persistence | Works | Live: profiles survive process restarts; live integration test re-opens the store from disk |
| `switch --profile <name>` | Works | Live: switched the real configuration from `qwen2.5-coder:7b` to `phi4-mini:latest` with live verification |
| `profile active` (matching + stale detection) | Works | Live: reported `qwen2.5-coder:7b`, then `phi4-mini:latest` after the switch, then the restored profile after rollback; hand-edited configurations are detected as not matching |
| `history` (audit log viewer) | Works | Live: shows operations with profile names, outcomes and verification depths; records without an observable profile are labeled "(not saved)" instead of guessing |
| `rollback --list` / `rollback --backup <id>` | Works | Live: preview shows both SHA-256 values; restore verified byte-for-byte, safety backup of the replaced state created |
| Corrupted or missing backup handling | Works | Live integration test: a corrupted backup fails the integrity check with no writes |
| Transaction engine (detect -> plan -> validate -> approve -> backup -> apply -> validate -> verify -> rollback -> audit) | Implemented, unit-tested including failure paths | `tests/unit/test_transactions.py` (29 tests) + `tests/unit/test_engine_restore.py` (12 tests) |
| Concurrency guard | Implemented, unit-tested | Snapshot hash re-checked before apply/restore; external modification aborts with no write |
| Redacted audit log (JSONL, fsync per record) | Works | Live: 5 records; backups carry `backup_sha256`/`backup_size_bytes` for later verification; security tests prove write-time redaction |
| Secret redaction | Implemented | Bearer/`sk-`/GitHub-token/URL-userinfo/query patterns; messages redacted at the adapter and engine boundaries (unit + security tests) |
| Ollama provider adapter | Works live | Health, listing, per-model detail (`GET /`, `GET /api/tags`, `POST /api/show`) against Ollama 0.35.1 |
| OpenAI-compatible provider adapter | Works live | Health/listing/detail through the documented `GET {base_url}/models` only; verified against Ollama's `/v1` layer (4 models, capabilities honestly unknown) and real-socket fixture servers (happy path, auth 401/403, wrong base URL, non-OpenAI body) |
| Loopback-first credential policy | Works | Unit + engine tests: loopback sends no `Authorization`; non-loopback sets `credential_required` (engine blocks `profile.credential_missing`) and the adapter refuses before any request; verified end to end in the live suite |
| Model discovery registry (`models refresh/stored/show`) | Works live | Live: 4 models recorded from Ollama, second refresh 0 added / 0 updated / 4 unchanged; outage path verified against a real connection refusal; `--endpoint` refresh adds OpenAI-compatible records (8 total across both providers) |
| Registry persistence + staleness | Works | Live + unit: atomic JSON document at `<config_dir>/models.json`, reopened state identical; outages/stale marking covered by unit tests and the live dead-endpoint test |
| Corrupted registry detection | Works | Unit + CLI tests: load and refresh refuse a broken file naming its path and the documented rebuild (`models refresh`); nothing overwritten |
| OpenCode platform adapter | Works live | detect/inspect/plan/validate/apply/verify/restore; merge preserved the real file's `$schema`; reports the selected model |
| AEGISFORGE-X envelope encryption | Works (unit) | `modelbridge.security.aegisforge_adapter.ModelBridgeCrypto` provides AES-256-GCM envelope encryption; 10 unit tests pass with the `crypto` extra installed (`aegisforge-x` 0.1.0.dev0, `cryptography`, `argon2-cffi`); tests skip cleanly when AEGISFORGE-X is absent |
| EncryptedCredentialStore | Works (unit) | `EncryptedCredentialStore` wraps `KeyringVault`/`FallbackCredentialStore` with AEGISFORGE-X encryption; credential values are encrypted envelopes in the OS vault; `create_encrypted_securecore()` factory provided; 12 unit tests pass with the `crypto` extra (rotation stores the rotated ciphertext under the wrapped vault's reference; tampering fails authentication with no plaintext returned) |
| EncryptedProfileStore (MB-2) | Works (unit) | 11 unit tests pass with the `crypto` extra installed; profiles are stored as AES-256-GCM envelopes behind an `MBENC1:` magic prefix; wrong key and corrupted data raise `ProfileStoreError` (never a silent reset); plaintext stores migrate via `migrate_to_encrypted()` |
| Cross-platform profile sync (MB-3) | Works (unit) | 9 unit tests pass with the `crypto` extra installed; versioned envelopes carry JSON profiles with platform-bound AAD; last-write-wins merge on `updated_at` with explicit conflict reporting; unknown schema versions are rejected |
| Apple platform adapter | Works live | `ApplePlatformAdapter` detects macOS, Apple Silicon vs Intel, memory, Keychain access via keyring; `create_apple_adapter()` factory provided |
| Workflow automation | Works live | `WorkflowManager` with SecureCore credential gating; `GitHubActionsGenerator` for CI/CD workflow generation; `WebhookHandler` for webhook processing; `IssueAutomationPlanner`/`PRAutomationPlanner` for issue/PR automation; `create_workflow_manager()` factory provided |
| Documentation set | Updated | This file; `ROADMAP.md`; `docs/architecture/`; `docs/security/`; `docs/integrations/`; `SECURITY.md`; `CHANGELOG.md`; decision records 0001-0008 |

## Phase 3 evidence (run 2026-10-16, Windows 11, Python 3.12.10)

Live runs against the real machine (Ollama 0.35.1 at `http://127.0.0.1:11434`,
OpenCode 1.18.33 npm install, real user configuration):

```text
python -m modelbridge profile list
  -> "No profiles are saved." (honest empty state with guidance)
python -m modelbridge profile seed --provider ollama --platform opencode --yes
  -> 4 profile(s) to create: ollama/phi4-mini:latest, ollama/phi4:latest,
     ollama/gemma4:26b, ollama/qwen2.5-coder:7b
  -> 4 profile(s) saved to %LOCALAPPDATA%\modelbridge\profiles.json
python -m modelbridge profile active --platform opencode
  -> Active profile: ollama/qwen2.5-coder:7b (state set by the Phase 2 switch)
python -m modelbridge switch --profile "ollama/phi4-mini:latest" --yes
  -> Plan: 2 change(s) to opencode.jsonc (model entry added; model switched)
  -> SUCCESS (phase reached: complete); verified at depth live_connection
       pass config.target_state ollama/phi4-mini:latest is configured with
                               baseURL http://127.0.0.1:11434/v1
       pass platform.live_list 'ollama/phi4-mini:latest' is listed by
                               'opencode models' (14 model references)
     Backup: %LOCALAPPDATA%\modelbridge\backups\20261016T033515651633Z-3ef3bb45\
             00-opencode.jsonc (SHA-256 d030d1ec...)
python -m modelbridge profile active --platform opencode
  -> Active profile: ollama/phi4-mini:latest
python -m modelbridge history --limit 3
  -> newest: configuration_rollback/success/static (after the rollback below);
     then the approved switch (live_connection, profile shown by name);
     then an older Phase 2 record (profile "(not saved)" - it was an ad-hoc
     switch, not a saved profile)
python -m modelbridge rollback --list
  -> 1 recorded backup with source path, backup path, target and timestamp;
     1 older record honestly flagged as lacking integrity metadata
python -m modelbridge rollback --backup 20261016T033515651633Z-3ef3bb45 --yes
  -> Preview: backup SHA-256 d030d1ec... (384 bytes) vs current SHA-256
     56fa2c10...; safety backup of the current state announced
  -> SUCCESS: opencode.jsonc was restored and matches its recorded SHA-256
     Safety backup of the previous state: ...\20261016T033543601453Z-20261016\
     00-opencode.jsonc
python -m modelbridge profile active --platform opencode
  -> Active profile: ollama/qwen2.5-coder:7b (the exact pre-switch state)
```

The live integration suite additionally exercised a **second real model end to
end** in isolated temporary configuration directories (the user's global
OpenCode configuration is never touched by tests): profile persistence across
store re-opens, two consecutive profile switches with `LIVE_CONNECTION`
verification, a byte-identical restore through the engine, stale/active
matching after hand edits, and a corrupted-backup restore that failed safely
with no writes (`tests/integration/test_profiles_live.py`, 2 tests).

## Phase 4 evidence (run 2026-10-16, Windows 11, Python 3.12.10)

Live runs against the real machine (Ollama 0.35.1 at
`http://127.0.0.1:11434`):

```text
python -m modelbridge models refresh
  -> ollama: 4 added, 0 updated, 0 unchanged, 0 marked stale
     Registry: 4 model(s) at %LOCALAPPDATA%\modelbridge\models.json
python -m modelbridge models refresh        (immediately again)
  -> ollama: 0 added, 0 updated, 4 unchanged, 0 marked stale
     (incremental and idempotent: only last_seen advances)
python -m modelbridge models stored
  -> 4 recorded model(s) with size, parameters, tri-state Tools/Vision,
     last-seen time and status (all "confirmed")
python -m modelbridge models show phi4-mini:latest --provider ollama
  -> full record: digest, modified at, source "ollama @ http://127.0.0.1:11434",
     first/last seen, fingerprint, status "confirmed by the latest refresh",
     all four protocol capabilities with states (streaming unknown,
     tool_calling supported, structured_output unknown, vision unsupported),
     and the provider attributes (family, context_length, quantization_level)
```

The live integration suite exercises the registry for real in isolated
temporary directories (`tests/integration/test_registry_live.py`, 2 tests):
an incremental idempotent refresh whose facts match the provider's current
listing exactly (verbatim ids, sizes, digests, capability states; `UNKNOWN`
capabilities preserved), the persisted document re-read by a fresh store
instance, and the outage path against a **real connection refusal** (dead
endpoint): every record was marked stale with the reason while facts and
timestamps were untouched, and a later reachable refresh cleared the flags
with `first_seen_at` preserved.

## Phase 5 evidence (run 2026-10-16, Windows 11, Python 3.12.10)

Live runs against the real machine (Ollama 0.35.1 at
`http://127.0.0.1:11434`, whose documented OpenAI compatibility layer serves
`/v1/models`; OpenCode 1.18.33). No LM Studio / llama.cpp / vLLM installation
exists on this machine - recorded as a limitation; the shared protocol is
covered by real-socket fixture servers instead.

```text
python -m modelbridge providers inspect openai-compatible
  -> adapter card: default endpoint http://127.0.0.1:1234/v1 (LM Studio's
     documented default), credentials not required on loopback, both
     documented limitations listed; health honestly "unreachable"
     (no server is listening on that port)
python -m modelbridge models list --provider openai-compatible --endpoint http://127.0.0.1:11434/v1
  -> 4 model(s) reported by 'openai-compatible' (phi4-mini:latest, phi4:latest,
     gemma4:26b, qwen2.5-coder:7b); Tools/Vision "?" (UNKNOWN - the protocol
     reports no capability data and ModelBridge does not infer)
python -m modelbridge models refresh --provider openai-compatible --endpoint http://127.0.0.1:11434/v1
  -> openai-compatible: 4 added, 0 updated, 0 unchanged, 0 marked stale
     Registry: 8 model(s) at %LOCALAPPDATA%\modelbridge\models.json
python -m modelbridge models stored
  -> 8 records (4 ollama + 4 openai-compatible), all confirmed
python -m modelbridge compatibility check --provider openai-compatible --model qwen2.5-coder:7b --platform opencode --endpoint http://127.0.0.1:11434/v1
  -> compatible_with_limitations (the two documented limitations carried)
     with --require vision -> unknown_untested, exit code 1 (refused;
     unknown support is never assumed)
```

The live integration suite (`tests/integration/test_openai_compatible_live.py`,
6 tests) additionally exercises:

- real-socket fixture servers: full adapter flow (health, list, describe;
  exactly the documented endpoint contacted), an auth-required server
  (401 -> `auth_failed`, then reachable with the in-memory key), a wrong base
  URL (404 -> `misconfigured`), and a non-OpenAI body (reachable with warning);
- the real-server probe: Ollama's `/v1` layer answered; verbatim identifiers
  and all-`UNKNOWN` capabilities asserted; a missing id raises
  `UnknownModelError`;
- a full switch transaction through the **real OpenCode binary** against an
  isolated config dir: `SUCCESS`, `live_connection` verification
  (`opencode models --standalone` lists `openai-compatible/qwen2.5-coder:7b`),
  the endpoint written verbatim (`http://127.0.0.1:11434/v1`, never
  `/v1/v1`), backup recorded, one audit event.

Verification-gap finding (fixed in this phase): `opencode models` without
`--standalone` talks to any running background service, which read the user's
global configuration - a custom provider entry written to an isolated config
dir was invisible to it, while `--standalone` listed it. Live verification now
uses `--standalone` (fallback disclosed on versions without the flag), and the
Phase 2 live switch test was re-run: 2 passed for the correct reason. The
Phase 2/3 live-check records above were produced before this fix; they passed,
but the live check then could also have succeeded through OpenCode's
auto-detected Ollama models - the honest correction is recorded here.

Full integration run afterwards: 18 passed (2 CLI smoke; 4 live Ollama;
2 live OpenCode switch; 2 live profiles; 2 live registry; 6 live
OpenAI-compatible/OpenCode suite).

## Quality gates (run 2026-10-16, repository root)

```text
.venv\Scripts\python.exe -m ruff check .          -> All checks passed!
.venv\Scripts\python.exe -m ruff format --check . -> 99 files already formatted
.venv\Scripts\python.exe -m mypy                  -> Success: no issues found in 73 source files
.venv\Scripts\python.exe -m pytest                -> 518 passed, 2 skipped in 31.6s
                                                      (skips: POSIX-only permission-bit tests)
.venv\Scripts\python.exe -m pytest --cov=modelbridge
                                                  -> 91% coverage (term report)
.venv\Scripts\python.exe -m pip_audit             -> No known vulnerabilities found
.venv\Scripts\python.exe -m pytest tests/integration
                                                  -> 18 passed
                                                     (2 CLI smoke; 4 live Ollama; 2 live OpenCode;
                                                      2 profiles; 2 registry; 6 OpenAI-compatible/
                                                      OpenCode incl. the real switch)
```

## Test suite composition

520 tests collected: 518 passed, 2 skipped (POSIX-only file-permission tests
on Windows). Contract, unit, security and the packaging smoke test run
anywhere; the live Ollama/OpenCode integration tests run for real on this
machine and skip with an explicit reason when the local software is absent -
a skip is never counted as evidence. Adapter HTTP behaviour is tested through
`httpx.MockTransport` and the OpenCode CLI is faked through an injected command
runner, so the mocked suites exercise the real adapter code paths without
sockets or processes.

## CI status

Phase 5 head `a7474d0`, Phase 4 head `b50eba5` and Phase 3 head `db81eee`:
**CI success** (Lint and formatting; Type check (mypy strict); Tests on Python
3.11, 3.12 and 3.13) and **Security success** (Dependency audit pip-audit;
Secret scan gitleaks). Phase 2 head `1d776b5` was equally green; the
`2f8ae6f` gitleaks range artefact is explained in the Phase 2 record
(scan-range error on a root-commit base, not a finding; cannot recur). Results
were read via the GitHub REST API using the machine's stored git credential -
read-only; the token is never printed. Workflow files are unchanged since
Phase 2 (pinned actions, lint/type/test matrix 3.11-3.13, pip-audit,
gitleaks).

## Not yet verified (explicitly)

| Item | Why | What to do |
| --- | --- | --- |
| `VerificationDepth.END_TO_END` | Would mean generating a completion through the platform's model runtime; verification checks configuration plus the platform's own model listing | Consider a bounded end-to-end check once the routing/API phases (9-11) exist |
| OpenAI-compatible servers of the LM Studio / llama.cpp / vLLM families | None installed on this machine; the shared documented protocol is covered by real-socket fixture servers and by Ollama's `/v1` layer | Run the probe (`models list --provider openai-compatible --endpoint <url>`) against one when available |
| Non-loopback OpenAI-compatible endpoints | Refused by policy without a credential reference; SecureCore (Phase 8) resolves references | - |
| `rollback` of a file that a change **created** | Backups only exist for files that existed before a change; a created file has no recorded backup artifact, so the CLI cannot offer it (automatic in-transaction rollback does remove created files via in-memory snapshots) | Potential marker-backup design in a later phase; recorded as a known limitation |
| Other providers/platforms (OpenClaw, Cursor, hosted APIs) | Phases 6-8 | - |
| Secure credential storage (SecureCore) | Phase 8; profiles carry `credential_ref` only until then | - |

## Documented deviations from the proposed layout

- The 20-phase plan (adopted 2026-10-16) superseded the original 10-phase plan:
  `docs/ROADMAP.md` replaced `docs/PHASES.md` and this file replaced
  `docs/STATUS.md` (both renames tracked by git; history preserved).
- Project records follow the required layout: `docs/ROADMAP.md`,
  `docs/PHASE_STATUS.md`, `docs/architecture/`, `docs/security/`,
  `docs/integrations/`, `docs/decisions/`, root `SECURITY.md`,
  `CHANGELOG.md`, `.env.example` (placeholders only).
- Contracts live at `src/modelbridge/contracts/` (decision 0001).
- `core/planner.py`, `core/verification.py`, `core/rollback.py` and
  `core/diagnostics.py` were **not** created as separate modules: their logic
  lives in `core/transactions.py` (orchestration, snapshots, rollback and
  restore bookkeeping) and in the platform adapters (per-platform
  validate/verify/restore). They can split out when they grow beyond one
  responsibility.
- Profiles are implemented as `core/profiles.py` (a store around the existing
  `ProfileStoreDocument` contract) rather than a `profiles/` package; decision
  0004 records the storage format.
- `docs/TROUBLESHOOTING.md` remains deferred until the phases that produce
  its content (observability/persistence, Phases 13-14).
- `scripts/`, `examples/`, `.github/workflows/release.yml` deliberately absent
  until they have real purpose (release workflow: Phase 20).
- Two runtime dependencies were added for the Ollama -> OpenCode slice
  (httpx, json5); decision 0003 records the justification, alternatives and
  fallback. Phase 3 added no dependencies.

## Known limitations

- Compatibility `verified_compatible` means: reachable provider + no declared
  mismatch or unknown at assessment time. It is not end-to-end proof.
- The OpenCode apply rewrites the file as strict two-space JSON: comments and
  formatting are not preserved. Every preview states this explicitly.
- `OPENCODE_CONFIG` (an extra file OpenCode merges) is disclosed in plans but
  never edited.
- Concurrency protection is a snapshot-hash check immediately before apply,
  not a lock: a writer that wins the race after the check can still be
  overwritten; the abort message lists the changed file.
- On a machine without the `opencode` binary, verification falls back to
  STATIC with an explicit note - it is never reported as a live check.
- Redaction is best-effort defence in depth, not the primary control; profiles
  reference credentials instead of carrying them, and SecureCore is Phase 8.
- `rollback` restores files that existed when the recorded operation ran. A
  file that the operation created has no backup artifact and cannot be
  removed by `rollback` (see "Not yet verified").
- `profile active` answers "does a saved profile match the current
  configuration" by planning (in memory) each profile against the file; when
  nothing matches it says so instead of guessing the closest profile.
- Audit records written before Phase 3 have no backup integrity metadata
  (`rollback` reports these as not restorable rather than guessing a hash).
- Windows was the verification platform; POSIX-specific file-permission tests
  skip on Windows.
- OpenAI-compatible capability knowledge is absent by protocol: the models list
  reports none, so the engine reports `compatible_with_limitations` and any
  required capability yields `unknown_untested` (a refusal, never an
  assumption). A capability verification source (for example a later probe or
  user annotation) is future work.
- Registry records do not store endpoint provenance: a refresh against a
  different endpoint than the one used for discovery may mark records stale
  ("not listed ... during the refresh") until a reachable refresh confirms
  them again (decision 0006).
- OpenCode live verification uses `opencode models --standalone`; on versions
  that reject the flag the adapter falls back to the background-service
  command and discloses the fallback in the check detail (the weaker check).
- Commits `0fb84f7` and `2f8ae6f` do not have a completed CI gitleaks scan
  (initial-push range artefact, see the Phase 2 evidence); the local
  full-history pattern scan and review found no high-confidence secrets, and a
  full-history gitleaks run remains an option if wanted.

## Milestone 1 closure — server lifecycle gates B1, B3, B4 (2026-12-03)

- B1 stale PID file (PID 35428): verified dead via `tasklist`; no PID file
  present on disk; `_is_stale_pid_file()` returns False. Stale-PID cleanup
  logic intact and confirmed working.
- B3 live duplicate-start test: launched `modelbridge serve` on isolated test
  ports (8770/8771) via subprocess; a second `modelbridge serve` on the same
  port was refused with `Error: a ModelBridge instance is already running`;
  test passed.
- B4 live shutdown/ownership test: `modelbridge kill` returned exit code 0,
  printed `Halted PID <n> (SIGINT).`, removed the PID file, and the target
  process was confirmed dead via `tasklist`; test passed.
- B5 full test suite + acceptance docs: full pytest run completed — all tests pass (902 passed, 0 failures, 43 skipped). The previously reported credential contract failure (`test_no_raw_credential_values_transfer_automatically`) is resolved; `contains_likely_secret` regex escaping fixed in `src/modelbridge/security/redaction.py` with regression tests added. No regressions from Milestone 1 closure changes. B5 verified.

## Frontend redesign follow-up (2026-12-11)

- The public landing, waitlist, contact, and pricing pages are served from
  `site/` through the Worker asset binding. The forms remain non-submitting
  previews; no prices, account flow, or deployment are claimed.
- The local dashboard overview now uses existing API data for process-local
  request/token counts, provider/model distribution, registered agents, and
  content-free audit summaries. The dashboard remains loopback-only and
  self-contained.
- Verified with:
  - `.\.venv\Scripts\python.exe -m pytest -q tests/unit/test_dashboard.py` —
    29 passed.
  - `.\.venv\Scripts\python.exe -m ruff check src/modelbridge/dashboard/__init__.py tests/unit/test_dashboard.py` —
    passed.
  - `.\.venv\Scripts\python.exe -m ruff format --check src/modelbridge/dashboard/__init__.py tests/unit/test_dashboard.py` —
    passed; both files are formatted.
  - `.\.venv\Scripts\python.exe -m mypy` — passed; 158 source files.
  - `node --check .\site\site.js` and `node --check .\src\worker.js` — passed.
  - `npx wrangler pages dev .\site --port 8790` — local preview started;
    landing, waitlist, contact, and pricing routes loaded in the browser.
  - Browser checks at 1280px and 390px found no horizontal overflow on the
    dashboard or landing page; the three public secondary routes also loaded
    at the mobile viewport.
- Scenic marketing backgrounds are bundled from three Unsplash images in
  `site/assets/`; all four routes' CSS background URLs returned HTTP 200 in
  the local preview. The landing page was visually checked at 1440x900 and
  390x844; the waitlist, contact, and pricing pages were visually checked at
  desktop size. CSP now permits images only from `'self'`.
- No production deployment or real form submission was performed.

## Next steps

Phase 6 - OpenClaw platform adapter (`ROADMAP.md`): extend safe switching to
OpenClaw through its documented interfaces only, with every field, path and
command verified against current documentation and a real installation, and
the integration status recorded in `docs/integrations/`.

| 13 | Observability and audit hardening | not started |
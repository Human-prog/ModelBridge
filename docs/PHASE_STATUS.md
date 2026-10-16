# Phase Status

Last updated: 2026-10-16 (Phase 3 complete: connection profiles, model
switching, operation history and recorded-backup rollback). Sources of truth:
this file, `git log`, and the commands reproduced below. Anything not listed as
verified here has not been tested. The plan itself is in
[`ROADMAP.md`](ROADMAP.md).

## Phase tracker

| Phase | Name | Status |
| --- | --- | --- |
| 1 | Foundation and shared contracts | ✅ complete (2026-10-15) |
| 2 | Ollama -> OpenCode vertical slice | ✅ complete, gate closed (2026-10-16) |
| 3 | Connection profiles and switching | ✅ complete (2026-10-16) |
| 4-20 | As listed in `ROADMAP.md` | not started |

**Blockers:** none.

## Current state

Phases 1-3 work end to end on the development machine. ModelBridge discovers
four real Ollama models, stores named connection profiles, switches the real
OpenCode configuration between them through the full transaction (preview,
approval, backup, minimal apply, validation, live verification through
`opencode models`), records redacted audit history, reports which saved profile
matches the current configuration, detects a configuration that was changed
outside ModelBridge, and restores a recorded backup after verifying its
SHA-256 - byte-for-byte against the live installation.

The previously unexercised real-world rollback path ran on 2026-10-16: a live
switch to `phi4-mini:latest` was reverted with `rollback`, the file returned to
the exact pre-switch bytes, and `profile active` confirmed the restored state.
Evidence commands are below.

## What works (verified)

| Deliverable | State | Evidence |
| --- | --- | --- |
| Installable package (`pip install -e ".[dev]"`, version 0.3.0) | Works | Python 3.12.10 venv; `modelbridge --version` |
| CLI entry points (`modelbridge`, `python -m modelbridge`) | Work | Subprocess integration test; live commands below |
| `status` | Works | Live: paths, schema versions, `1 provider(s) (ollama)`, `1 platform(s) (opencode)` |
| `providers list` / `providers inspect ollama` | Work | Live: adapter card + `Health: reachable` against Ollama 0.35.1 |
| `models list --provider ollama` | Works | Live: 4 installed models with size, parameters, quantisation, tools/vision flags |
| `platforms list` / `platforms inspect opencode` | Work | Live: `detected` (OpenCode 1.18.33) + configuration summary incl. the currently selected model |
| `compatibility check` | Works | Live: `verified_compatible` for all four installed models |
| `switch` (ad-hoc provider/model, `--dry-run` default) | Works | Live: `DRY_RUN` preview, file untouched; JSON-rewrite note shown |
| `switch --yes` (approved apply) | Works | Live: `SUCCESS`, `live_connection`, `opencode models` lists the model, backup + SHA-256 recorded |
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
| OpenCode platform adapter | Works live | detect/inspect/plan/validate/apply/verify/restore; merge preserved the real file's `$schema`; reports the selected model |
| Documentation set | Updated | This file; `ROADMAP.md`; `docs/architecture/`; `docs/security/`; `docs/integrations/`; `SECURITY.md`; `CHANGELOG.md`; decision records 0001-0004 |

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

## Quality gates (run 2026-10-16, repository root)

```text
.venv\Scripts\python.exe -m ruff check .          -> All checks passed!
.venv\Scripts\python.exe -m ruff format --check . -> 86 files already formatted
.venv\Scripts\python.exe -m mypy                  -> Success: no issues found in 63 source files
.venv\Scripts\python.exe -m pytest                -> 411 passed, 2 skipped in 12.8s
                                                      (skips: POSIX-only permission-bit tests)
.venv\Scripts\python.exe -m pytest --cov=modelbridge
                                                  -> 91% coverage (term report)
.venv\Scripts\python.exe -m pip_audit             -> No known vulnerabilities found
                                                      (local "modelbridge" package skipped: not on PyPI)
.venv\Scripts\python.exe -m pytest tests/integration
                                                  -> 10 passed in 7.3s
                                                     (2 CLI smoke; 4 live Ollama; 4 live OpenCode
                                                      incl. profile switch + rollback)
```

## Test suite composition

413 tests collected: 411 passed, 2 skipped (POSIX-only file-permission tests on
Windows). Contract, unit, security and the packaging smoke test run anywhere;
the live Ollama/OpenCode integration tests run for real on this machine and
skip with an explicit reason when the local software is absent - a skip is
never counted as evidence. Adapter HTTP behaviour is tested through
`httpx.MockTransport` and the OpenCode CLI is faked through an injected command
runner, so the mocked suites exercise the real adapter code paths without
sockets or processes.

## CI status

Phase 3 head `db81eee` (pushed 2026-10-16; results read via the GitHub REST
API using the machine's stored git credential - read-only, token never
printed):

```text
db81eee  CI        success  Lint and formatting; Type check (mypy strict);
                            Tests (Python 3.11); Tests (3.12); Tests (3.13)
db81eee  Security  success  Dependency audit (pip-audit);
                            Secret scan (gitleaks): scanned the pushed commit
```

Workflow files are unchanged since Phase 2 (pinned actions, lint/type/test
matrix 3.11-3.13, pip-audit, gitleaks). Earlier evidence: CI and Security
green on Phase 2 head `1d776b5`; the `2f8ae6f` gitleaks range artefact is
explained in the Phase 2 record (scan-range error on a root-commit base, not a
finding; cannot recur).

## Not yet verified (explicitly)

| Item | Why | What to do |
| --- | --- | --- |
| `VerificationDepth.END_TO_END` | Would mean generating a completion through the platform's model runtime; verification checks configuration plus the platform's own model listing | Consider a bounded end-to-end check once the routing/API phases (9-11) exist |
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
- Commits `0fb84f7` and `2f8ae6f` do not have a completed CI gitleaks scan
  (initial-push range artefact, see the Phase 2 evidence); the local
  full-history pattern scan and review found no high-confidence secrets, and a
  full-history gitleaks run remains an option if wanted.

## Next steps

Phase 4 - model discovery and capability registry (`ROADMAP.md`): a
provider-agnostic model registry with per-model capability facts sourced from
providers, the confidence rules for unknown capabilities, and the CLI
surfaces (`models search/show` or equivalent) that later routing phases build
on.

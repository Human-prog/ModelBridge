# Phase Status

Last updated: 2026-10-16 (20-phase roadmap adopted; records migrated to the
required layout; Phases 1-2 complete).
Sources of truth: this file, `git log`, and the commands reproduced below.
Anything not listed as verified here has not been tested. The plan itself is
in [`ROADMAP.md`](ROADMAP.md).

## Phase tracker

| Phase | Name | Status |
| --- | --- | --- |
| 1 | Foundation and shared contracts | ✅ complete (2026-10-15) |
| 2 | Ollama -> OpenCode vertical slice | ✅ complete, gate closed (2026-10-16) |
| 3 | Connection profiles and switching | next - not started |
| 4-20 | As listed in `ROADMAP.md` | not started |

**Blockers:** none.

## Current state

The vertical slice works end to end on the development machine: it discovered
four real Ollama models, produced a minimal preview, applied an approved
change to a real OpenCode configuration with a backup, verified the live
result through `opencode models` (`VerificationDepth.LIVE_CONNECTION`) and
wrote a redacted audit record. Simulated failures (apply, post-validation,
verification, rollback, concurrent modification) are covered by unit tests.
The real rollback path has not been exercised against the live installation -
no failure occurred - see "Not yet verified".

Phases 1-2 are pushed to the private GitHub repository and CI is verified: the
CI and Security workflows pass on the Phase 2 head commit (evidence below,
including one historical gitleaks range artefact explained in full).

## What works (verified)

| Deliverable | State | Evidence |
| --- | --- | --- |
| Installable package (`pip install -e ".[dev]"`, version 0.2.0) | Works | Python 3.12.10 venv; `modelbridge --version` |
| CLI entry points (`modelbridge`, `python -m modelbridge`) | Work | Subprocess integration test; live commands below |
| `status` | Works | Live: paths, schema versions, `1 provider(s) (ollama)`, `1 platform(s) (opencode)` |
| `providers list` / `providers inspect ollama` | Work | Live: adapter card + `Health: reachable (8.8 ms)` against Ollama 0.35.1 |
| `models list --provider ollama` | Works | Live: 4 installed models with size, parameters, quantisation, tools/vision flags |
| `platforms list` / `platforms inspect opencode` | Work | Live: `detected` (OpenCode 1.18.33) + configuration summary of `opencode.jsonc` |
| `compatibility check` | Works | Live: `verified_compatible` for all four installed models |
| `switch --dry-run` | Works | Live: `DRY_RUN`, 2 planned changes, file untouched, JSON-rewrite note shown |
| `switch --yes` (approved apply) | Works | Live: `SUCCESS`, `live_connection`, `opencode models` lists `ollama/qwen2.5-coder:7b`, backup + SHA-256 recorded |
| Idempotence | Works | Live: an immediate second dry run reports "no file changes are required" |
| Transaction engine (detect -> plan -> validate -> approve -> backup -> apply -> validate -> verify -> rollback -> audit) | Implemented, unit-tested including failure paths | `tests/unit/test_transactions.py` (29 tests) |
| Concurrency guard | Implemented, unit-tested | Snapshot hash re-checked before apply; external modification aborts with no write and lists the changed file |
| Rollback | Implemented, unit-tested with simulated failures | Restores existing files, removes created files; a failing rollback is reported with `rollback_succeeded=false`, `user_action_required=true` and the backup location |
| Redacted audit log (JSONL, fsync per record) | Works | Live: 2 records (dry run + approved apply); security tests prove write-time redaction |
| Secret redaction | Implemented | Bearer/`sk-`/GitHub-token/URL-userinfo/query patterns; messages redacted at the adapter and engine boundaries (unit + security tests) |
| Ollama provider adapter | Works live | Health, listing, per-model detail (`GET /`, `GET /api/tags`, `POST /api/show`) against Ollama 0.35.1 |
| OpenCode platform adapter | Works live | detect/inspect/plan/validate/apply/verify/restore; merge preserved the real file's `$schema` |
| Documentation set | Updated | This file; `ROADMAP.md`; `docs/architecture/`; `docs/security/`; `docs/integrations/`; `SECURITY.md`; `CHANGELOG.md`; ADR-0003 |

## Verification evidence (run 2026-10-15, Windows 11, Python 3.12.10)

Quality gates (repository root):

```text
.venv\Scripts\python.exe -m ruff check .          -> All checks passed!
.venv\Scripts\python.exe -m ruff format --check . -> 78 files already formatted
.venv\Scripts\python.exe -m mypy                  -> Success: no issues found in 56 source files
.venv\Scripts\python.exe -m pytest -q             -> 328 passed, 2 skipped in 13.6s
                                                     (skips: POSIX-only permission-bit tests)
.venv\Scripts\python.exe -m pytest --cov=modelbridge
                                                  -> 92% coverage (term report)
.venv\Scripts\python.exe -m pip_audit             -> No known vulnerabilities found
                                                     (local "modelbridge" package skipped: not on PyPI)
```

Live runs against the real machine (Ollama 0.35.1 at `http://127.0.0.1:11434`,
OpenCode 1.18.33 npm install):

```text
python -m modelbridge providers inspect ollama
  -> Health: reachable (8.8 ms)
python -m modelbridge models list --provider ollama
  -> 4 model(s): phi4-mini:latest, phi4:latest, gemma4:26b, qwen2.5-coder:7b
python -m modelbridge platforms inspect opencode
  -> Detection: detected (version 1.18.33)
python -m modelbridge compatibility check --provider ollama --model <each installed model> --platform opencode
  -> verified_compatible (all four)
python -m modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform opencode --dry-run
  -> DRY_RUN (phase preview): 2 change(s) to opencode.jsonc; nothing was written
python -m modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform opencode --yes
  -> SUCCESS (phase reached: complete); verified at depth live_connection
       pass config.parse        opencode.jsonc is valid JSON/JSONC
       pass config.target_state ollama/qwen2.5-coder:7b is configured with
                                baseURL http://127.0.0.1:11434/v1
       pass platform.live_list  'ollama/qwen2.5-coder:7b' is listed by
                                'opencode models' (11 model references)
     backup: %LOCALAPPDATA%\modelbridge\backups\<timestamp>-<id>\00-opencode.jsonc
             (SHA-256 4e901f9e...)
opencode models
  -> includes ollama/qwen2.5-coder:7b
python -m modelbridge switch ... --dry-run      (after the apply)
  -> DRY_RUN: "no file changes are required" (idempotent)
audit: %LOCALAPPDATA%\modelbridge\audit\operations.jsonl
  -> 2 redacted records: configuration_preview/dry_run;
     configuration_apply/success (approved=true, verification_depth=live_connection,
     user_action_required=false)
pytest tests/integration -v
  -> 6 passed (4 x live Ollama; 2 x live OpenCode, including a full switch
     transaction against a temporary OPENCODE_CONFIG_DIR - the user's global
     OpenCode configuration is never touched by the live tests)
```

GitHub Actions (private repository; results read 2026-10-16 via the GitHub
REST API using the machine's stored git credential - read-only, token never
printed):

```text
1d776b5  CI        success  Lint and formatting; Type check (mypy strict);
                            Tests (Python 3.11); Tests (3.12); Tests (3.13)
1d776b5  Security  success  Dependency audit (pip-audit); Secret scan
                            (gitleaks): scanned the pushed commit,
                            "No leaks detected"
2f8ae6f  CI        success
2f8ae6f  Security  failure  gitleaks job: scanner range error, not a finding
```

The `2f8ae6f` gitleaks failure is explained in full: the action built the scan
range `0fb84f7^..2f8ae6f`, where `0fb84f7` is the repository's root commit,
so the `^` parent cannot resolve in any clone; git wrote to stderr, gitleaks
aborted ("failed to scan Git repository: stderr is not empty") and the action
reported "Unexpected exit code [1]". gitleaks itself reported "no leaks found
in partial scan" - no finding was detected, but that partial scan is not
counted as coverage. The edge case requires the push's base to be the root
commit and cannot recur; both workflows are green on the current head. A
local `git log -p --all` regex scan of the full history also found no
high-confidence secret patterns (complementary check, not a gitleaks
substitute).

Only the declared path (`opencode.jsonc`) was written by the live apply; the
pre-existing `$schema` key survived, confirming merge semantics on the real
file.

## Test suite composition

330 tests collected: 328 passed, 2 skipped (POSIX-only file-permission tests
on Windows). Contract, unit, security and the packaging smoke test run
anywhere; the live Ollama/OpenCode integration tests skip with an explicit
reason when the local software is absent - a skip is never counted as
evidence. Adapter HTTP behaviour is tested through `httpx.MockTransport` and
the OpenCode CLI is faked through an injected command runner, so the mocked
suites exercise the real adapter code paths without sockets or processes.

## Not yet verified (explicitly)

| Item | Why | What to do |
| --- | --- | --- |
| Real rollback against the live OpenCode installation | No failure occurred during the live apply; rollback ran only against simulated failures in tests | Exercise deliberately via the Phase 3 history/rollback commands on a scratch config directory |
| `VerificationDepth.END_TO_END` | Would mean generating a completion through the platform's model runtime; Phase 2 verifies configuration plus the platform's own model listing | Consider a bounded end-to-end check once the routing/API phases (9-11) exist |
| Named profiles, model-to-model switching, operation history, rollback CLI | Phase 3 | - |
| Other providers/platforms (OpenClaw, Cursor, hosted APIs) | Phases 6-8 | - |
| Secure credential storage (SecureCore) | Phase 8; profiles carry `credential_ref` only until then | - |

## Documented deviations from the proposed layout

- The 20-phase plan (adopted 2026-10-16) superseded the original 10-phase plan:
  `docs/ROADMAP.md` replaced `docs/PHASES.md` and this file replaced
  `docs/STATUS.md` (both renames tracked by git; history preserved).
- Project records now follow the required layout: `docs/ROADMAP.md`,
  `docs/PHASE_STATUS.md`, `docs/architecture/`, `docs/security/`,
  `docs/integrations/`, `docs/decisions/`, root `SECURITY.md`,
  `CHANGELOG.md`, `.env.example` (placeholders only).
- Contracts live at `src/modelbridge/contracts/` (ADR-0001).
- `core/planner.py`, `core/verification.py`, `core/rollback.py` and
  `core/diagnostics.py` were **not** created as separate modules: their logic
  lives in `core/transactions.py` (orchestration, snapshots, rollback
  bookkeeping) and in the platform adapters (per-platform validate/verify/
  restore). They can split out when they grow beyond one responsibility.
- `docs/TROUBLESHOOTING.md` remains deferred until the phases that produce
  its content (observability/persistence, Phases 13-14).
- `scripts/`, `examples/`, `.github/workflows/release.yml` deliberately absent
  until they have real purpose (release workflow: Phase 20).
- Two runtime dependencies were added for the Ollama -> OpenCode slice
  (httpx, json5); ADR-0003 records the justification, alternatives and
  fallback.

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
- Windows was the verification platform; POSIX-specific file-permission tests
  skip on Windows.
- Commits `0fb84f7` and `2f8ae6f` do not have a completed CI gitleaks scan
  (initial-push range artefact, see the evidence section); the local
  full-history pattern scan and review found no high-confidence secrets, and a
  full-history gitleaks run remains an option if wanted.

## Next steps

Phase 3 - connection profiles and switching (`ROADMAP.md`): named profiles;
switching between at least two local models with an active-profile display;
operation history; safe restoration; a `rollback` CLI command; repeat the live
verification for a second model.

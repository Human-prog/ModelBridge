# Project Status

Last updated: 2026-10-15 (Phase 0 completion report).
Sources of truth: this file, `git log`, and the commands reproduced below.
Anything not listed as verified here has not been tested.

## Current phase

**Phase 0 - Foundation and shared contracts: complete locally, awaiting
review and the first push to GitHub.**

Phase 1 (Ollama -> OpenCode) has **not** started. No model switching exists.

## What works (verified)

| Deliverable | State | Evidence |
| --- | --- | --- |
| Installable package (`pip install -e ".[dev]"`) | Works | Fresh `.venv` install; wheel builds as `modelbridge-0.1.0-py3-none-any.whl` |
| CLI entry points (`modelbridge`, `python -m modelbridge`) | Work | `modelbridge --version` -> `modelbridge 0.1.0`; integration test runs the module in a subprocess |
| `status` command | Works | Prints version, contract schema versions (all v1), resolved app paths, adapter counts |
| `providers list` / `platforms list` | Work, honestly empty | Report "No ... adapters are registered" (adapters arrive with their phases) |
| Versioned contracts (provider, platform, profile, operation, compatibility) | Defined, schema v1 | Pydantic v2, frozen, `extra="forbid"`, explicit `schema_version`; contract tests |
| Adapter protocols (provider, platform) | Defined | `runtime_checkable` Protocols; fake adapters in registry tests must satisfy them |
| Adapter registries + wiring seam | Work | Duplicate/unknown/misuse errors tested; factories return empty registries until Phase 1 |
| Compatibility engine | Implemented | 20 unit tests covering all six statuses and the documented precedence |
| Secret redaction utilities | Implemented | Security tests: bearer/`sk-`/GitHub/query/URL-userinfo patterns, benign-text preservation, redacted operation results |
| Profile secret rejection | Implemented | Profiles reject `credential_ref` values that look like raw secrets |
| CI workflows (lint, types, tests 3.11-3.13, coverage artifact, pip-audit, gitleaks) | Authored, pinned to SHAs | `.github/workflows/`; see "Not yet verified" |
| Threat model + configuration-change policy | Written | `docs/THREAT_MODEL.md`, `docs/CONFIGURATION_CHANGE_POLICY.md` |

## Verification evidence (run 2026-10-15, Windows 11, Python 3.12.10)

```text
python -m venv .venv && .venv\Scripts\python -m pip install -e ".[dev]"
  -> succeeded (quiet install)
python -m ruff check .
  -> All checks passed!
python -m ruff format --check .
  -> 52 files already formatted
python -m mypy
  -> Success: no issues found in 35 source files
python -m pytest --cov=modelbridge
  -> 133 passed in 2.96s; coverage 94% (term report)
python -m pip_audit
  -> No known vulnerabilities found (exit 0; local "modelbridge" package skipped: not on PyPI, expected)
python -m pip wheel --no-deps .
  -> modelbridge-0.1.0-py3-none-any.whl
.venv\Scripts\modelbridge.exe --version
  -> modelbridge 0.1.0
.venv\Scripts\modelbridge.exe providers list
  -> No provider adapters are registered in this build. ...
.venv\Scripts\modelbridge.exe status
  -> paths resolve to %LOCALAPPDATA%\modelbridge (no author nesting); 0 adapters
```

Integration tests run as part of the suite: `tests/integration/test_cli_entrypoint.py`
launches `python -m modelbridge` as a real subprocess (no mocks).

## Not yet verified (explicitly)

| Item | Why | What to do |
| --- | --- | --- |
| CI green on GitHub | Repository has no remote yet | Create the remote and push; then confirm all jobs (including gitleaks, which personal repos run without a license) |
| Any real provider/platform integration | Phase 1 work | Do not claim Ollama/OpenCode support until implemented and tested locally |
| Secure credential storage | Phase 5 | Until then, adapters must not persist secrets at all |
| Coverage upload (codecov-style) | Not configured | Coverage XML is uploaded as a CI artifact instead; revisit if a reporter is wanted |

## Documented deviations from the proposed layout

- Contracts live at `src/modelbridge/contracts/` instead of top-level
  `contracts/` (ADR-0001).
- Docs `PROVIDER_ADAPTERS.md`, `PLATFORM_ADAPTERS.md`, `COMPATIBILITY_MATRIX.md`,
  `TROUBLESHOOTING.md` are deferred to the phases that produce their content
  (1-4, 7); creating them now would document nothing.
- `profiles/` package, `core/planner.py`, `core/transactions.py`,
  `core/verification.py`, `core/rollback.py`, `core/diagnostics.py`,
  `security/audit.py` are deferred to Phase 1/2 - they have no honest content
  yet.
- `scripts/`, `examples/`, `.github/workflows/release.yml` deliberately absent
  until they have real purpose.

## Known limitations

- Compatibility "VERIFIED_COMPATIBLE" means: reachable provider + no declared
  mismatch or unknown at assessment time. It is not end-to-end proof; that
  requires `VerificationDepth.END_TO_END` recorded per operation (Phase 1+).
- Redaction is best-effort defence in depth, not the primary control; the
  primary controls are profile design (references only) and SecureCore (Phase 5).
- The CLI reports no adapters, by design, until Phase 1 registers them.

## Next milestone (Phase 1, needs review approval)

Ollama -> OpenCode vertical slice: discovery, model listing, compatibility
check, configuration preview with backup/apply/verify/rollback, all covered by
tests including simulated failure and concurrency paths, with at least one real
local run recorded in this file.

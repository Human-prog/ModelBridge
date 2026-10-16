# ModelBridge Phases

Phases are executed in order; each phase's acceptance criteria must be met and
reviewed before the next begins. Phase status lives in `docs/STATUS.md`; this
document defines the plan.

## Phase 0 - Foundation and shared contracts ✅ complete

Deliverables: installable package; working CLI `status`; versioned
provider/platform/profile/operation/compatibility contracts; typed adapter
protocols and minimal registries; threat model and configuration-change policy;
CI for lint/type/test; honest status.

Acceptance criteria:

- [x] Clean environment install succeeds (`pip install -e ".[dev]"` in a fresh venv).
- [x] CLI entry point works (`modelbridge --version`, `status`).
- [x] Contract tests pass.
- [x] Lint and type checks pass (ruff, mypy strict).
- [x] CI is green on GitHub (verified 2026-10-16 via the Actions API: the CI
      and Security workflows pass on the Phase 1 head; the initial push's
      gitleaks job hit a one-off range edge case, documented in STATUS.md).
- [x] No real credentials or unsupported integrations are present.

## Phase 1 - Ollama to OpenCode ✅ complete (gate closed 2026-10-16)

The first vertical slice: discover local Ollama models, inspect the OpenCode
configuration, build a preview, back up, apply, verify and roll back.

Acceptance criteria (verified - evidence in `docs/STATUS.md`):

- [x] A real local Ollama model is discoverable (`models list --provider ollama`
      returned 4 installed models; live test).
- [x] ModelBridge produces a correct preview (`switch --dry-run`: 2 planned
      changes, affected path, JSON-rewrite note; nothing written).
- [x] Existing unrelated OpenCode settings are preserved (the real file's
      `$schema` survived the apply; merge tests cover extra keys/providers).
- [x] An approved change can be applied and verified using supported
      configuration behaviour (real run: `SUCCESS`; `opencode models` lists
      `ollama/qwen2.5-coder:7b`; depth `live_connection`).
- [x] Simulated failures trigger the correct rollback path (apply, validation,
      verification, rollback and concurrency failures covered by unit tests).
- [x] No cloud key is required for the local workflow (loopback Ollama only).
- [x] Logs contain no secrets (write-time redaction tests; the live audit file
      contains no credential shapes).
- [x] Tests cover success and failure cases (328 passed, 2 skipped POSIX-only).

## Phase 2 - Connection profiles and switching (next)

Named profiles; compatibility validation; switching between at least two local
models; active profile display; operation history; safe restoration.

## Phase 3 - OpenClaw

Separate OpenClaw adapter reusing the same contracts and transaction engine;
real integration tested against an available installation; limitations
documented.

## Phase 4 - Cursor

Investigate currently documented Cursor capabilities; implement only documented
and tested workflows; publish the compatibility matrix; unsupported combinations
must fail safely and visibly.

## Phase 5 - SecureCore

OS-native credential storage with a storage abstraction; credential references
in profiles; strengthened redaction; documented key lifecycle and recovery
behaviour when the vault is unavailable.

## Phase 6 - GitHub account integration

Optional, narrowly scoped repository integration. Local provider discovery and
switching must work without GitHub. Minimum permissions, documented; tokens
never logged. GitHub Actions CI remains the development infrastructure
throughout.

## Phase 7 - Operational hardening

Error handling, concurrency protection, compatibility reporting, backups,
migrations, integration test depth, troubleshooting documentation.

## Phase 8 - CodeShield

Artifact integrity: checksums, release manifests, signing and verification with
keys stored outside the repository; reproducible builds where practical.
Obfuscation/selective compilation only if a concrete distribution requirement
exists; never described as encryption.

## Phase 9 - KernelGuard

Read-only system security posture diagnostics via supported OS interfaces
(Windows first). No custom kernel driver, no setting changes, no "malware-free"
claims.

## Phase 10 - Desktop UI and Workflow interoperability

Desktop UI on the tested core; stable published contracts for optional Workflow
project integration; authenticated and validated APIs if introduced; no
arbitrary remote command execution; CLI remains available.

## Working rules (all phases)

- One coherent vertical slice per change; small, reviewable diffs.
- Tests before claims: mocked tests and real integrations are reported
  separately; a written file is not proof a connection works.
- Every phase ends with: quality gates run, docs updated, STATUS.md honest,
  and a report of exactly what was tested.

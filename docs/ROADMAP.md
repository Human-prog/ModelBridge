# ModelBridge Roadmap

The complete 20-phase plan for ModelBridge. Phases are executed **in order**; a
phase is complete only when its intended behaviour exists, relevant tests pass,
documentation is updated and remaining limitations are recorded. Verified
status, evidence, blockers and next steps live in
[`PHASE_STATUS.md`](PHASE_STATUS.md).

> **Renumbering note (2026-10-16).** This plan superseded the original
> 10-phase plan (`docs/PHASES.md`, preserved in git history) and the earlier
> `MODELBRIDGE_MASTER_PROMPT.md`; both remain as historical records using their
> original numbers. Mapping: old Phase 0 (foundation) -> Phase 1; old Phase 1
> (Ollama -> OpenCode) -> Phase 2; old Phase 2 (profiles) -> Phase 3; old
> Phase 3 (OpenClaw) -> Phase 6; old Phase 4 (Cursor) -> Phase 7; old Phase 5
> (SecureCore) -> Phase 8; old Phase 6 (GitHub) -> Phase 19; old Phase 7
> (operational hardening) -> spread across Phases 11-14; old Phase 8 (release
> integrity / CodeShield) -> Phase 20; old Phase 9 (KernelGuard posture) ->
> Phase 15; old Phase 10 (desktop UI / Workflow interoperability) ->
> Phases 18-19.

## Mission

ModelBridge is an independent, security-focused, local-first model routing and
orchestration platform. It connects and coordinates AI models and APIs across
Ollama, OpenCode, Cursor, OpenClaw and compatible providers; selects suitable
models for tasks; switches between available models when permitted; recovers
safely from provider failures; and exposes consistent interfaces to connected
applications. Local inference works without paid API keys; remote inference is
explicitly configured and subject to privacy and spending policies. GitHub
integration is for source control, CI and optional developer automation - the
product runs without it, and integration with the separate `workflow`
repository is a future optional capability, not a dependency.

## Working rules (every phase)

1. One coherent vertical slice per change; keep diffs reviewable.
2. Tests before claims. Mocked tests are not integrations; a skip is never
   evidence; real-integration results are recorded separately.
3. Quality gates at every handoff: `ruff check`, `ruff format --check`, `mypy`
   (strict), `pytest`, `pip-audit` - plus the security suite where relevant.
4. Never commit credentials. Profiles reference credentials; values live only
   in OS-native storage (Phase 8).
5. Configuration changes are transactions
   (`docs/security/CONFIGURATION_CHANGE_POLICY.md`).
6. Only documented, verified integration interfaces; unverifiable combinations
   report `unknown`/`manual` instead of guessing.
7. Every new dependency is justified (see `SECURITY.md`); substantial ones get
   an ADR in `docs/decisions/`.
8. Documentation reports verified behaviour only; every phase ends with a gate
   report (changed files, exact commands and outcomes, mocked vs real,
   limitations, Git state, next action) and a stop for review.

---

## Phase 1 - Foundation and shared contracts ✅ complete (2026-10-15)

Deliverables: installable package; CLI entry point (`modelbridge status`);
versioned provider/platform/profile/operation/compatibility contracts; typed
adapter protocols and minimal registries; threat model and configuration
change policy; CI (lint, strict typing, tests on Python 3.11-3.13, dependency
audit, secret scan); honest status records.

Acceptance criteria (met; evidence in `PHASE_STATUS.md`):

- [x] Fresh-environment install and CLI entry point work.
- [x] Contract tests pass (validation, serialisation round-trips, secret
      rejection, version enforcement).
- [x] Lint, strict typing and the test suite pass.
- [x] CI and Security workflows are green on GitHub.
- [x] No credentials or unverified integrations are present.

## Phase 2 - Ollama -> OpenCode vertical slice ✅ complete (2026-10-16)

Deliverables: Ollama provider adapter (health, listing, per-model detail);
OpenCode platform adapter (detect/inspect/plan/validate/apply/verify/restore);
transaction engine (dry-run, approval, backup, minimal apply, validation,
verification, rollback, redacted audit); `switch` CLI; live verification and a
live integration test suite on the development machine.

Acceptance criteria (met; evidence in `PHASE_STATUS.md`):

- [x] Real local Ollama models are discovered and capability-mapped.
- [x] Previews are accurate; unrelated OpenCode settings are preserved; the
      strict-JSON rewrite limitation is disclosed in every preview.
- [x] An approved change applies, verifies live through `opencode models`
      (`VerificationDepth.LIVE_CONNECTION`) and is idempotent on re-run.
- [x] Simulated failure paths roll back; the audit log is redacted.

## Phase 3 - Connection profiles and switching ✅ complete (2026-10-16)

Goal: first-class, named connection profiles and safe switching between local
models, with history and rollback exposed to the user.

Deliverables: profile store (`profile create/list/show/remove`) bound to the
existing profile contract; `switch --profile <name>`; active-profile display
(including detection of stale/hand-edited platform configuration); operation
history sourced from the audit log; `rollback` CLI command that restores a
chosen recorded backup through the transaction engine; seeded profiles for
installed Ollama models; live re-verification for a second model.

Acceptance criteria:

- [x] Named profiles persist locally and survive process restarts; they carry
      `credential_ref` placeholders only (no secret values anywhere).
- [x] Switching between at least two real local models works end to end
      (dry-run, approval, apply, live verification) with evidence recorded.
- [x] The active profile is displayed accurately; a configuration changed
      outside ModelBridge is detected rather than reported as active.
- [x] `rollback` restores a selected backup after validation; a corrupted or
      missing backup fails safely with no writes.
- [x] Missing profile / unavailable model / ambiguous target fail with
      actionable messages and no partial writes.
- [x] Tests cover success and failure paths; documentation updated.

Status: ✅ complete (2026-10-16). Evidence:
[`PHASE_STATUS.md`](PHASE_STATUS.md); version 0.3.0.

## Phase 4 - Model discovery and capability registry ✅ complete (2026-10-16)

Goal: a persistent, provider-agnostic registry of discovered models and their
capabilities (the platform's model discovery and capability tracking).

Deliverables: discovery orchestration across registered providers; durable
registry (verbatim model identifiers, provider id, capabilities, first/last
seen, source, fingerprint); refresh command; per-model inspection command;
staleness handling.

Acceptance criteria:

- [x] The registry persists and reloads; refresh is idempotent and
      incremental.
- [x] Absence of capability data remains `UNKNOWN` - never inferred either
      way.
- [x] A provider outage marks entries stale without deleting them.
- [x] A corrupted registry is detected and rebuildable (documented path);
      tests cover detection.
- [x] Live refresh against real Ollama recorded in `PHASE_STATUS.md`.

Status: ✅ complete (2026-10-16). Evidence:
[`PHASE_STATUS.md`](PHASE_STATUS.md); version 0.4.0.

## Phase 5 - OpenAI-compatible provider adapter ✅ complete (2026-10-16)

Goal: connect any OpenAI-compatible local server (LM Studio, llama.cpp, vLLM,
...) through its documented endpoints only.

Deliverables: generic adapter with configurable base URL; `GET /v1/models`
discovery; health probe; conservative capability mapping; loopback-first
policy (non-loopback endpoints require explicit configuration and a
`credential_ref`); error taxonomy aligned with the existing adapter contract.

Acceptance criteria:

- [x] A local OpenAI-compatible fixture server passes the adapter integration
      suite; at least one real local server is verified if one is available on
      the machine (otherwise the limitation is recorded as such).
      (Real-socket fixture servers in
      `tests/integration/test_openai_compatible_live.py`; verified live against
      Ollama's documented `/v1` OpenAI compatibility layer at
      `http://127.0.0.1:11434/v1` - 4 models listed, registered, inspected.)
- [x] URLs containing userinfo are rejected; loopback endpoints work without
      credentials. (`EndpointConfig` validation; loopback sends no
      `Authorization` header. Non-loopback endpoints are refused without an
      in-memory credential and the descriptor sets `credential_required` -
      decision 0006.)
- [x] Health states and error taxonomy match the Ollama adapter's behaviour.
      (`reachable` / `timeout` / `unreachable` / `misconfigured` plus
      `auth_failed` for HTTP 401/403; typed errors for listing and detail.)
- [x] A switch through OpenCode using such an endpoint is validated (config
      apply + live verify) or the limitation is documented.
      (Automated live suite: full transaction through the real OpenCode
      binary against an isolated config dir, `live_connection` verification;
      the switch uncovered and fixed a verification gap - live checks now run
      `opencode models --standalone`, so the private server reads exactly the
      configuration under test.)

Status: ✅ complete (2026-10-16). Evidence:
[`PHASE_STATUS.md`](PHASE_STATUS.md); version 0.5.0.

## Phase 6 - OpenClaw platform adapter ✅ complete (2026-10-16)

Goal: extend safe switching to OpenClaw through its documented interfaces only.

Deliverables: adapter (detect/inspect/plan/validate/apply/verify/restore)
implemented against OpenClaw's current documented configuration surface;
integration status recorded in `docs/integrations/`.

Acceptance criteria:

- [x] Every field, path and command used is verified against current
      documentation and a real installation; nothing is guessed.
      (OpenClaw 2026.10.4 (383c124) on Windows: config resolution through
      `OPENCLAW_CONFIG_PATH`/`OPENCLAW_STATE_DIR` verified with `openclaw
      config file`; `config validate`, `config patch --stdin` (with
      `--dry-run --json`), `models list --plain` and the `config schema` api
      enum all exercised against the real CLI; decision 0007 records the
      surface and the apply mechanism.)
- [x] If no safe automation surface exists, the phase reports exactly that in
      `docs/integrations/COMPATIBILITY_MATRIX.md` and implements no
      speculative code - that outcome is a valid completion.
      (A safe surface exists and was used; the matrix records every
      evaluated combination, including the OpenClaw-specific refusals.)
- [x] The transaction engine is reused unchanged (no forked safety logic).
      (`core/transactions.py` untouched in this phase; the adapter plugs into
      the existing detect -> plan -> validate -> approve -> backup -> apply ->
      validate -> verify -> rollback -> audit sequence.)
- [x] Limitations are documented in `docs/integrations/` (comment stripping
      on write, credentials never written, platform-rejected configurations
      reported instead of overwritten, created-file restore semantics).

Status: ✅ complete (2026-10-16). Evidence:
[`PHASE_STATUS.md`](PHASE_STATUS.md); version 0.6.0.

## Phase 7 - Cursor platform adapter

Goal: evaluate and, where safely possible, automate Cursor model configuration.

Deliverables: investigation notes (what Cursor documents, what is
automatable, what is not - with sources); adapter only for verified
mechanisms; explicit failure for unsupported combinations.

Acceptance criteria:

- [ ] Findings recorded with sources; nothing inferred from screenshots or
      community posts.
- [ ] Only verified mechanisms are implemented; unverifiable cases return
      `unknown`/`manual` and never write files.
- [ ] Compatibility matrix updated; "no safe automation exists" is an
      acceptable completion outcome.

## Phase 8 - SecureCore: credential storage

Goal: OS-native credential storage; remote providers become configurable
without secrets in files.

Deliverables: storage abstraction over OS vaults (Windows DPAPI first, then
Keychain/libsecret); `credential_ref` lifecycle (create/use/rotate/delete);
guarantees that values are never logged or serialized; vault-unavailable
failure path with remediation.

Acceptance criteria:

- [ ] A credential can be stored, referenced, used, rotated and deleted; the
      value never appears in files, previews, backups, audit records, logs or
      exceptions (security tests prove it at every boundary).
- [ ] Vault unavailable = explicit failure with remediation; no plaintext
      fallback exists.
- [ ] Rotation and deletion are audited (without values).
- [ ] Lifecycle and recovery documented in `SECURITY.md`.

## Phase 9 - Unified local API (v1)

Goal: a versioned HTTP API exposing ModelBridge's capabilities to connected
applications, loopback by default.

Deliverables: local server (loopback-only by default); versioned endpoints
(status, providers, models, profiles, switch, operations/history); structured
errors; OpenAPI document generated and validated against the implementation;
authentication model (no auth needed on loopback; a token is required before
any non-loopback binding, which is explicit opt-in); content-free request
audit.

Acceptance criteria:

- [ ] The server binds `127.0.0.1` by default; non-loopback binding requires
      explicit opt-in configuration plus authentication.
- [ ] Endpoints serve versioned payloads; invalid input yields structured
      errors, never stack traces.
- [ ] API-initiated switches honour the full transaction (dry-run, approval
      semantics, backup, verification, rollback, audit) identically to the
      CLI.
- [ ] The OpenAPI document is generated from the implementation and validated.
- [ ] No request path can execute shell commands or write arbitrary files
      (negative tests).

## Phase 10 - Task classification and routing engine

Goal: explainable, local selection of a suitable model for a task.

Deliverables: deterministic local classifier (rules/weights over task text
and metadata; no network calls, no model downloads); routing policies
(required capabilities, local-only constraints, size/cost preferences);
ranking with human-readable explanations; `route explain` CLI.

Acceptance criteria:

- [ ] Classification is deterministic and unit-tested; zero network calls.
- [ ] Ranking respects capability requirements, availability and policy; ties
      break deterministically.
- [ ] Every routing decision includes an explanation naming the decisive
      factors.
- [ ] Local-only constraints can never select a remote model (tests).

## Phase 11 - Policy-controlled fallback and recovery

Goal: bounded, policy-governed failover - recovering safely from provider
failures.

Deliverables: health tracking; failover chains with bounded retries and
deadlines; circuit breaking; privacy and spending policies; decision audit
records.

Acceptance criteria:

- [ ] Fallback targets are policy-allowed; remote targets require explicit
      policy enablement and never receive private local-only requests.
- [ ] Retries are bounded with deadlines and cancellation; no unbounded loops
      or silent substitution.
- [ ] Every routing/fallback decision is explained and audited.
- [ ] Tests: provider outage mid-flight, policy denial, deadline expiry,
      recovery after outage.

## Phase 12 - Resource monitoring and bounded workloads

Goal: resource-aware behaviour with honest visibility limits.

Deliverables: CPU/RAM/GPU metrics via supported OS interfaces (read-only; no
kernel driver); load reporting via `status` and the API; concurrency and
queue bounds; backpressure and degradation rules for routing.

Acceptance criteria:

- [ ] Metrics are read-only; documentation states exactly what is and is not
      visible on each OS.
- [ ] Concurrency/queue bounds are enforced and tested (including saturation).
- [ ] Resource pressure affects routing only through explicit policy.
- [ ] No kernel driver or privileged helper is used; limitations recorded.

## Phase 13 - Observability and audit hardening

Goal: operational visibility without content leakage.

Deliverables: structured logs with levels; operational metrics; audit
extensions for routing/monitoring events; rotation and retention policy
(documented, tested); bounded, content-free diagnostics export.

Acceptance criteria:

- [ ] Logs and metrics never contain prompts, completions or secrets
      (security tests).
- [ ] Rotation/retention run and are tested; the audit log remains
      append-only by construction.
- [ ] A diagnostics export exists, is bounded, and is content-free.
- [ ] Any log/metrics endpoint is loopback-only.

## Phase 14 - Persistence and state recovery

Goal: durable state and crash recovery.

Deliverables: storage format decision (ADR; current: JSON files) and state
layout; crash-safe writes (atomic replace + fsync); corruption detection;
versioned migrations; a `doctor` verification command.

Acceptance criteria:

- [ ] Kill-during-write tests leave state readable (no partial files).
- [ ] Corruption is detected and reported with a rebuild/recovery path;
      silent resets never happen.
- [ ] Migrations are versioned, tested and documented.
- [ ] State directories (config/data/cache) are documented in
      `docs/architecture/DATA_FLOW.md`.

## Phase 15 - Permissions and authorization enforcement

Goal: backend-enforced authorization and honest security posture checks.

Deliverables: permission model for CLI/API/dashboard actions (`allow` / `ask`
/ `deny` extended with scopes); approval records; sensitive operations require
authorization independent of the caller; read-only system posture diagnostics
(the original KernelGuard scope) via supported OS interfaces; security test
suite; updated threat model.

Acceptance criteria:

- [ ] Authorization is enforced in the backend; bypass attempts through the
      API or dashboard fail (tests).
- [ ] Sensitive actions are audited together with their approvals.
- [ ] Posture checks are read-only, state exactly what they cannot see, and
      claim no malware guarantees; no kernel driver.
- [ ] `docs/security/` trust boundaries are updated to match the
      implementation.

## Phase 16 - Application integration: OpenCode as a gateway client

Goal: connected tools consume ModelBridge's API through a supported path.

Deliverables: OpenAI-compatible facade (models + chat completions routed via
the routing engine) served by the local API; documented, verified
configuration for OpenCode to use it; content-free request audit; failure
documentation.

Acceptance criteria:

- [ ] Verified against the real OpenCode installation; the exact steps are
      recorded in `docs/integrations/`.
- [ ] Only the versioned, tested API surface is used - no private hooks or
      undocumented files.
- [ ] Routed requests are audited (metadata only) and obey routing policy.
- [ ] Failure modes (OpenCode offline, provider down, no policy-allowed
      model) are documented and tested.

## Phase 17 - Application integration: Cursor and generic clients

Goal: widen supported client integration without guessing.

Deliverables: Cursor guidance strictly from its documented configuration
surface, with verification status; generic OpenAI-compatible client path
(base URL, loopback, key-less); compatibility matrix updates.

Acceptance criteria:

- [ ] Cursor integration is either verified end to end or explicitly marked
      unsupported (no speculative settings).
- [ ] A generic client (fixture) completes a routed request end to end.
- [ ] The compatibility matrix reflects verified/unverified states
      truthfully.

## Phase 18 - Local dashboard

Goal: a local UI over the same tested core.

Deliverables: loopback-only web dashboard (status, providers/models,
profiles, switch preview/approve, operation history, audit view, resource
view); served by the local API process; no dashboard-level authentication, so
non-loopback binds are rejected; an in-memory bearer token may authenticate
API requests but does not enable remote dashboard access; no privileged
action originates from UI input alone; local assets only.

Acceptance criteria:

- [ ] Dashboard listener binds only to loopback; non-loopback binds are
      rejected because dashboard-level authentication is not implemented.
- [ ] Every action maps to the same backend authorization and transaction
      paths as CLI/API (no UI-only shortcuts).
- [ ] The UI can preview and approve but never performs file/system
      operations outside the transaction engine.
- [ ] Unavailable or stale state is displayed honestly; no placeholder data.
- [ ] The dashboard works with no internet connection.

## Phase 19 - Optional GitHub and Workflow automation

Goal: optional developer automation that is off by default.

Deliverables: GitHub integration (repository/CI visibility helpers) gated
behind explicit configuration and SecureCore credentials; minimal documented
scopes; the separate `workflow` repository interop remains a future hook, not
a dependency.

Acceptance criteria:

- [ ] Disabled by default; enabling requires explicit configuration and a
      stored credential; all use is audited.
- [ ] Scopes are minimal and documented; tokens are never logged or
      serialized.
- [ ] The entire local workflow (discover/switch/route) works with this phase
      disabled (tests).
- [ ] No run-time hard dependency on GitHub or Workflow.

## Phase 20 - Hardening, reproducibility, and release

Goal: prove the whole product reproducibly, from a clean machine to a
release.

Deliverables: full end-to-end acceptance script (fresh venv -> install ->
status -> discover -> route -> switch -> verify -> rollback -> audit review)
run and recorded; reproducible build/test/release procedures; versioned
packaging; release integrity per the original CodeShield scope
(checksums, manifests, Ed25519 signatures where keys exist outside the
repository); dependency manifest/SBOM generation; final security review;
documentation completeness pass.

Acceptance criteria:

- [ ] Fresh-environment install and the full acceptance script pass; exact
      commands and outputs recorded.
- [ ] Release artifacts carry checksums (and signatures when keys exist); no
      private key material is in the repository.
- [ ] `pip-audit` and secret scanning are green on the release commit.
- [ ] Every "verified" claim in the documentation has a recorded procedure;
      every limitation has an entry in `PHASE_STATUS.md`.
- [ ] A release checklist exists and a dry-run release completes it.

---

## Every phase gate

Each phase ends with: quality gates run, tests added for new behaviour
(including failure paths), documentation updated, `PHASE_STATUS.md` kept
honest, and a gate report to the project owner - then **stop for review**
before starting the next phase. If a phase is too large for one implementation
pass, split it into numbered substeps without changing the overall phase
order.

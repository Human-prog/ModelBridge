# ModelBridge Threat Model

Scope: the ModelBridge CLI, its configuration transactions, credential
handling, and the provider/platform adapters. The dashboard (Phase 18),
GitHub account integration (Phase 19) and KernelGuard posture checks
(Phase 15) add surfaces that will be threat-modelled in their phases.

## Assets

| Asset | Why it matters |
| --- | --- |
| Provider credentials (API keys, tokens) | Direct financial and access damage if leaked |
| Platform configuration files (OpenCode, OpenClaw, Cursor) | User productivity; corruption blocks their development environment |
| ModelBridge backups and audit log | Recovery capability; may reveal usage patterns if unredacted |
| User trust in the tool | One destructive action destroys adoption |

## Adversaries and failure sources

- **Accidental disclosure** (most likely): secrets pasted into profiles,
  printed in logs, included in error messages, embedded in URLs, committed to
  the repository.
- **Malicious or compromised provider endpoint**: hostile HTTP responses
  crafted to crash parsers, inject terminal escape sequences, or coerce
  ModelBridge into unsafe actions.
- **Malicious configuration content**: a platform config file (which may be
  edited by other tools or pulled from a repository) containing paths or values
  that trick ModelBridge into reading/writing outside intended locations.
- **Concurrent modification**: another tool or an editor changing a config file
  between preview and apply, causing loss of user changes.
- **Partial failure**: crash or power loss mid-write corrupting configuration;
  failed rollback leaving the platform unusable.
- **Supply chain**: dependencies, CI actions or release artifacts being
  tampered with.

ModelBridge assumes the local user account is trusted. It does not attempt to
defend against a compromised operating system or hostile local administrators.

## Threats and mitigations

### T1 - Credential leakage via profiles, logs, audit, or errors

- Profiles store `credential_ref` only; a validator rejects values matching
  known secret shapes (contracts/profile_v1.py).
- `security/redaction.py` provides `redact_text`, `redact_url`,
  `redact_exception`; security tests assert serialized results contain no
  credential patterns.
- Health messages, diagnostics, preview lines and audit records are redacted at
  the boundary where they are produced.
- Phase 8 moves credential storage to OS-native vaults behind an abstraction;
  until then, adapters must not persist secrets at all.

### T2 - Credentials embedded in endpoint URLs

- `EndpointConfig` rejects URLs with userinfo (`user:pass@host`).
- `redact_url` strips userinfo and masks sensitive query values
  (`api_key`, `token`, ...) if they ever appear in diagnostic output.

### T3 - Secrets committed to the repository

- `.gitignore` excludes `.env` and common local configuration.
- CI runs secret scanning (gitleaks) on pushes and pull requests.
- `.env.example` documents environment overrides and explicitly forbids
  placing credentials in them.

### T4 - Destructive or partial configuration changes

- All changes follow the configuration transaction policy
  (`docs/security/CONFIGURATION_CHANGE_POLICY.md`): dry-run preview, explicit approval,
  backup with SHA-256 fingerprint, minimal edit, atomic replacement, post-write
  validation, live verification where supported, rollback on failure.
- Plans declare `affected_paths`; nothing outside that set may be touched.
- Backups are never deleted silently.
- Restoring a recorded backup verifies the backup's SHA-256 before any write
  (a corrupted or missing backup aborts with `user_action_required=true`); the
  state being replaced is snapshotted first. Audit records without integrity
  metadata (pre-Phase-3) are reported as not restorable rather than guessed.

### T5 - Concurrent modification clobbering user changes

- The transaction records the config file hash at preview time and re-checks it
  immediately before applying; a mismatch aborts without writing (Phase 2
  implements the check; the contract reserves the field).

### T6 - Unsafe file paths from configuration or provider data

- Paths derived from configuration or model output are resolved and required to
  stay within expected directories before any read/write (Phase 2+).
- Unsafe-path rejection tests are required in `tests/security/` as each
  filesystem-touching component lands.

### T7 - Hostile provider responses

- HTTP responses are parsed as strict, bounded data (Pydantic models with
  `extra="forbid"`), never executed, `eval`'d, or interpreted as shell input.
- Model identifiers are treated as opaque strings: never used to build file
  paths or commands.
- Terminal output of provider-controlled strings is sanitized by Rich; raw
  escape sequences are not written via `print` (T20 lint rule enforces no bare
  `print` in `src/`).
- Timeouts are mandatory on every provider request; there is no unbounded wait.

### T8 - Arbitrary command execution

- ModelBridge never executes shell commands derived from model output or
  configuration content. Platform adapters may invoke platform binaries only
  with fixed, documented arguments (for example `--version` probes) and never
  with interpolated untrusted values. Where a platform command consumes a
  payload (OpenClaw's `config patch --stdin`), the payload travels as data on
  standard input - model identifiers and endpoints are never interpreted by a
  shell, and the platform's own validated write path is preferred when it is
  available (decision 0007). `--allow-exec`-style flags are never passed.

### T9 - Privilege abuse

- No operation requires elevated privileges. If an adapter cannot work within
  user permissions, it reports `user_action_required` and the exact manual
  steps instead of attempting workarounds.
- KernelGuard (Phase 15) is read-only and never changes firmware,
  driver-signing or OS security settings.

### T10 - Supply chain compromise

- CI actions are pinned to immutable commit SHAs (see ADR-0002).
- Dependencies are audited in CI with pip-audit; new dependencies require
  justification (capability, why stdlib is insufficient, security and
  maintenance implications, how they are tested).
- Phase 20 adds release artifact checksums, manifests and signature
  verification; signing keys live outside the repository.

### T11 - False confidence (a change "succeeds" but the platform cannot use the model)

- `VerificationDepth` distinguishes static validation from live connection
  checks; static success is never reported as proof of a working connection.
- Compatibility statuses distinguish unknown/untested from unsupported and
  verified; the CLI reports the difference.
- The definition of done requires stating exactly what was tested.

### T12 - Prompt injection through repository or configuration content

- Files from repositories (configs, issues, PR text, README content) are
  untrusted data. They are parsed as data and may inform *findings*, never
  instructions. ModelBridge agents do not execute commands found in content.

### T13 - Unintended outbound traffic to remote model endpoints

- The OpenAI-compatible adapter follows a loopback-first policy (decision
  0006): loopback endpoints work without credentials; a non-loopback endpoint
  is refused before any request is sent unless a key is supplied in memory,
  and the descriptor sets `credential_required` so the compatibility engine
  blocks profiles without a `credential_ref`.
- Keys are transient in-memory values used only to build request headers;
  they are never stored, serialized or logged.
- Unparseable endpoint hosts fail closed (treated as remote).

## Explicit non-goals

- Defending against a compromised local OS, malicious administrator, or
  physical access.
- Malware detection; KernelGuard reports posture, it does not certify a system
  as clean.
- Network exposure: the CLI opens no listening sockets; the unified API
  (Phase 9) requires authentication, validation and explicit opt-in.

## Review triggers

Re-review this threat model when: a new adapter touches the filesystem, a new
credential type is introduced, a network listener is added, GitHub integration
lands, or release signing is introduced.

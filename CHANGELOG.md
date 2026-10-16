# Changelog

All notable changes to ModelBridge are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions track
`pyproject.toml`. No tagged releases exist yet.

## [Unreleased]

## [0.4.0] - 2026-10-16

### Added

- Durable model discovery registry (`core/models.py`, contract
  `contracts/model_v1.py`, stored at `<config_dir>/models.json`,
  decision 0005): provider-agnostic records with verbatim model ids,
  discovered facts, provenance (`source`), a fact fingerprint, first/last-seen
  timestamps and staleness (reason included). Refresh is incremental and
  idempotent; provider outages and vanished models mark entries stale without
  deleting them; capability knowledge stays tri-state with `UNKNOWN`
  preserved; a corrupted registry is detected with the documented rebuild path
  (move the file away, refresh again).
- CLI: `models refresh` (all registered providers or a selection; per-provider
  counts; nonzero exit when every provider fails), `models stored`, and
  `models show <model-id> --provider <id>` with full provenance, tri-state
  capabilities and the staleness reason.
- `AppPaths.models_path`, `ModelRegistryError`; contract, unit, CLI and live
  Ollama integration tests for the registry.

### Changed

- `status` reports the model contract schema and the Phase 4 capability.
- No new runtime dependencies in Phase 4.

## [0.3.0] - 2026-10-16

### Added

- Saved connection profiles: `modelbridge profile create / list / show /
  remove`, `profile seed --provider <id>` (one profile per installed model)
  and `profile active` (reports which saved profile matches the current
  platform configuration, or that none does). The store is a single versioned
  JSON document (`<config_dir>/profiles.json`, decision 0004); profiles carry
  `credential_ref` placeholders only.
- `modelbridge switch --profile <name>`: switching addressed by saved profile
  (provider/model arguments optional, conflicting combinations rejected).
- `modelbridge history`: operation history read from the redacted audit log,
  with profile names resolved from the store and explicit "(not saved)" labels
  for ad-hoc records.
- `modelbridge rollback --list` and `modelbridge rollback --backup <id>`:
  restores a recorded backup through the transaction engine after verifying
  both the backup's and the current file's SHA-256, takes a safety backup of
  the replaced state, re-validates the result and records the operation.
- `AuditEvent.backup_sha256` / `backup_size_bytes` so recorded backups can be
  integrity-verified before a restore; pre-Phase-3 records without this
  metadata are reported as not restorable instead of being guessed.
- `ConfigurationSummary.active_model_ref`: inspection now reports the model
  the platform configuration currently selects (OpenCode reads `model`).
- `ProfileStoreDocument` contract (`contracts/profile_v1.py`) with duplicate
  name rejection; `ProfileStore` (`core/profiles.py`) with corruption and
  duplicate handling.
- `ConfigurationTransactionEngine.restore()`: the rollback counterpart of
  `switch()`, with `RestorePreview`, approval callback and the same
  validate/verify/rollback-on-failure guarantees.
- Decision record `docs/decisions/0004-connection-profile-storage.md`.

### Changed

- Adopted the 20-phase roadmap (`docs/ROADMAP.md`) and migrated project records
  to the required layout: `docs/PHASE_STATUS.md` replaces `docs/STATUS.md`;
  architecture, security and integration documents moved to
  `docs/architecture/`, `docs/security/` and `docs/integrations/`; root
  `SECURITY.md` and this changelog were added; `AGENTS.md`, `README.md` and
  cross-references were updated. No functional changes.
- `rollback --list` prints one block per backup so full paths stay copyable.
- No new runtime dependencies in Phase 3.

## [0.2.0] - 2026-10-16

### Added

- Ollama provider adapter: health check, model listing, per-model detail and
  conservative capability mapping (`providers/ollama/`).
- OpenCode platform adapter: detect / inspect / plan / validate / apply /
  verify / restore, including `opencode.jsonc` resolution rules verified
  against OpenCode 1.18.33 (`platforms/opencode/`).
- Transaction engine: dry-run preview, explicit approval, SHA-256 backups,
  atomic minimal apply, post-write validation, live verification, rollback
  bookkeeping and a redacted JSONL audit log (`core/transactions.py`).
- `switch` CLI command with `--dry-run`, approval and verification-depth
  reporting.
- Live integration tests for Ollama and OpenCode (opt-in, skip cleanly).
- ADR-0003: runtime dependencies `httpx` and `json5` justified.

### Security

- Single redaction implementation (`security/redaction.py`) with write-time
  audit redaction and boundary redaction, covered by security tests.

## [0.1.0] - 2026-10-15

### Added

- Installable package and CLI entry point (`modelbridge`, `status`).
- Versioned contracts (provider, platform, profile, operation, compatibility)
  with strict validation and explicit `schema_version`.
- Typed adapter protocols and registries; rule-based compatibility engine.
- Threat model, configuration change policy and security policy.
- CI: lint, strict typing, tests on Python 3.11-3.13, dependency audit
  (`pip-audit`) and secret scanning (gitleaks); actions pinned to immutable
  SHAs (ADR-0002); `src/` layout (ADR-0001).

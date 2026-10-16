# Changelog

All notable changes to ModelBridge are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions track
`pyproject.toml`. No tagged releases exist yet.

## [Unreleased]

### Changed

- Adopted the 20-phase roadmap (`docs/ROADMAP.md`) and migrated project records
  to the required layout: `docs/PHASE_STATUS.md` replaces `docs/STATUS.md`;
  architecture, security and integration documents moved to
  `docs/architecture/`, `docs/security/` and `docs/integrations/`; root
  `SECURITY.md` and this changelog were added; `AGENTS.md`, `README.md` and
  cross-references were updated. No functional changes.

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

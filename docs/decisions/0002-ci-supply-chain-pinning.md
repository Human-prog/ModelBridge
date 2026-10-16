# ADR-0002: CI action pinning and security tooling

- Status: accepted (2026-10-15)
- Context: Phase 0

## Context

The project needs CI from the beginning: lint, type checks, tests, dependency
auditing and secret scanning. Supply-chain best practice is to pin GitHub
Actions to immutable commit SHAs so a retagged or compromised action version
cannot change build behaviour silently.

## Decision

1. All `uses:` references in workflows are pinned to full commit SHAs with the
   human-readable version in a trailing comment:
   - `actions/checkout` v7.0.1
   - `actions/setup-python` v7.0.0
   - `actions/upload-artifact` v7.0.2 (test workflow coverage artifact)
   - `gitleaks/gitleaks-action` v3.0.0
2. Workflows request read-only permissions by default
   (`permissions: contents: read`); no workflow currently needs more. The
   gitleaks action needs `pull-requests: read` for PR annotations, scoped to
   that job only.
3. Dependency auditing uses `pip-audit` (installed as a dev dependency) instead
   of an extra action: fewer moving parts in the supply chain.
4. Secret scanning uses the gitleaks action. If the repository ever moves
   under an GitHub organization, the action requires a `GITLEAKS_LICENSE`
   secret; for personal repositories it runs without one.
5. Release workflows are kept separate from CI and are introduced in Phase 8
   with signing and verification.

## Consequences

- Renovate/Dependabot-style updates will produce SHA bumps; they should be
  reviewed like code.
- The pinned SHAs must be re-verified when actions are updated; the trailing
  comment says which release the SHA targets.
- No tokens, signing keys or private material exist in the repository at any
  point.

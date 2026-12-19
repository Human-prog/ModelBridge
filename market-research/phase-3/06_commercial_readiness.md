# 06 — Commercial Product Boundaries

ModelBridge v1.0.0 Pre-Launch Readiness Audit
Role: SaaS product strategist
Status: verified findings unless marked assumption

## Summary

ModelBridge is fundamentally a free, local-first tool. All current capabilities are implementable without payment infrastructure. A Stripe-backed marketplace plugin exists (plugins/marketplace/) with checkout + webhook, gated behind the optional `marketplace` extra (stripe, fastapi, uvicorn, pyjwt). No payment terms, pricing page, or paid-feature gating is implemented or documented. WTP (willingness to pay) is an assumption, not a fact — zero explicit WTP statements in evidence.

## Free edition (all implemented, no payment required)

- Local model switching (Ollama, OpenAI-compatible)
- Platform adapters (OpenCode, OpenClaw, Apple)
- Named profiles, active-profile detection, history, rollback
- Credential vault (EncryptedCredentialStore, references only)
- Encrypted profile storage (EncryptedProfileStore, MBENC1:)
- Cross-platform profile sync (ProfileSync, last-write-wins)
- Transactional switch (dry-run, approval, backup, verify, rollback, redacted audit)
- Dashboard + local API (8765/8766, loopback-only)
- No cloud account or API key required

## Implemented but not monetized

- EncryptedCredentialStore, EncryptedProfileStore, ProfileSync — all built and tested, no paid gate
- Apple platform adapter
- Workflow automation (unit-tested)

## Proposed paid tiers (Phase 2 assumptions, not implemented)

- $10 / $20 / $30 Pro experiments
- $149/mo Team hypothesis
- Feature sets per plan defined in pricing_experiments.md (draft, not approved)
- Conversion measurement without payment infrastructure (pre-registered)

## Roadmap items (not implemented)

- Phase 7: Cursor adapter (directory exists, live status unknown)
- Phase 8: Hosted APIs, credential handling for remote endpoints
- Phase 15: Posture checks
- 20-phase roadmap (ROADMAP.md) — acceptance criteria not all met per PHASE_STATUS.md

## Features requiring additional infrastructure

- Marketplace plugin: Stripe account, webhook endpoint, fastapi/uvicorn serving
- Remote/non-loopback endpoints: SecureCore credential references (Phase 8)
- Dashboard remote access: --allow-remote opt-in, bearer auth

## Features that should not be advertised yet

- Any paid tier or pricing ($10/$20/$30 Pro, $149/mo Team — unvalidated hypotheses)
- Marketplace/Stripe purchase flow (exists in code but not gated/documented as a product)
- Hosted API support
- Docker/Ubuntu/Windows installer (don't exist — see 01_repository_audit)

## WTP status: assumption, not fact

Zero explicit willingness-to-pay statements in evidence. Phase 2 was designed to test WTP before build-out. Do not present pricing as validated.

## Severity summary

| Severity | Count | Items |
|----------|-------|-------|
| Medium | 1 | Marketplace plugin code exists but no payment terms/pricing/paid-feature gating — commercial boundary unclear |
| Low | 1 | Paid tier proposals are unvalidated assumptions (WTP) |
| Informational | 1 | All current capabilities are free/local-first; no payment infrastructure implemented |

## Verified vs assumption

Verified: free edition capability list from source; marketplace plugin files exist (api.py, cli.py with stripe/fastapi imports).
Assumption: pricing tiers ($10/$20/$30/$149) and WTP — unvalidated hypotheses from Phase 2.

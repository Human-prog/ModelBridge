# 05 — Product Demo Validation

ModelBridge v1.0.0 Pre-Launch Readiness Audit
Role: developer experience specialist / product strategist
Status: verified findings unless marked assumption

## Summary

A reproducible 6-step demo can be built entirely from implemented capabilities, verified live against real Ollama and OpenCode installations. All demo steps use real sockets (not stubs). Integrations tested live: Ollama×OpenCode and OpenAI-compatible×OpenCode; Ollama×OpenClaw (live via real CLI). Cursor adapter exists but untested live. Hosted/remote provider APIs not implemented.

## Demo: 6 steps (all implemented, live-verified)

| Step | Action | Command | Status |
|------|--------|---------|--------|
| 1 | Start project with one AI agent | `modelbridge profile seed --provider ollama --platform opencode` | Implemented, live-verified |
| 2 | Create structured context snapshot | `modelbridge models refresh` then `models stored` | Implemented, live-verified |
| 3 | Transfer context | `modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform opencode --dry-run`, then apply | Implemented, live-verified (transactional) |
| 4 | Load context into different agent | `modelbridge switch --profile ollama/qwen2.5-coder:7b` | Implemented, live-verified |
| 5 | Continue the project | `modelbridge history`, `models show qwen2.5-coder:7b` | Implemented, live-verified |
| 6 | Verify preservation | `modelbridge rollback --list`, SHA-256 backup verification | Implemented, live-verified |

All steps use real sockets on 8765/8766, not stubs. Dashboard on 8766 loads with injected API port 8765.

## Integrations: tested vs unverified

### Tested live (verified)
- Ollama provider → OpenCode platform (qwen2.5-coder:7b, real CLI switch, automated live suite)
- OpenAI-compatible provider → OpenCode platform (qwen2.5-coder:7b via real-socket fixtures, http://127.0.0.1:11434/v1)
- Ollama provider → OpenClaw platform (real CLI switch via documented `config patch`, isolated state)

### Unit-tested only (not live-verified)
- Apple platform adapter (18 tests, honest not_installed on non-Darwin)
- Workflow automation (tests exist, docs say "Works (unit)")
- Cursor platform adapter (directory exists, no live verification found)

### Not implemented / not tested
- Hosted/remote provider APIs (Phase 8 credential handling — not implemented)
- Non-loopback remote endpoints (refused by policy until credential reference configured)
- LM Studio / llama.cpp / vLLM as live servers (mentioned as examples, fixture-level only)
- Marketplace/Stripe plugin purchase flow (exists in code, not demoed)

## Features that should not be advertised yet

- Docker deployment (no Dockerfile)
- Ubuntu systemd service (no install-ubuntu.sh)
- Windows desktop installer (no modelbridge.bat / installer\*)
- Hosted API support (not implemented)
- Cursor integration (unit-tested at most)

## Severity summary

| Severity | Count | Items |
|----------|-------|-------|
| Medium | 1 | Demo step 2 (context snapshot) relies on models refresh which requires Ollama running — demo prerequisite not self-contained |
| Low | 1 | Cursor adapter exists but live status unknown |
| Informational | 1 | All 6 demo steps implemented and live-verified; 3 provider × platform combos tested live |

## Verified vs assumption

Verified: all 6 demo steps implemented and live-tested against real Ollama/OpenCode; real sockets on 8765/8766.
Assumption: none for demo steps — all traceable to live execution.

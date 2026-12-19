# GitHub README Improvements — ModelBridge

**Prepared:** 2026-12-03
**Status:** Draft (not approved for publishing; do not modify repo without approval)
**Purpose:** Honest, verified README that positions ModelBridge around cross-agent context transfer. No overclaiming.

---

## Current state (as documented)
- v1.0.0 codebase exists with 883 passing tests.
- Implements: context transfer/delivery/access, agent + integration registries, orchestration engine, event bus.
- Verified providers: ollama, openai-compatible, github (16 models).
- Does NOT yet include: cloud sync, team sharing, SSO, payment infrastructure.

---

## Suggested README structure

### 1. One-line value proposition
"Cross-agent context transfer for AI developers: preserve project state when switching between AI tools and agents."

### 2. Problem statement (one short paragraph)
Context is lost when switching between AI tools (Cursor, Claude Code, ChatGPT, Codex, Ollama), forcing re-explanation, redundant context gathering, and token waste. Existing agent frameworks acknowledge this as open RFCs but don't solve it.

### 3. What ModelBridge does (verified capabilities)
- Capture project state and conversation context from an agent session.
- Transfer context to another agent/tool on the same project.
- Preserve project state across session breaks.
- Route context through MCP integrations.
- Local-first: data stays on your machine; you pay your own model providers.

### 4. What ModelBridge does NOT do (honesty section)
- No cloud sync across accounts (v1.0.0).
- No team/shared workspaces.
- No SSO or enterprise permissions.
- No payment/checkout infrastructure.
- Not a memory product or observability platform.

### 5. Installation
- pip-installable package; run locally.
- Configure providers via existing API contracts (no backend changes).

### 6. Quick start (3 steps)
1. Install ModelBridge.
2. Start a session with Agent A; capture context.
3. Switch to Agent B; transfer context.

### 7. Supported providers
- ollama, openai-compatible, github (verified in v1.0.0).

### 8. Roadmap status
- v1.0.0: local context transfer (released).
- Under evaluation: cloud sync, team context, MCP routing expansion — gated on customer validation (10 paying pilots).

### 9. Contributing / license
- OSS core; contribution guidelines.

### 10. Contact / issues
- GitHub issues only; no email addresses published without approval.

---

## What to avoid (honesty rules)
- Do not claim "enterprise ready," "SOC-2 compliant," or "air-gapped" unless verified.
- Do not claim "used by N companies" or "N paying customers" until validated.
- Do not embed pricing as final; mark as "experiment under test."

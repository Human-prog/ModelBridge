# Product Demonstration Script — ModelBridge

**Prepared:** 2026-12-03
**Status:** Draft (not approved for use; do not publish or demo externally without approval)
**Goal:** Demonstrate the existing v1.0.0 cross-agent context-transfer capability honestly — what works, what doesn't, and where the gaps are. No feature overstatement.

---

## Pre-demo setup (verifier)

- Confirm ModelBridge v1.0.0 is running locally with real API backend (ollama, openai-compatible, github providers).
- Confirm 16 models, 3 providers reachable via API diagnostics.
- Prepare two distinct agent contexts (e.g., Claude Code session + Cursor session) on the same project.
- Do NOT fabricate data, mock responses, or credentials. Show real backend data only.

---

## Demo flow (~15 min)

### 1. Context capture (~3 min)
- Show an active agent session with project state (files, recent commands, conversation history).
- Trigger a context snapshot via ModelBridge.
- Show the captured context object in the dashboard (real data).

### 2. Context transfer (~5 min)
- Switch to a second agent/tool on the same project.
- Initiate a context transfer from session A to session B.
- Show session B receiving the transferred context.
- Point out what transferred cleanly vs. what required manual re-entry.

### 3. Cross-agent compatibility (~3 min)
- Repeat the transfer across a different provider pair (e.g., Ollama → OpenAI-compatible).
- Note any fidelity loss or provider-specific limitations.

### 4. Project-state preservation (~2 min)
- Show a saved project state snapshot restored after a simulated session break.
- Highlight what is preserved and what is lost.

### 5. Honest gap acknowledgment (~2 min)
- State clearly what v1.0.0 does NOT do (no cloud sync, no team sharing, no SSO, no payment infra).
- Invite the viewer to identify what's missing for their workflow.

---

## What to measure during the demo (for product validation framework)

- Transfer accuracy: did the receiving agent act on transferred context correctly?
- Context completeness: what % of relevant context transferred vs. was lost?
- Transfer latency: time from trigger to receipt.
- Failed transfers: count and reason.
- Recovery behavior: what happens on failure?
- Installation friction: time to install + first successful transfer.
- User activation: did the user complete a transfer unassisted?
- Repeat usage: did the user attempt a second transfer?

---

## Post-demo questions (non-leading)

1. What did you expect to happen that didn't?
2. What part of the demo most closely matches your current workflow?
3. What part felt least useful? Why?
4. How does this compare to your current workaround?
5. What would need to be true for you to use this regularly?

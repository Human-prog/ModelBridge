# Reddit Launch Drafts — ModelBridge

**Prepared:** 2026-12-03
**Status:** Draft (not approved for publishing; do not post without approval)
**Format:** Per-subreddit draft copy; link to GitHub repo (not yet created/published)

---

## Draft 1 — r/AI_Agents

**Title:** Tired of re-explaining your project to every AI agent? I built a local context-transfer tool.

**Body:**
Every time I switch from Cursor to Claude Code (or ChatGPT to Codex), I lose all context and have to re-explain my project from scratch. CLAUDE.md goes stale, git log is too token-expensive, and per-agent memory doesn't cross tools.

I built ModelBridge to capture context from one agent session and transfer it to another — locally, framework-agnostic, no lock-in. v1.0.0 supports ollama, openai-compatible, and github providers, with 883 tests.

I'm still figuring out whether developers will pay for context transfer, so this is genuinely an open question, not a pitch. If you switch between AI tools daily, what do you use now for context continuity?

GitHub: [link — not yet published]

---

## Draft 2 — r/cursor

**Title:** Context loss switching between Cursor and other AI tools — how are you handling it?

**Body:**
Context loss when switching Cursor ↔ other AI tools is a recurring problem. I built ModelBridge as a local-first context-transfer layer that works across Cursor, Claude Code, ChatGPT, Codex, and Ollama.

It captures project state from one session and transfers it to another. Data stays on your machine. v1.0.0 is open source with 883 tests.

Not asking for money — just trying to understand if this is a problem worth solving. What's your workaround today?

GitHub: [link — not yet published]

---

## Draft 3 — r/LocalLLaMA / r/Ollama

**Title:** Local-first context transfer between AI agents and tools

**Body:**
ModelBridge transfers project context between AI agents locally — no cloud, no lock-in. Works with Ollama, openai-compatible endpoints, and github providers. v1.0.0 released, 883 tests.

If you run local models and switch between tools, I'd value your take on whether cross-agent context transfer is something you'd use or pay for.

GitHub: [link — not yet published]

---

## Posting rules (binding)
- Post only with explicit approval.
- Do not claim paying customers, enterprise readiness, or SOC-2 compliance.
- Do not embed final pricing.
- Do not collect contact info from commenters or DMs.
- Link only to the GitHub repo (once published and approved).

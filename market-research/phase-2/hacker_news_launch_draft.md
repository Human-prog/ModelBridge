# Hacker News Launch Draft — ModelBridge

**Prepared:** 2026-12-03
**Status:** Draft (not approved for publishing; do not submit without approval)
**Format:** HN title + comment text; link to GitHub repo (not yet created/published)

---

## Title (draft)
"Show HN: ModelBridge — cross-agent context transfer for AI developers (local-first, open source)"

## Body (draft)

Hi HN — I've been working on ModelBridge, a local-first tool that transfers project context between AI agents and tools (Cursor, Claude Code, ChatGPT, Codex, Ollama).

The problem: every time you switch AI tools, you lose context and re-explain your project from scratch. CLAUDE.md goes stale; git log is too token-expensive; per-agent memory doesn't cross tools. Several agent frameworks (Claude Code, AutoGen, OpenAI Swarm) have open RFCs for this but nothing shipped.

ModelBridge captures context from one session and transfers it to another, keeping data local. v1.0.0 is out with 883 tests, supporting ollama/openai-compatible/github providers.

I'm not sure yet whether developers will pay for this — that's what I'm trying to figure out. If you switch between AI tools daily, I'd love to hear what you use now and what you'd want in a context-transfer tool.

GitHub: [repo link — not yet published]

---

## Comment guidelines (when commenting on related threads)

- Do not pitch ModelBridge as a solution unless the thread is directly about context loss.
- Link to GitHub only when asked or when the thread explicitly invites tool recommendations.
- Do not claim paying customers or enterprise readiness.
- Do not collect contact info from commenters.

---

## Target threads (from customer_evidence.csv)
- Reddit r/ChatGPT #24, r/AI_Agents #25/#28/#29, r/AIMemory #26, r/cursor #27, r/AiAutomations #30
- HN Ask HN #31
- GitHub issues #33–#39

Do not post to these without explicit approval.

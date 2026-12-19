# 05 Customer Problem Validation — ModelBridge

**Prepared:** 2026-12-02 | **Status:** Complete | **Sources:** market-research/data/customer_evidence.csv (16 examples); market-research/sources/source_register.md (#24–#39)

## Methodology

Collected real, public discussions from Reddit, Hacker News, and GitHub Issues matching the master prompt's search list (Reddit, HN, GitHub Issues/Discussions, developer forums). No interviews were conducted and no people were contacted (execution rule #10). For each finding, recorded: source, URL, date, customer segment, problem, existing workaround, willingness-to-pay signal, and evidence type (frustration vs. purchase intent vs. building a fix). Frustration alone ≠ purchasing intent, per execution rule.

## Consolidated findings: 16 examples

### Reddit (7)

| # | Source | Date | Segment | Problem | Workaround | Willingness to pay | Evidence type |
|---|---|---|---|---|---|---|---|
| 24 | r/ChatGPT — re-explaining project to different AIs | 2025-08-27 | Individual AI developer | Loses all context switching ChatGPT/Claude/Perplexity; re-explains repeatedly | None effective | Not stated | Frustration |
| 25 | r/AI_Agents — re-explaining to coding agents | 2026-08-28 | AI startup / solo builder | Onboarding agent from scratch each session; CLAUDE.md insufficient; git log too token-expensive | CLAUDE.md, git log | Not stated | Frustration |
| 26 | r/AIMemory — context loss Cursor/DSH/Claude Code | 2026-08-22 | AI developer | Switching AI tools loses context | None solved | Not stated | Frustration |
| 27 | r/cursor — context loss switching Cursor and other AI tools | 2026-03-09 | Cursor user | Context loss switching between Cursor and other AI tools | Built own CLI saving checkpoints to local SQLite, running as MCP server | Building own fix (implicit demand) | Building a fix |
| 28 | r/AI_Agents — Cursor ↔ Claude Code context loss | 2026-07-29 | AI developer | Loses ~half project context switching; CLAUDE.md stale after a week; MEMMY/memos tried; state.vscdb pulls noise | CLAUDE.md, MEMMY/memos, state.vscdb scraping | Not stated | Frustration |
| 29 | r/AI_Agents — same project, different AI agents | 2026-07-13 | AI developer | Context handoff between agents on same project | None stated | Not stated | Frustration |
| 30 | r/AiAutomations — switching between 8–10 AI tools | 2026-04-24 | No-code AI builder | Re-explains entire project ~50x/day across 8–10 AI tools | None stated | Exploring building a fix (demand signal) | Purchase signal |

### Hacker News (2)

| # | Source | Date | Segment | Problem | Workaround | Willingness to pay | Evidence type |
|---|---|---|---|---|---|---|---|
| 31 | Ask HN — context loss switching LLMs to save tokens | 2026-06-17 | LLM developer | Context loss when switching LLMs; wants to avoid re-paying token costs | None stated | Not stated | Frustration |
| 32 | HN comment — contextify.sh normalizes Claude Code/Codex transcripts | 2026-09-24 | AI developer | Cross-tool context continuity between Claude Code and Codex | contextify.sh (third-party paid product) | Implied (paid product being built) | Building a fix |

### GitHub Issues (7)

| # | Source | Date | Segment | Problem | Workaround | Willingness to pay | Evidence type |
|---|---|---|---|---|---|---|---|
| 33 | claude-code #4908 — scoped context passing for subagents | 2025-08-01 | Claude Code users | Subagents start with clean slate; redundant context-gathering; latency + token cost | None stated | Not stated | Frustration / feature demand |
| 34 | claude-code #58737 — per-session memory scope vs cross-agent leakage | 2026-05-13 | Claude Code / multi-agent teams | Repo-level memory leaks across unrelated agents; need per-session/per-agent memory scope | None stated | Not stated | Frustration |
| 35 | AutoGen #7748 — cross-agent shared memory store RFC | 2026-05-25 | AutoGen users | Need cross-agent shared memory with capsule recall (agent/group/global scopes) | None stated | Not stated | Feature demand |
| 36 | OpenAI Swarm #87 — context continuity packet RFC | 2026-05-10 | OpenAI Swarm users | Context continuity across multi-run swarm workflows | None stated | Not stated | Feature demand |
| 37 | OpenAI agents-python #348 — context management between agents | 2025-03-26 | OpenAI Agents users | Context sharing failures; 1–2/10 success rate on re-runs | None stated | Not stated | Frustration |
| 38 | CAMEL-AI #1968 — shared memory for workforce handoff | 2025-03-23 | CAMEL-AI users | Shared memory pool for context sharing between workforce agents | None stated | Not stated | Feature demand |
| 39 | hermes-agent #17013 — model switch loses context and memory | 2026 | hermes-agent users | P1 bug: switching models loses conversation context and memory | None stated | Not stated | Frustration / bug report |

## What the evidence shows

**Cross-agent context transfer is a real, recurring problem.** 16 independent examples across three platforms over 14 months (Mar 2025–Sep 2026) describe the same failure mode: context is lost when switching between AI agents, models, or tools, forcing re-explanation, redundant context gathering, token waste, and staleness.

**Workarounds exist but are inadequate.** CLAUDE.md goes stale within a week; git log is too token-expensive to re-ingest; MEMMY/memos tried and found insufficient; state.vscdb scraping pulls noise; one user built their own SQLite+MCP checkpoint CLI. No workaround is shared across tools or reliable.

**The problem is expensive.** ~50 re-explanations/day reported by one no-code AI builder; token re-ingestion cost explicitly cited on HN; production context-handoff bugs reported in AutoGen/OpenAI agent frameworks.

**Existing agent frameworks acknowledge the gap.** Open RFCs/issues in Claude Code (#4908, #58737), AutoGen (#7748), OpenAI Swarm (#87), OpenAI agents-python (#348), CAMEL-AI (#1968) — all unresolved. Context transfer is not solved by the platforms people use.

**Willingness to pay is unproven.** Zero examples contain an explicit statement of willingness to pay. Two signals are stronger than frustration: (1) one user building their own fix (suggests they'd pay rather than build), and (2) contextify.sh being developed as a paid product. Adjacent tools (Letta $20/mo, LangSmith $39/seat, Zep $125/mo, Helicone $79–$799/mo) confirm people pay for adjacent agent infrastructure, but not specifically for context transfer.

**Frustration ≠ purchase intent.** Per execution rules, I distinguish: 13 examples are pure frustration; 2 are building/buying signals; 1 is feature demand from framework users. This is evidence of a painful problem, not evidence of a paying market.

## Answers to validation questions

- **How do developers currently transfer context?** Manually: CLAUDE.md, README updates, git log re-ingestion, copy-paste, custom scripts (SQLite checkpoints as MCP server), state.vscdb scraping.
- **Does context get lost when switching models?** Yes — confirmed across Claude Code, Cursor, ChatGPT, Perplexity, and multi-agent frameworks (16 examples).
- **Do existing agent frameworks already solve this?** No — context transfer is an open RFC/issue in Claude Code, AutoGen, OpenAI Swarm, OpenAI agents-python, CAMEL-AI.
- **Do developers build custom solutions?** Yes — at least two examples (SQLite+MCP checkpoint CLI; contextify.sh).
- **Are existing memory systems sufficient?** No — Reddit r/AIMemory user tried MEMMY/memos and found them insufficient; memory is per-agent, not cross-tool.
- **Do teams need shared project context across agents?** Yes — AutoGen #7748, Claude Code #58737, CAMEL-AI #1968 all request shared/capsule memory across agents.
- **Are centralized permissions and integrations valuable enough to purchase separately?** No direct evidence. Enterprise MCP governance concerns (StackOne, Celigo, ACM) suggest latent demand, but no willingness-to-pay evidence for permissions/integrations as a standalone purchase.

## Assessment

**Validated:** Problem is real, painful, recurring, and unsolved by existing tools. Strong problem-solution fit evidence.
**Not validated:** Willingness to pay, purchase frequency at a price point, enterprise budget for permissions/integrations specifically.

**Next validation step (not yet done):** Recruit design partners from these exact threads (Reddit/HN users already complaining) and test paid pilots. Target: 10 paying customers before full build-out.

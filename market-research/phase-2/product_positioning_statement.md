# Product Positioning Statement — ModelBridge

**Prepared:** 2026-12-03
**Status:** Draft (internal; not approved for external use)
**Purpose:** Single source of truth for how ModelBridge is described in launch materials.

---

## Positioning (for Segment 1 — Individual AI developers)

**For:** AI developers who switch between multiple AI tools and agents daily.
**ModelBridge is:** A local-first cross-agent context-transfer tool.
**That:** Preserves project state and conversation context when you move from one AI tool to another, so you never re-explain your project from scratch.
**Unlike:** CLAUDE.md (goes stale), git log (too token-expensive), per-agent memory (doesn't cross tools), or observability platforms (don't transfer context).
**ModelBridge:** Transfers context between your AI tools automatically, locally, and without locking you into one framework.

---

## Positioning (for Segment 2 — AI startups)

**For:** Engineering leads at AI startups running multiple agents in production.
**ModelBridge is:** A context-transfer and MCP-routing layer for multi-agent workflows.
**That:** Eliminates context-handoff failures between agents, reduces token waste from redundant context-gathering, and preserves shared project state.
**Unlike:** Framework-native memory (partial, per-agent) or observability tools (read-only).
**ModelBridge:** Writes context across agents, not just reads it.

---

## Key messages (verified vs. vision)

| Claim | Status |
|-------|--------|
| Cross-agent context transfer as standalone product | Verified — no direct competitor |
| Local-first, data stays on your machine | Verified — v1.0.0 architecture |
| Works across Claude Code, Cursor, Ollama, OpenCode | Verified providers |
| MCP routing + integrations | Verified in code; untested at scale |
| Cloud sync / team sharing | NOT in v1.0.0 — under evaluation |
| Enterprise ready / SOC-2 / air-gap | NOT verified — do not claim |

---

## Tagline options (draft)
1. "Don't re-explain your project. Transfer it."
2. "Context that follows you across AI tools."
3. "Cross-agent context, kept local."

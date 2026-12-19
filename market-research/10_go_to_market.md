# 10 Go-To-Market Strategy — ModelBridge

**Prepared:** 2026-12-02 | **Status:** Complete | **Sources:** customer validation (#24–#39); segments (04); pricing (08); monetization (07); competitor analysis (03)

## Acquisition channel evaluation

| Channel | Cost | Speed | Fit for ModelBridge | Verdict |
|---|---|---|---|---|
| GitHub OSS distribution | Near zero | Medium | Excellent — AI developers live on GitHub; OSS core is the adoption engine | Primary (launch channel) |
| Hacker News launch | Zero | Fast | Good — HN audience discusses context loss (2 examples found); AI/infra threads get traction | Primary (first 10–100 customers) |
| Product Hunt | Zero | Fast | Moderate — developer tools category is competitive; one-time spike | Secondary |
| Technical content marketing | Low-medium | Slow | High — context-transfer problem needs explanation; blog posts convert search traffic | Primary (long-term) |
| AI developer conferences | High | Slow | Moderate — expensive; better after product-market fit | Later |
| Partnerships with AI frameworks | Medium | Slow | Good but uncertain — LangChain/AutoGen may see ModelBridge as complement or threat | Later |
| MCP ecosystem integrations | Low-medium | Medium | High — MCP is nascent; integrations demonstrate routing value; mcp.so directory | Primary (differentiation) |
| Direct outreach to AI startups | Low (time) | Medium | Good — Segment 3 already pays for adjacent tools | Secondary (after wedge validation) |
| Enterprise sales | High | Slow | Fits Segment 5 but long cycles; not for launch | Later (post-wedge) |

**Lowest-cost channels:** GitHub OSS + HN launch + technical content (near-zero cash cost).

**Best initial launch strategy:** OSS launch on GitHub → HN/Reddit show-then-tell posts linking to GitHub → recruit design partners from threads already discussing the problem → Product Hunt spike → content marketing for ongoing inbound.

## Customer acquisition roadmap

### First 10 customers (months 1–3)
- Launch OSS repo on GitHub with README, README docs, Docker-free local install
- HN launch post: "Show HN: ModelBridge — local-first context transfer between AI agents"
- Reddit posts in r/LocalLLaMA, r/Cursor, r/AI_Agents, r/MachineLearning (self-promotion rules permitting)
- Recruit design partners directly from the 16 validated threads (Reddit/HN users already complaining)
- Offer free Pro access in exchange for feedback + testimonial
- **Goal:** 10 active users, 3 design partners, 1 paying pilot (test Pro at $20/mo)

### First 100 customers (months 4–9)
- Publish technical content: "How to preserve context when switching AI agents" (targets the exact search behavior in validation evidence)
- Integrate with 3–5 popular MCP servers; list on mcp.so; MCP directory discovery drives inbound
- Second HN launch with metrics (X users, Y context transfers)
- Team tier launch at $149/mo; convert design partners to paid
- **Goal:** 100 free users, 10–15 paying (mix Pro + Team), ~$2,000–$3,000 MRR

### First 1,000 customers (months 10–18)
- Content marketing engine (weekly posts, SEO for "context transfer AI agents", "MCP management")
- Enterprise pilot: 1 self-hosted deployment at $10K/year (Segment 5)
- Referral program for Pro users
- Paid acquisition experiment (small, $500–$1,000/month) only if organic CAC stays under $50
- **Goal:** 1,000 free users, 50–80 paying, $6,000–$10,000 MRR, 1 enterprise pilot

## Wedge → expansion path

**Phase 1 (wedge):** Cross-agent context transfer for individuals (Pro tier).
**Phase 2 (expand):** Team shared context + MCP routing (Team tier).
**Phase 3 (expand):** Enterprise self-hosted + permissions + governance (Enterprise tier).

## Messaging (hypothesis to test)

Primary: "Stop re-explaining your project to every AI agent. ModelBridge carries context across Cursor, Claude Code, OpenCode, and Ollama — locally, privately, automatically."

Secondary (enterprise): "Centralized MCP routing and agent permissions for AI teams that can't send context to the cloud."

## Risks to GTM

- OSS adoption without conversion (free users never pay) → mitigate with clear paid value gates (cloud sync, team sharing)
- HN/Reddit self-promotion limits → mitigate with genuine show-then-tell, not pitch posts
- Platform context features launch first → mitigate by shipping integrations depth faster than frameworks
- Long enterprise sales cycle → mitigate by not depending on enterprise for first 100 customers

## Sources

- Customer validation evidence: #24–#39 (Reddit/HN/GitHub threads are the recruitment pool)
- Segment priorities: document 04
- Pricing: document 08
- MCP ecosystem sources: #40–#43

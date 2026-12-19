# Phase 2: Customer Validation Strategy — ModelBridge

**Prepared:** 2026-12-03
**Status:** Draft (not yet approved for execution)
**Basis:** market-research/ documents 01–12 + data CSVs + source_register.md (#1–#43)
**Classification:** All claims below are labeled as Verified fact / Estimate / Assumption / Hypothesis / Recommendation

---

## 1. Purpose

Determine whether developers will actively use and pay for ModelBridge, gated on the cross-agent context-transfer value proposition. No product expansion, no paid infrastructure, no outreach, no publishing without explicit approval.

**Gate from document 12:** Proceed to full commercial build-out only after 10 paying customers at Pro/Team pricing within 6 months of wedge launch. If unmet, reassess scope or NO-GO.

---

## 2. Three strongest customer segments

Ranked by the research in market-research/04_customer_segments.md and 05_customer_problem_validation.md.

### Rank 1 — Individual AI developers (Segment 1)
**Evidence:** 7 Reddit + 2 HN + 7 GitHub examples (document 05); concentrated frustration with context switching between ChatGPT/Claude/Perplexity/Cursor/Claude Code.
- **Workflow:** One primary AI tool per session; switches tools mid-project; manually re-explains via CLAUDE.md, README, git log, copy-paste.
- **Pain frequency:** Daily to multiple times per day (one user reports ~50 re-explanations/day across 8–10 tools).
- **Purchasing authority:** Individual, own credit card, low friction.
- **Expected pricing range:** $15–30/mo (matches Letta Pro $20/mo anchor).
- **Barriers:** Free or very cheap to start; local-first preferred (privacy); must work with existing tools.
- **Why first:** Largest addressable audience; lowest purchase friction; highest pain frequency; open-source-friendly; concentrated public evidence threads to recruit from.

### Rank 2 — AI startups (Segment 3)
**Evidence:** Menlo Ventures stat (32% of builders use multiple agents together); GitHub issues #33–#39 (framework context problems); competitor pricing anchors.
- **Workflow:** 2–10 engineer teams building AI-native products; LangChain/CrewAI/AutoGen + Ollama/LiteLLM; 3–5 agents in production.
- **Pain frequency:** Weekly to daily.
- **Cost of problem:** Engineer hours, latency, token cost, production bugs from context loss.
- **Purchasing authority:** CTO/engineering lead; team budget up to ~$300/mo without CFO approval.
- **Expected pricing range:** $99–299/mo per team (anchors: Helicone Team $799/mo, Zep Flex Plus $375/mo suggest headroom above $299).
- **Barriers:** Must integrate with existing stack; security review; procurement.
- **Why second:** Already pay for adjacent agent infra (LangSmith/Zep/Helicone), proving adjacent budget exists; can validate Team pricing.

### Rank 3 — Enterprise AI engineering teams (Segment 5)
**Evidence:** ModelBridge security/local-first differentiators (SecureCore, OS-native vault, threat model, SECURITY.md); LiteLLM Enterprise capacity-based annual pricing.
- **Workflow:** Large teams building/deploying AI at scale; governance, security, self-hosting requirements.
- **Pain frequency:** Daily at scale.
- **Purchasing authority:** VP engineering / CISO / procurement.
- **Expected pricing range:** $5,000–$25,000+/yr custom (capacity-based like LiteLLM).
- **Barriers:** Long sales cycles; security audits; SOC-2/air-gap proof; incumbent platforms.
- **Why third (follow-on):** Highest willingness to pay and best fit for ModelBridge's security differentiators, but longest sales cycle — pursue only after wedge validation with segments 1–2.

---

## 3. Ten most relevant customer pain points

Derived from the 16 validated customer-evidence examples (document 05). All are frustration-level evidence; none contain explicit willingness-to-pay statements.

| # | Pain point | Evidence source | Evidence type |
|---|-----------|----------------|--------------|
| 1 | Context lost when switching between AI agents/tools | Reddit #24, #26, #28, #29; HN #31; GitHub #33–#39 | Frustration / feature demand |
| 2 | Re-explaining project state repeatedly | Reddit #24, #28, #30 (~50x/day) | Frustration / purchase signal |
| 3 | CLAUDE.md goes stale within ~1 week | Reddit #25, #28 | Frustration |
| 4 | Git log too token-expensive to re-ingest | Reddit #25, #28; HN #31 | Frustration |
| 5 | MEMMY/memos tried and found insufficient | Reddit #28 | Frustration |
| 6 | state.vscdb scraping pulls noise | Reddit #28 | Frustration |
| 7 | Production context-handoff bugs; 1–2/10 re-run success rate | GitHub #37 (openai/agents-python #348) | Frustration |
| 8 | Token waste from redundant context-gathering | GitHub #33 (claude-code #4908); HN #31 | Frustration / feature demand |
| 9 | No shared project context across agents | GitHub #35 (autogen #7748), #38 (camel #1968), #34 (claude #58737) | Feature demand |
| 10 | No centralized permissions/integrations for MCP | Competitor analysis: MCP auth/security nightmare (StackOne, Celigo, ACM) | Latent demand (no WTP evidence) |

---

## 4. Strongest competitor weaknesses

From market-research/03_competitor_analysis.md. No direct competitor exists for context transfer as a standalone paid product; these are indirect adjacencies.

| Competitor | Weakness (relevant to ModelBridge) |
|-----------|-----------------------------------|
| LangChain / LangGraph | Heavy framework; context is per-app, not cross-tool; vendor lock-in to LangChain abstractions |
| Mem0 | Memory product, not context transfer; expensive at scale ($249/mo); BYOK model confusion |
| Zep | Memory-focused; credit model unpredictable; credit burn opacity |
| Helicone | Observability, not context transfer; Team tier $799/mo is pricey |
| LangSmith | Observability-focused; per-seat pricing ($39/seat); context per-app |
| LiteLLM | Gateway, not context transfer or orchestration; self-hosting complexity |
| Portkey / Prisma AIRS | Acquired May 2026; Pro tier killed; pricing now opaque; enterprise sales-led |
| Letta | Memory is per-agent, not cross-tool context transfer |
| MCP ecosystem | Fragmented; poor DX; auth/security nightmare; no central updates; hard to secure/audit |
| Custom in-house scripts | Error-prone; time-consuming; not shared across tools (the status quo ModelBridge automates) |

---

## 5. Five most important product differentiators

| # | Differentiator | Basis |
|---|---------------|-------|
| 1 | Cross-agent context transfer as a standalone product | No direct competitor identified (category-creating) |
| 2 | Local-first architecture | Privacy; low cost to serve; air-gap capable; customers pay their own model providers |
| 3 | Framework-agnostic | Works across Claude Code, Cursor, Ollama, OpenCode, OpenClaw (verified providers in v1.0.0) |
| 4 | MCP routing + integrations registry | Direct response to MCP fragmentation/governance gap |
| 5 | Security-focused | SecureCore, OS-native vault (no secret values in profiles), threat model, SECURITY.md already exist |

---

## 6. Biggest commercial assumptions requiring validation

These are assumptions, not facts. Each must be tested before significant resource commitment.

| # | Assumption | Current evidence strength | Validation method |
|---|-----------|--------------------------|-------------------|
| A1 | Developers will pay for context transfer specifically | Weak — zero explicit WTP statements in 16 evidence examples | Paid pilot conversion (10 paying customers gate) |
| A2 | Free OSS → paid Pro conversion at $20/mo | Unproven — hypothesis-led pricing, not evidence-confirmed | Pricing experiment (Task 5); design partner trials |
| A3 | Teams will pay for shared project context + MCP routing | Unproven — no WTP evidence for permissions/integrations standalone | Team-tier pricing experiment with AI startups |
| A4 | Enterprise air-gap/self-host demand at $5K–25K/yr | Unproven — Segment 5 deferred; latent demand only | One air-gapped pilot before enterprise sales |
| A5 | Price sensitivity: $20 Pro / $149 Team will convert | Unproven — anchors from adjacent tools only | A/B pricing tests; post-testing questionnaire |

---

## 7. Phase 2 workstreams (summary)

| Task | Deliverable | Status |
|------|------------|--------|
| Task 1 | validation_strategy.md (this file) | In progress |
| Task 2 | customer_discovery.csv | In progress |
| Task 3 | 5 interview/questionnaire scripts | Planned |
| Task 4 | product_validation_framework.md | Planned |
| Task 5 | pricing_experiments.md | Planned |
| Task 6 | Launch preparation materials (README, positioning, landing page, HN/Reddit, demo outline, recruitment message) | Planned |
| Task 7 | execution_dashboard.md | Planned |
| Task 8 | weekly_assessment.md (template) | Planned |

---

## 8. Execution constraints (binding)

- Do not modify existing application source code.
- Do not purchase services or create paid subscriptions.
- Do not send outreach or make external contact without explicit approval.
- Do not publish anything without explicit approval.
- Keep all research evidence traceable to source_register.md entries.
- Maintain clear separation between facts, assumptions, and recommendations.
- Goal: discover whether customers will actually pay, not to prove success.

---

## Sources

- market-research/03_competitor_analysis.md
- market-research/04_customer_segments.md
- market-research/05_customer_problem_validation.md
- market-research/06_value_proposition.md
- market-research/07_monetization_strategy.md
- market-research/08_pricing_analysis.md
- market-research/09_financial_model.md
- market-research/10_go_to_market.md
- market-research/11_risk_analysis.md
- market-research/12_recommendations.md
- market-research/data/customer_evidence.csv
- market-research/data/pricing_comparison.csv
- market-research/sources/source_register.md (#1–#43)

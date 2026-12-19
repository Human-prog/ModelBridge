# 02 Market Analysis — ModelBridge

**Prepared:** 2026-12-02 | **Status:** Complete | **Sources:** market-research/sources/source_register.md (sources #1–#43); data/market_sources.csv

## Methodology statement

Every market-size figure below is either (a) a verified fact from a primary source, labeled "Fact," or (b) an estimate derived from verified facts with explicit assumptions, labeled "Estimate." No market size is invented. Where reliable public data does not exist (context transfer, MCP infrastructure/tooling, AI context management as standalone markets), this is stated explicitly. TAM/SAM/SOM figures are bottom-up derivations from Kearney and Menlo Ventures anchors, not top-down fabrications.

Anchor facts used:
- Menlo Ventures, 2026 State of Enterprise AI (Sep 2026): enterprise AI deployment spend $177B vs $33B prior year; AI app market $77.3B vs $19B; coding $34.0B (7.7x YoY); enterprise chatbots $25.0B (3.0x YoY); 74% of builders use agents; 32% use multiple agents together; AI-native providers capture 77% of app-layer and 90% of infra-layer spend; OpenRouter agent traffic up 37x; coding is 96% AI-native. [Source #1]
- Kearney, "The emerging agentic AI software infrastructure market" (Mar 10, 2026): agentic AI software infra market mid-single-digit billions today → tens/hundreds of billions by early 2030s, CAGR >40%; AI software infrastructure ~$30B today growing >40% CAGR. [Source #4]
- Gartner MQ for AI Application Development Platforms (2026, paywall — summary accessed only). [Sources #2, #3]
- IDC AI Software Factory Market Perspective (2026, paywall — summary accessed only). [Source #5]
- Everest Group PEAK Matrix 2026 (paywall — summary accessed only; 24 providers evaluated). [Source #6]

## Market definitions and assessments

### 1. AI agent infrastructure

**Definition:** Platforms and tools that connect AI models, agents, tools, plugins, and external services through a unified infrastructure layer — routing, orchestration, context, memory, and governance for agent-based AI applications.

**Development stage:** Early growth / nascent. Menlo Ventures reports 74% of builders use agents (up from 27% startup deployments in 2025), but production deployment is still early; 90% of infra-layer spend goes to AI-native providers, indicating incumbents have not yet captured the layer.

**Major trends:** Shift from single-model chat to multi-agent workflows; agent traffic growth (OpenRouter +37x); enterprise deployment spend up 5.4x YoY ($33B → $177B); coding leads adoption (96% AI-native, $34B spend).

**Customer problems:** Context loss between agents; fragmented tool integrations; no centralized permissions; model-switching resets state; observability/eval gaps across agents.

**Spending patterns:** Enterprises spending heavily on AI apps and infrastructure; willingness to pay confirmed for adjacent tools (LangSmith Plus $39/seat, Zep Flex $125/mo, Helicone Team $799/mo). No direct spend data for agent infrastructure specifically.

**Growth estimates:** Enterprise AI deployment spend $177B (2026) vs $33B (2025) — 5.4x YoY (Menlo Ventures, verified fact). AI-native providers capture 90% of infra-layer spend.

**Adoption drivers:** Developer productivity pressure; coding automation; enterprise AI mandates; MCP standardization creating interoperability demand.

**Barriers:** Security/data residency; model provider lock-in; immature eval/observability; context management immaturity.

**Opportunity for new entrants:** No dominant agent infrastructure winner; platforms (LangChain, LlamaIndex, Semantic Kernel) are frameworks, not infrastructure; local-first and security-focused positioning is open.

### 2. Multi-agent orchestration

**Definition:** Tools that coordinate multiple agents working together, including task decomposition, inter-agent communication, shared memory, and handoffs.

**Development stage:** Nascent. 32% of builders use multiple agents together (Menlo Ventures); open-source frameworks (LangGraph, CrewAI, AutoGen) lead; enterprise orchestration tooling is immature.

**Trends:** Multi-agent RFCs across OpenAI Swarm (#87), AutoGen (#7748), Claude Code (#4908, #58737); agentic workflows moving from experiment to production.

**Problems:** Context handoff failures; redundant context-gathering; latency and token cost of re-onboarding agents; memory leakage across agents.

**Spending:** No public data. Adjacent orchestration observability (LangSmith, Helicone) shows willingness to pay $39–$799/mo.

**Growth:** Kearney: agentic AI software infra >40% CAGR; mid-single-digit billions today → tens/hundreds of billions by early 2030s.

**Drivers:** Complex task automation; coding agent teams; enterprise process automation.

**Barriers:** Debugging multi-agent failures; cost of multiple model calls; trust/control.

**Opportunity:** Orchestration = differentiation layer per Kearney (runtimes standardize/open, orchestration differentiates on security/visibility/governance/interoperability/cost).

### 3. AI context management

**Definition:** Systems that preserve, transfer, and share context (project state, conversation history, working memory) across models, agents, and sessions.

**Development stage:** Very nascent / pre-commercial. No public market size exists. Evidence is problem-validation only (Reddit/HN/GitHub), not spend data.

**Trends:** Context windows growing but not solving cross-tool continuity; memory products (Mem0, Zep, Letta) emerging; context-transfer RFCs in major agent frameworks.

**Problems:** "Re-explain entire project 50x/day" (Reddit); half-project context loss switching Cursor ↔ Claude Code; CLAUDE.md goes stale; git log too token-expensive to re-ingest.

**Spending:** No public data. Mem0 Pro $249/mo and Zep Flex $125/mo show adjacent memory-tool willingness to pay.

**Growth:** Not quantifiable from public sources — stated explicitly as unknown.

**Drivers:** Multi-tool AI workflows; expensive token re-ingestion; developer time cost.

**Barriers:** Context can be rebuilt manually (low urgency for some); privacy concerns sharing context across tools; no standard context format.

**Opportunity:** First movers in cross-agent context transfer face no established category leader.

### 4. Agent memory systems

**Definition:** Persistent memory layers for agents (vector/graph stores, memory pools, capsule recall).

**Development stage:** Early commercial. Vendors: Mem0, Zep, Letta (all with public pricing); plus framework-native memory (LangChain, LlamaIndex).

**Trends:** Graph memory (Mem0); credit-based pricing (Zep); agent-native memory as a feature (Letta).

**Problems:** Memory siloed per agent; no cross-agent memory standard; retrieval relevance; cost of storing/embedding context.

**Spending:** Mem0 Pro $249/mo (500K adds); Zep Flex $125/mo (50K credits) / Flex Plus $375/mo (200K); Letta Pro $20/mo. Willingness to pay confirmed at $20–$249/mo for memory alone.

**Growth:** No public market-size figure; derived from agent adoption growth (74% of builders use agents).

**Drivers:** Agent statefulness; long-running agent workflows.

**Barriers:** BYOK free tiers reduce paid conversion; framework-native memory may commoditize.

**Opportunity:** ModelBridge could integrate rather than compete — memory is adjacent, not core.

### 5. Model interoperability / LLM routing

**Definition:** Unified access to multiple models/providers (Ollama, OpenAI, Anthropic, etc.) through a single gateway or proxy.

**Development stage:** Early commercial. Vendors: LiteLLM (OSS + Enterprise), Portkey (acquired by Palo Alto Networks → Prisma AIRS), OpenRouter (traffic data only, no pricing found).

**Trends:** Gateway consolidation; LiteLLM "never per token" enterprise pricing; Portkey acquisition signals strategic value of AI gateways.

**Problems:** Provider fragmentation; inconsistent APIs; cost tracking across models; auth per provider.

**Spending:** LiteLLM Enterprise = annual, sized to gateway capacity, never per token. Portkey Pro ($49/mo) discontinued post-acquisition.

**Growth:** Correlated with multi-model adoption (74% of builders use agents; coding 96% AI-native).

**Drivers:** Multi-model strategies; cost optimization; vendor lock-in avoidance.

**Barriers:** Model providers already offer unified access in some cases; open-source gateways are free.

**Opportunity:** ModelBridge already supports Ollama, OpenCode, Cursor, OpenClaw — routing is a real capability, but crowded space.

### 6. MCP infrastructure and tooling

**Definition:** Servers, clients, registries, auth, and governance for the Model Context Protocol (MCP) ecosystem.

**Development stage:** Very nascent. MCP is a 2024–2026 standard; tooling immature.

**Trends:** Remote MCP servers inevitable but not easy (The New Stack); MCP auth nightmare — every server reinvents auth (StackOne); enterprise MCP adoption survey (Celigo, 2026) reports governance/security/integration challenges; ACM paper documents five fault categories in MCP software from practitioner survey.

**Problems:** Limited interoperability of local MCP servers; no central updates; hard to secure/audit; poor DX; MCP sprawl; no standardized auth.

**Spending:** No public data. Zep includes MCP seats in pricing (5 MCP seats at $125/mo Flex) — indirect evidence of MCP tooling value.

**Growth:** Not quantifiable — MCP market size not published by any credible source reviewed.

**Drivers:** Agent-tool integration demand; standardization push.

**Barriers:** Immature auth/governance; server fragmentation; security concerns.

**Opportunity:** Centralized MCP management and routing is a genuine gap ModelBridge's integrations registry addresses.

### 7. AI developer platforms

**Definition:** End-to-end platforms to build, deploy, run, manage, operate, and govern AI applications and agents (Gartner/IDC/Everest category).

**Development stage:** Growth. Gartner MQ and Everest PEAK Matrix (24 providers) confirm a defined analyst category.

**Trends:** Platforms combine model access, grounding, dev frameworks, memory, evaluation, observability, guardrails; AI application development platforms unify capabilities.

**Problems:** Fragmented toolchain; production readiness gaps; governance; cost.

**Spending:** Enterprise AI deployment spend $177B includes platform spend; AI-native providers capture 90% of infra-layer spend.

**Growth:** >40% CAGR for AI software infrastructure (Kearney).

**Drivers:** Enterprise AI productionization; governance mandates.

**Barriers:** Vendor lock-in; complexity; skills shortage.

**Opportunity:** ModelBridge is infrastructure, not a full platform — complementary positioning.

### 8. LLM application infrastructure

**Definition:** Inference, gateway, observability, eval, and tooling layers under LLM applications.

**Development stage:** Growth/commercial. Vendors: LangSmith, Helicone, Portkey, LiteLLM, LlamaCloud.

**Trends:** AI-native providers capture 90% of infra-layer spend (Menlo); eval/observability leads M&A (13 of 45 deals, Ascento).

**Problems:** Cost tracking; eval; observability across models; prompt management.

**Spending:** LangSmith Plus $39/seat; Helicone $79–$799/mo; LlamaParse Pro $500/mo; LiteLLM Enterprise capacity-based.

**Growth:** Correlated with $77.3B AI app market (Menlo).

**Drivers:** LLM app productionization; cost governance.

**Barriers:** Commoditization of observability; model providers adding native features.

**Opportunity:** Adjacent; ModelBridge could integrate with observability rather than compete.

### 9. AI workflow automation

**Definition:** No-code/low-code automation of AI-powered workflows (Zapier-style with AI agents).

**Development stage:** Growth/commercial. Crowded (Zapier, Make, n8n, plus AI-native entrants).

**Trends:** AI agents in automation; no-code AI builder growth.

**Problems:** Tool sprawl; re-explaining context across tools (Reddit r/AiAutomations: 50x/day).

**Spending:** No public data specific to AI workflow automation.

**Growth:** Not quantifiable from sources reviewed.

**Drivers:** Business process automation; no-code AI.

**Barriers:** Tool sprawl; reliability; governance.

**Opportunity:** Adjacent; context-transfer pain reported by no-code AI builders is a real entry point.

### 10. Enterprise AI infrastructure

**Definition:** Infrastructure for enterprise AI: security, governance, self-hosted/air-gapped deployments, access control.

**Development stage:** Early commercial. Enterprise buyers prioritize security and data residency.

**Trends:** Self-hosted demand (LiteLLM Enterprise air-gap); enterprise MCP governance concerns (Celigo, StackOne).

**Problems:** Data leaving the org; unauthorized tool access; audit gaps.

**Spending:** Part of $177B enterprise AI deployment spend; no infrastructure-only breakdown public.

**Growth:** >40% CAGR AI software infrastructure (Kearney).

**Drivers:** Security mandates; data sovereignty; AI governance regulation.

**Barriers:** Long sales cycles; procurement complexity; proof-of-security requirements.

**Opportunity:** ModelBridge's security focus (threat model, SECURITY.md, local-first) is a genuine enterprise differentiator.

## TAM / SAM / SOM

All figures are estimates derived from the anchors above, labeled as such.

| Layer | Definition | Estimate | Basis |
|---|---|---|---|
| **TAM** | Total addressable market: AI software infrastructure + agentic AI software infrastructure spend | ~$30B today (AI software infra, Kearney) growing >40% CAGR; agentic AI software infra mid-single-digit billions today → tens/hundreds of billions early 2030s | Kearney 2026 (verified facts); derivation is an estimate |
| **SAM** | Serviceable addressable market: agentic AI infrastructure subset relevant to ModelBridge (routing, orchestration, context, MCP management) | ~$1–5B today (mid-single-digit agentic AI infra band), subset of Kearney's agentic AI market | Estimate: assumes ModelBridge-relevant subset of agentic AI infra market; no public segmentation data exists |
| **SOM** | Serviceable obtainable market: ModelBridge's realistic 3-year capture of context-transfer + MCP routing buyers | $50M–$200M ARR potential (highly speculative) | Estimate: assumes 1–4% capture of SAM via open-source adoption → paid conversion; labeled hypothesis, not forecast |

**Explicit caveat:** TAM/SAM/SOM for context transfer specifically does not exist in any public source reviewed. The SOM figure is an assumption-driven scenario, not a market-size claim. Do not confuse market size with achievable revenue (execution rule #7).

## Sources

- Source #1: Menlo Ventures, 2026 State of Enterprise AI
- Source #2: Gartner MQ for AI Application Development Platforms (summary accessed, paywall)
- Source #3: Gartner Critical Capabilities for AI Application Development Platforms (summary accessed, paywall)
- Source #4: Kearney, The emerging agentic AI software infrastructure market (Mar 2026)
- Source #5: IDC, The AI Software Factory (summary accessed, paywall)
- Source #6: Everest Group PEAK Matrix 2026 (summary accessed, paywall)
- Source #7: Ascento Capital LLMOps M&A Report Q4 2026
- Sources #8–#14: Competitor pricing pages (primary)
- Sources #24–#39: Customer validation discussions (Reddit/HN/GitHub)
- Sources #40–#43: MCP infrastructure sources (ACM, The New Stack, StackOne, Celigo)

Full register: market-research/sources/source_register.md

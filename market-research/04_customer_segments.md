# 04 Customer Segments — ModelBridge

**Prepared:** 2026-12-02 | **Status:** Complete | **Sources:** customer_evidence.csv (16 examples), market analysis section 1 (Menlo/Kearney data), competitor analysis (willingness-to-pay anchors)

## Segment assessments (all 8 segments from the master prompt)

### Segment 1: Individual AI developers
**Current workflow:** Uses one primary AI tool (Cursor, Claude Code, ChatGPT) per session; switches tools mid-project; manually re-explains context via CLAUDE.md, README, git log, copy-paste.

**Biggest operational problem:** Context loss when switching between AI agents/tools; re-explaining project state wastes time and tokens.

**Existing solutions:** CLAUDE.md (goes stale), git log (too token-expensive), MEMMY/memos (tried, insufficient), custom CLI+SQLite checkpoints (one Reddit user built this).

**Context-transfer frequency:** Daily to multiple times per day (Reddit: ~50 re-explanations/day across 8–10 tools).

**Cost of problem:** Developer time (highest cost for individuals) + re-ingested token cost (HN Ask HN: "to save tokens").

**Would ModelBridge improve workflow?** Yes — automated context preservation across tool switches is the core value.

**Purchasing authority:** Individual (own credit card); low friction, low budget.

**Willingness to pay:** Unproven — no explicit statements; adjacent tools charge $20–$39/mo (Letta Pro, LangSmith Plus).

**Expected pricing range:** $15–30/mo (matches Letta Pro $20/mo anchor; previously considered Pro range).

**Barriers to adoption:** Must be free or very cheap to start; local-first preferred (privacy); must work with their existing tools.

**Evidence:** Reddit #24–#30; HN #31–#32; GitHub #39.

### Segment 2: Independent AI builders
**Current workflow:** Solo or two-person AI product builders; use multiple agents/frameworks; ship fast; context is everything.

**Problem:** Same context loss, higher stakes (shipping product depends on context continuity across agents).

**Existing solutions:** Same as segment 1 + custom scripts.

**Frequency:** High — context is their product.

**Cost:** Lost shipping speed; token waste.

**Improvement from ModelBridge:** High.

**Purchasing authority:** Individual/founder.

**Willingness to pay:** Unproven; likely higher than segment 1 if it speeds shipping.

**Expected range:** $20–50/mo.

**Barriers:** Budget constraints; must be reliable.

### Segment 3: AI startups
**Current workflow:** Small engineering teams (2–10 engineers) building AI-native products; multiple agents in production; use LangChain/CrewAI/AutoGen + Ollama/LiteLLM.

**Problem:** Multi-agent context handoff; onboarding new agents; context drift between agents; no centralized permissions/integrations.

**Existing solutions:** Framework-native memory (partial); custom orchestration glue.

**Frequency:** Weekly to daily.

**Cost:** Engineer hours; latency; token cost; production bugs from context loss.

**Improvement from ModelBridge:** High — especially multi-agent teams (32% of builders use multiple agents together, Menlo).

**Purchasing authority:** CTO/engineering lead; team budget.

**Willingness to pay:** Moderate-high — already pay for LangSmith/Zep/Helicone adjacent tools.

**Expected range:** $99–299/mo per team (matches previously considered Team range; anchors: Helicone Team $799/mo, Zep Flex Plus $375/mo suggest headroom above $299).

**Barriers:** Must integrate with existing stack; security review; procurement.

**Evidence:** Menlo 74%/32% stats; GitHub issues #33–#39 (framework context problems); competitor pricing anchors.

### Segment 4: Software development teams
**Current workflow:** Traditional software teams adopting AI coding agents; context across PRs, issues, agents.

**Problem:** AI context doesn't persist across sessions/agents; knowledge siloed.

**Existing solutions:** Documentation, wiki, tribal knowledge.

**Frequency:** Moderate.

**Cost:** Onboarding time; repeated explanations.

**Improvement:** Moderate — context transfer is less central than for AI-native teams.

**Purchasing authority:** Engineering manager/team lead.

**Willingness to pay:** Moderate — less urgent than AI startups.

**Expected range:** $50–150/mo per team.

**Barriers:** Not AI-native enough to feel pain acutely; procurement processes.

### Segment 5: Enterprise AI engineering teams
**Current workflow:** Large teams building/deploying AI at scale; governance, security, self-hosting requirements.

**Problem:** Centralized integrations, MCP governance, agent permissions, audit — exactly ModelBridge's security-focused capabilities.

**Existing solutions:** Enterprise platforms (LangChain Platform, Azure AI, custom platforms).

**Frequency:** Daily at scale.

**Cost:** Compliance risk; integration sprawl; security incidents.

**Improvement from ModelBridge:** High — local-first, self-hosted, permissions model matches enterprise needs (threat model, SECURITY.md already exist).

**Purchasing authority:** VP engineering / CISO / procurement.

**Willingness to pay:** High — enterprise budgets; LiteLLM Enterprise is capacity-based annual.

**Expected range:** $5,000–$25,000+/mo enterprise (custom; sized to capacity like LiteLLM).

**Barriers:** Long sales cycles; security audits; proof of SOC-2/air-gap; incumbent platforms.

### Segment 6: Companies building multi-agent systems
**Current workflow:** Production multi-agent workflows (research agents, coding agents, support agents).

**Problem:** Agent-to-agent context handoff failures; shared project context missing; memory leakage between agents.

**Existing solutions:** Open-agent-frameware memory (partial, RFC-stage).

**Frequency:** Daily.

**Cost:** Workflow failures; rework; token waste.

**Improvement:** Very high — core problem.

**Purchasing authority:** Team lead / product engineering.

**Willingness to pay:** Moderate-high — pain is acute and recurring.

**Expected range:** $149–499/mo per team.

**Barriers:** Must work with their agent framework; early-stage risk.

### Segment 7: AI infrastructure providers
**Current workflow:** Sell models, gateways, or agent platforms to other companies.

**Problem:** Their customers lose context; adding context transfer could be a value-add.

**Existing solutions:** None built in.

**Frequency:** N/A (they're vendors).

**Improvement:** ModelBridge as OEM/white-label or partnership.

**Purchasing authority:** Product/BD.

**Willingness to pay:** Partnership/rev-share model, not seat-based.

**Barriers:** Build-vs-buy; integration effort; competitive concerns.

### Segment 8: Agencies building AI-powered products
**Current workflow:** Client work; multiple client projects; context switching between clients and agents.

**Problem:** Cross-client context isolation + within-project context loss; data segregation critical.

**Existing solutions:** Manual separation; documentation.

**Frequency:** High (multiple clients).

**Cost:** Billable time wasted; client-context leakage risk.

**Improvement:** High if isolation is guaranteed.

**Purchasing authority:** Agency owner/ops lead.

**Willingness to pay:** Moderate.

**Expected range:** $99–299/mo per agency.

**Barriers:** Data segregation requirements; per-client pricing complexity.

## Top three initial customer segments

**Rank 1 — Individual AI developers (Segment 1).** Largest addressable audience; lowest purchase friction (credit card); highest frequency of pain (daily context switching); Reddit/HN evidence concentrated here; open-source-friendly (likely to adopt and promote OSS). Wedge product: free local-first desktop app + paid Pro tier.

**Rank 2 — AI startups (Segment 3).** Already pay for adjacent agent infra (LangSmith, Zep, Helicone); multi-agent pain is acute (32% of builders use multiple agents); team budgets; can validate $99–299/mo Team pricing. Wedge product: Team tier with shared project context + MCP routing.

**Rank 3 — Enterprise AI engineering teams (Segment 5).** Highest willingness to pay and best fit for ModelBridge's security/local-first differentiators; but longest sales cycle — pursue only after wedge validation with segments 1–2.

**Why not segments 4, 6, 7, 8 first:** Lower pain frequency (4), unproven budgets (6, 8), partnership complexity (7). Pursue after initial traction.

## Customer personas

**Persona A — "Alex," solo AI developer (Segment 1)**
- Uses Cursor + Claude Code + ChatGPT daily
- Re-explains project ~5–10x/day; CLAUDE.md goes stale after a week
- Pays $20/mo for Letta Pro; open to $15–30/mo for context continuity
- Buys on credit card; evaluates via GitHub/HN; no procurement
- Will try free OSS; converts if it saves ≥1 hour/week

**Persona B — "Sam," CTO of 6-person AI startup (Segment 3)**
- Team uses LangGraph + LiteLLM + Ollama; 3–5 agents in production
- Context handoff bugs cause production rework; token waste on re-onboarding
- Pays $39/seat LangSmith Plus; evaluating Zep/Mem0 for memory
- Team budget up to ~$300/mo without CFO approval
- Needs security story + self-host option for later enterprise deals

**Persona C — "Dana," enterprise AI engineering lead (Segment 5)**
- 50-person AI team; air-gapped requirements; SOC-2 needed
- MCP sprawl across 20+ servers; no centralized auth/audit (StackOne/ACM problems)
- Budget: enterprise annual contracts; buys via procurement
- Will pilot ModelBridge self-hosted if security docs pass review

## Sources

- Menlo Ventures 2026 State of Enterprise AI (#1): 74% builders use agents; 32% use multiple agents together; coding 96% AI-native
- Customer evidence CSV: Reddit #24–#30, HN #31–#32, GitHub #33–#39
- Competitor pricing pages (#8–#14): Letta Pro $20/mo, LangSmith Plus $39/seat, Zep Flex $125/mo, Helicone Team $799/mo, LiteLLM Enterprise capacity-based

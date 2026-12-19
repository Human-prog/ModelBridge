# 06 Value Proposition — ModelBridge

**Prepared:** 2026-12-02 | **Status:** Complete | **Sources:** product inspection (README, ARCHITECTURE.md, DATA_FLOW.md, ROADMAP.md); customer validation (#24–#39); competitor analysis (#8–#15); market analysis (#1–#7)

## Verified capability vs. product vision

From product inspection: ModelBridge v1.0.0 codebase includes context/transfer.py, context/delivery.py, context/access.py, agents/registry.py, orchestration/engine.py, integrations/registry.py, events/bus.py; 883 pytest passed. Supported connection targets: Ollama, OpenCode, Cursor, OpenClaw. Security docs exist (THREAT_MODEL.md, SECURITY.md).

**Verified (in code, v1.0.0):** Local-first model routing/orchestration across Ollama, OpenCode, Cursor, OpenClaw; context transfer/delivery modules; agent registry; orchestration engine; integrations registry; event bus; access/permissions modules; threat model and security documentation.

**Vision (not verified as implemented):** Cross-agent context transformation and transfer quality; project state preservation at scale; centralized MCP/tool routing governance; agent-specific and project-specific access permissions in production; observability/evaluation platform integration; modular multi-agent workflow orchestration.

Per execution rules, capabilities are treated as vision until commercially validated. Each capability below is evaluated independently for commercial value.

## Capability-by-capability commercial value assessment

| Capability | Vision vs verified | Commercial value | Evidence strength | Verdict |
|---|---|---|---|---|
| Cross-agent context transformation & transfer | Partially verified (context/transfer.py exists; quality untested commercially) | High — direct customer evidence (16 examples); unsolved by frameworks | Strong problem evidence; weak willingness-to-pay evidence | **Wedge candidate** |
| Preserving project state when switching models/agents | Partially verified (context/delivery.py) | High — same evidence as above | Strong problem evidence | **Wedge candidate** |
| Connecting different AI agents and frameworks | Verified (agents/registry.py, integrations/registry.py; Ollama/OpenCode/Cursor/OpenClaw targets) | Medium — crowded gateway space (LiteLLM, Portkey) | Adjacent willingness-to-pay (LiteLLM Enterprise capacity-based) | Complement |
| Centralized integrations and MCP/tool routing | Partially verified (integrations/registry.py) | Medium-high — MCP governance gaps documented (ACM, The New Stack, StackOne) | Latent enterprise demand; no direct WTP evidence | Platform feature |
| Agent-specific and project-specific access permissions | Partially verified (context/access.py) | Medium-high — enterprise security needs; but no WTP evidence for standalone | Enterprise segmentation (Segment 5) | Enterprise feature |
| Context management and structured memory | Partially verified | Medium — adjacent to Mem0/Zep/Letta ($20–$249/mo WTP) | Adjacent WTP evidence | Integrate, don't lead |
| Integration with observability and eval platforms | Vision (events/bus.py exists) | Low-medium as standalone; commoditized (Langfuse, Helicone) | Adjacent market | Complement |
| Modular orchestration of multi-agent workflows | Partially verified (orchestration/engine.py) | Medium — frameworks (LangGraph, CrewAI) dominate | Framework WTP unclear | Complement |

## Positioning options evaluated independently

### A. Cross-agent context infrastructure (the wedge)
**Value:** Solves a verified, painful, recurring problem with no established competitor. Direct customer language evidence exists.
**Buyers:** Individual AI developers, AI startups.
**Pricing anchor:** $15–30/mo Pro (Letta Pro $20/mo anchor).
**Risk:** Problem may not convert to payment; platforms could add native context sharing.
**Verdict: Strongest initial wedge.**

### B. AI agent orchestration infrastructure
**Value:** Crowded (LangGraph, CrewAI, AutoGen, Semantic Kernel). ModelBridge has no differentiation here yet.
**Buyers:** AI startups, agent teams.
**Pricing anchor:** Unclear; framework OSS is free.
**Risk:** Platform absorption; established mindshare leaders.
**Verdict: Not a differentiator; deprioritize as lead.**

### C. Unified integrations and MCP management
**Value:** MCP governance gaps are real (ACM fault taxonomy; The New Stack; StackOne auth nightmare; Celigo governance survey). Centralized MCP routing + auth is a genuine gap.
**Buyers:** Enterprise AI engineering teams, platform teams.
**Pricing anchor:** Enterprise annual, capacity-based (LiteLLM model); Zep includes MCP seats at $125–$375/mo.
**Risk:** Long sales cycles; security audit requirements; MCP itself is nascent.
**Verdict: Strong enterprise follow-on, not the wedge.**

### D. Enterprise agent governance and permissions
**Value:** Aligns with ModelBridge's security docs (threat model, SECURITY.md, local-first). Enterprise buyers care.
**Buyers:** Enterprise AI teams, CISO.
**Pricing anchor:** $5,000–$25,000+/mo custom.
**Risk:** No direct WTP evidence; procurement complexity; incumbents (Azure AI, LangChain Platform).
**Verdict: Enterprise upsell after wedge validation.**

### E. Combined platform
**Value:** Long-term vision; combines all above.
**Buyers:** All segments.
**Risk:** Too broad to launch; diluted positioning; competes with full platforms.
**Verdict: Long-term roadmap, not launch product.**

## Strongest initial wedge product

**Cross-agent context infrastructure** — local-first context transfer and state preservation for developers switching between AI agents/tools.

**Why:** (1) Direct, recurring customer evidence across Reddit/HN/GitHub; (2) no direct competitor; (3) frameworks explicitly acknowledge it as an open problem; (4) low purchase friction for individuals (credit card, $15–30/mo); (5) leverages verified ModelBridge code (context/transfer.py, context/delivery.py); (6) local-first aligns with security positioning and avoids hosted-infra margin pressure.

**Wedge scope (v1 paid):** Context snapshots across agent switches; project state preservation; basic MCP client integrations (Ollama, OpenCode, Cursor, OpenClaw); local storage; optional cloud sync.

**Out of scope for v1:** Multi-agent orchestration engine; enterprise permissions/SSO; observability platform integrations; air-gapped enterprise deployment.

## What to keep free vs monetize

**Keep free (OSS, local-first):**
- Core model routing across Ollama, OpenCode, Cursor, OpenClaw
- Local context storage and basic transfer
- MCP client integrations
- Single-user context snapshots

**Monetize:**
- **Pro ($15–30/mo):** Cloud sync of context across devices; higher snapshot limits; priority support; desktop app auto-updates.
- **Team ($99–299/mo):** Shared project context across team members; team workspaces; basic access controls; audit log.
- **Enterprise (custom, capacity-based like LiteLLM):** Self-hosted/air-gapped deployment; SSO/SCIM; agent-specific and project-specific permissions; MCP governance; SLA.

## Sources

- Product capability verification: ModelBridge README.md, ARCHITECTURE.md, DATA_FLOW.md, ROADMAP.md, PHASE_STATUS.md (local repository)
- Customer evidence: market-research/data/customer_evidence.csv (sources #24–#39)
- Competitor pricing: sources #8–#14 (LangSmith, LlamaParse, LiteLLM, Zep, Mem0, Letta, Helicone)
- MCP governance gaps: sources #40–#43 (ACM paper, The New Stack, StackOne, Celigo)

# 11 Risk Analysis — ModelBridge

**Prepared:** 2026-12-02 | **Status:** Complete | **Sources:** customer validation (#24–#39); competitor analysis (#8–#15); MCP sources (#40–#43); product inspection

## Pre-mortem: assume ModelBridge failed within 3 years

Ten most plausible failure reasons, each with a test to determine whether the risk is real before it kills the business.

| # | Failure reason | Plausibility | How to test (before it's fatal) |
|---|---|---|---|
| 1 | **Insufficient demand — pain doesn't convert to payment.** Developers complain but won't pay. Context is "good enough" manually. | High | Secure 10 paying pilots at $20/mo Pro within 3 months of launch. If <3 convert, demand is insufficient at that price. |
| 2 | **Platforms absorb the feature.** Claude Code (#4908, #58737), AutoGen (#7748), OpenAI Swarm (#87) all have open context-transfer RFCs; native context sharing commoditizes ModelBridge. | High | Monitor framework release notes monthly. Differentiate on MCP routing depth, cross-tool breadth, permissions — features frameworks won't prioritize. |
| 3 | **Context transfer too easy to build internally.** Teams build their own SQLite+MCP checkpoint (one Reddit user already did). | Medium | Make ModelBridge's integration breadth (10+ MCP servers, cross-tool sync) harder to replicate than a personal script. Track build-vs-buy mentions in support. |
| 4 | **Customers don't want another infrastructure dependency.** Every new tool adds security review, maintenance, breakage risk. | Medium | Local-first, zero-config install, single binary. Measure time-to-first-value in onboarding; target <10 minutes. |
| 5 | **Switching costs too high.** Existing workflows (CLAUDE.md, git log) are entrenched; migrating context history is painful. | Medium | Import tool: ingest existing CLAUDE.md/git log into ModelBridge format. Measure import success rate; target >80%. |
| 6 | **Cloud infrastructure margins unattractive.** Hosting context sync/storage for free users erodes margins; model API costs rise if hosted. | High | Keep inference off ModelBridge's books (customers pay their own providers). Gate cloud sync behind paid tiers. Unit economics: Pro LTV:CAC ≥3:1 before scaling free tier. |
| 7 | **Large providers introduce competing native capabilities.** Cursor, OpenCode, Ollama add built-in context persistence. | High | Same as #2. Build on top of, not against, providers; be protocol-agnostic (MCP) so any provider's clients can use ModelBridge. |
| 8 | **Enterprise security concerns block adoption.** Self-hosted/air-gapped requirements; SOC-2 demands; data residency. | Medium (enterprise only; low for wedge) | Publish threat model and SECURITY.md (already exist). One air-gapped pilot before enterprise sales hire. Don't lead with enterprise. |
| 9 | **Open-source commoditization.** A free OSS clone undercuts paid tiers; developers self-host everything. | Medium | Open-core model: core free, cloud sync/team sharing/SSO paid. Self-hosters are not the target paid segment anyway. |
| 10 | **Team runs out of cash before product-market fit.** Burn exceeds revenue; no capital to reach break-even. | Medium | Financial model (09): founder-operated burn ~$1,500–$5,500/month initially; break-even ~month 26–30 moderate. Keep burn low; raise only after 10 paying pilots. |

## Additional risk themes

**Market risks:** Agentic AI infra market is nascent (Kearney: mid-single-digit billions today); context transfer sub-market is unquantified. The market may not exist as a paid category at all.

**Product risks:** Verified capabilities exist in code (context/transfer.py, etc.) but commercial quality, reliability at scale, and cross-tool fidelity are untested. No customer has used ModelBridge in production.

**Competitive risks:** No direct competitor today, but indirect competitors (LangSmith $39/seat, Zep $125/mo, Mem0 $249/mo) already capture adjacent budget. LiteLLM's "never per token" enterprise pricing puts pressure on any usage-based model. Portkey's acquisition shows consolidation in the gateway layer.

**Execution risks:** Single founder/small team; developer distribution (GitHub/HN) is unproven for this team; enterprise sales motion not yet built.

## Risk monitoring dashboard (suggested)

- Monthly: paying pilot count, conversion rate, churn
- Quarterly: framework native context features launched, competitor pricing changes
- Per-release: time-to-first-value, import success rate, support tickets per 100 users
- Trigger: if 10 paying pilots not achieved within 6 months of wedge launch → revisit scope or NO-GO

## Sources

- Framework RFCs/issues: #33–#39 (claude-code #4908/#58737, AutoGen #7748, OpenAI Swarm #87, OpenAI agents-python #348, CAMEL-AI #1968, hermes-agent #17013)
- Custom-build evidence: #27 (Reddit r/cursor user built SQLite+MCP checkpoint CLI)
- Pricing pressure: #10 LiteLLM Enterprise, #15 Portkey acquisition
- MCP governance: #40–#43
- Product code: context/transfer.py, context/delivery.py, context/access.py (verified v1.0.0)

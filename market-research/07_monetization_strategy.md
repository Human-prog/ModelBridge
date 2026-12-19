# 07 Monetization Strategy — ModelBridge

**Prepared:** 2026-12-02 | **Status:** Complete | **Sources:** competitor pricing pages (#8–#14); market analysis (#1, #4); customer segments (04); value proposition (06)

## Monetization models evaluated

| Model | Revenue potential | Customer appeal | Infrastructure cost | Operational complexity | Scalability | Competitive pressure | Pros | Cons | Verdict for ModelBridge |
|---|---|---|---|---|---|---|---|---|---|
| Open-core | Medium | High (developers love free OSS) | Low (self-serve) | Low-medium | High | Medium (many OSS AI tools) | Adoption engine; community contributions; trust | Monetization cliff; free tier consumes support | **Adopt as foundation** |
| Hosted SaaS | Medium-high | Medium (convenience) | Medium (hosting, storage, context processing) | Medium | Medium-high | High (crowded observability/gateway SaaS) | Recurring revenue; easy billing | Margin pressure from model API costs; data privacy objections | **Secondary option** |
| Usage-based | High (scales with usage) | Low-medium (cost uncertainty disliked) | Variable (scales with usage) | High (metering needed) | High | High (API pricing race to bottom) | Aligns with value; enterprise-friendly | Unpredictable bills hurt conversion; metering complexity | **Not for v1** |
| Per-seat subscriptions | Medium-high | Predictable for buyers | Low-medium | Low | High | Medium (LangSmith, Zep per-seat anchors) | Simple; predictable MRR | Seat limits frustrate teams; under-monetizes power users | **Team tier** |
| Per-agent pricing | Low-medium | Low (agent count fluctuates) | Low | Low | Medium | Low (rarely used) | Aligns with multi-agent value | Confusing; discourages agent adoption | **Not recommended** |
| API-based pricing | Medium | Low (developers dislike metered context) | Medium | High | High | High | Usage-aligned | Commoditized; race to bottom | **Not recommended** |
| Enterprise licensing | High | High for enterprises | Low (self-hosted) | High (sales, security reviews) | Medium | Medium (incumbent platforms) | Large contracts; air-gap demand | Long sales cycles; high CAC | **Enterprise tier (later)** |
| Private cloud / self-hosted | High | High for security-conscious | Low (customer hosts) | High (support complexity) | Medium | Medium | Data residency; enterprise sales | Support burden; slower iterations | **Enterprise tier** |
| Hybrid pricing | High | High (flexible) | Medium | High | High | Medium | Captures multiple segments | Complexity; pricing page confusion | **Recommended overall** |

## Recommended monetization: Hybrid open-core

**Structure:** OSS core (free, local-first) + three paid tiers (Pro / Team / Enterprise). This matches the competitor evidence: LiteLLM OSS free forever + Enterprise capacity-based; LangSmith free developer tier + paid Plus/Team; Zep free tier + paid credits.

**Why hybrid open-core fits ModelBridge:**
- Local-first architecture means low cost to serve free users (their machine, their storage).
- Developers adopt OSS first (GitHub/HN distribution); conversion happens when they need cloud sync, team sharing, or enterprise deployment.
- Avoids hosted-infrastructure margin pressure that kills pure SaaS AI tools.
- Enterprise air-gap/self-host demand (Segment 5) is served by self-hosted enterprise licensing, not hosted SaaS.

## Revenue model by tier

| Tier | What's paid for | Pricing | Billing | Target segment |
|---|---|---|---|---|
| Free (OSS) | Local routing, context storage, basic MCP integrations, single-user snapshots | $0 | N/A | Individual developers (Segment 1) |
| Pro | Cloud sync across devices, higher limits, desktop auto-updates, priority support | $15–30/mo | Monthly/annual | Individual developers, indie builders (Segments 1–2) |
| Team | Shared project context, team workspaces, access controls, audit log | $99–299/mo | Per month, ~5 seats included | AI startups, dev teams (Segments 3–4) |
| Enterprise | Self-hosted/air-gapped, SSO/SCIM, agent+project permissions, MCP governance, SLA | Custom ($5K–25K+/mo annual) | Annual contract | Enterprise AI teams (Segment 5) |

## Revenue recognition

- Free tier: $0 (adoption channel, not revenue).
- Pro/Team: recurring subscription MRR.
- Enterprise: annual upfront or annualized monthly; recognized over contract term.
- Model API costs borne by customers through their own model providers (Ollama local = $0; OpenAI/Anthropic = customer pays provider directly). ModelBridge's direct costs: hosting (for Pro cloud sync), storage, context processing, auth, support, development. Not model inference.

## Monetization risks

1. **Free tier cannibalizes paid.** Mitigation: gate value metrics (cloud sync, team sharing, SSO) behind paid tiers; keep local-only core free.
2. **Open-source clones.** Mitigation: move fast, build community, brand trust; core value is network of integrations, not the code.
3. **Platform absorption (Claude Code/Cursor add context sharing).** Mitigation: differentiation via MCP routing depth, cross-tool breadth, permissions — features platforms won't prioritize.
4. **Low willingness to pay.** Mitigation: validate with 10 paying pilots before scaling (see 01 executive summary gate).

## Sources

- Pricing anchors: #8 LangSmith (Developer $0, Plus $39/seat), #9 LlamaParse, #10 LiteLLM (OSS free; Enterprise capacity-based), #11 Zep ($125/$375), #12 Mem0 ($19/$249), #13 Letta ($20/seat), #14 Helicone ($79/$799), #15 Portkey (acquired; Pro tier discontinued)
- Market context: #1 Menlo Ventures (77%/90% AI-native spend capture), #4 Kearney (>40% CAGR)

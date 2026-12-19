# 08 Pricing Analysis — ModelBridge

**Prepared:** 2026-12-02 | **Status:** Complete | **Sources:** competitor pricing pages (#8–#14 primary); customer validation (#24–#39); segments (04); monetization (07)

## Competitor pricing summary (official sources where available)

| Competitor | Tier | Price | Billing model | Notes |
|---|---|---|---|---|
| LangSmith | Developer | $0/seat + 5k traces/mo | Free + overage | Overages: 0.005 LSU/base trace |
| LangSmith | Plus | $39/seat/mo + 10k traces | Per seat | Per-seat SaaS |
| LangSmith | Enterprise | Custom | Custom | SSO, SOC-2, retention |
| LlamaParse | Pay-as-you-go | $0/mo | Free tier | 10k credits/mo |
| LlamaParse | Pro | $500/mo | Flat | 400k credits/mo |
| LlamaParse | Enterprise | Custom | Custom | |
| LiteLLM | Open Source | $0 | Free forever | Self-hosted |
| LiteLLM | Enterprise | Annual, sized to gateway capacity | Capacity-based | Never per token; SSO/SCIM; air-gap |
| Zep | Flex | $125/mo | Credits | 50K credits, 5 MCP seats |
| Zep | Flex Plus | $375/mo | Credits | 200K credits |
| Zep | Enterprise | Custom | Custom | |
| Mem0 | Free | $0 | BYOK after limits | 10K adds / 1K retrievals / 30 days |
| Mem0 | Pro | $249/mo | Flat | 500K adds/mo |
| Mem0 | Enterprise | Custom | Custom | |
| Letta | Free | $0 | 3 agents, 5 MiB | |
| Letta | Pro | $20/mo | Per seat | |
| Letta | Teams Pro | $20/seat/mo | Per seat | API: $0.10/active agent/mo + $0.00015/sec tool exec |
| Helicone | Hobby | $0 | Free | |
| Helicone | Kickstart | $79/mo | Flat | |
| Helicone | Team | $799/mo | Flat | 5 orgs, SOC-2 + HIPAA |
| Portkey | Pro | $49/mo | Discontinued | Acquired by Palo Alto Networks (Prisma AIRS) |

## Evaluation of previously considered ranges

**Pro ($15–30/month):** Realistic. Anchors: Letta Pro $20/mo, LangSmith Plus $39/seat, Mem0 Pro $249/mo (memory alone). A context-transfer Pro at $20/mo sits below memory tools despite arguably higher daily pain — defensible if it saves ≥1 hour/week of developer time.

**Team ($99–299/month):** Realistic but possibly conservative. Anchors: Helicone Team $799/mo (5 orgs), Zep Flex Plus $375/mo, LangSmith Enterprise custom. A Team tier at $149–299/mo for ~5 seats with shared context is below Helicone and Zep — defensible for an early product, with headroom to rise.

**Verdict:** Both ranges are realistic starting points, not to be auto-accepted. Test Pro at $20/mo and Team at $149/mo (5 seats) with design partners; adjust based on conversion.

## Recommended pricing structures

### 1. Developer / individual (Pro)
- **Price:** $20/month (annual: $200/year, 2 months free)
- **Includes:** Cloud sync across devices, 100 context snapshots/month, desktop app auto-updates, email support
- **Free tier:** Local-only, unlimited local storage, 20 snapshots/month, community support
- **Rationale:** Matches Letta Pro $20/mo anchor; below LangSmith Plus $39/seat; credit-card friendly

### 2. Team / business
- **Price:** $149/month (includes 5 seats; +$25/seat beyond 5)
- **Includes:** Shared project context, team workspaces, role-based access, audit log, priority support
- **Rationale:** Below Helicone Team $799/mo and Zep Flex Plus $375/mo; per-seat math ≈ $30/seat at 5 seats — consistent with Pro anchor

### 3. Enterprise
- **Price:** Custom, annual; sized to deployment capacity (LiteLLM model: never per token)
- **Indicative range:** $5,000–$25,000+/year
- **Includes:** Self-hosted/air-gapped deployment, SSO/SCIM, agent-specific and project-specific permissions, MCP governance, SLA, dedicated support
- **Rationale:** Enterprise buyers expect custom contracts; capacity-based avoids per-token pricing that competitors are moving away from

## Price testing plan

| Test | Hypothesis | Success metric |
|---|---|---|
| Pro at $20/mo with 10 design partners | Individual developers pay for context continuity | ≥5 convert to paid after 2-week trial |
| Team at $149/mo with 3 AI startups | Teams pay for shared context | ≥2 sign annual or 6-month commitment |
| Enterprise pilot at $10K/year self-hosted | Enterprises pay for air-gapped + governance | 1 LOI or paid pilot |

## Sources

- All pricing: official vendor pricing pages (#8–#14) — LangSmith, LlamaParse, LiteLLM, Zep, Mem0, Letta, Helicone; Portkey/Prisma AIRS (#15)
- Customer anchors: Reddit/HN willingness signals (#24–#32) — no explicit WTP, so pricing is hypothesis-led, not evidence-confirmed

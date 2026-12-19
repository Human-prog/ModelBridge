# 09 Financial Model — ModelBridge

**Prepared:** 2026-12-02 | **Status:** Complete | **Status label:** All projections are assumptions-driven scenarios, NOT actual financial performance | **Sources:** pricing anchors (#8–#14); segments (04); monetization (07); market analysis (#1, #4)

## Important caveat

This is an initial financial model built entirely from stated assumptions. ModelBridge has no paying customers, no revenue, and no operating history. All figures are illustrative scenarios used to test whether the business *could* work, not forecasts of what it *will* do. Actual results will differ.

## Cost structure (ModelBridge's direct costs)

ModelBridge is local-first: customers run routing and context storage on their own machines. ModelBridge does NOT pay for customers' model inference — customers pay their own model providers (Ollama local = $0; OpenAI/Anthropic APIs = customer pays provider directly).

**ModelBridge's direct expenses:**
- Cloud hosting (Pro cloud sync, Team workspaces, metadata): estimated $500–$2,000/month at early scale
- Database infrastructure (Postgres for metadata, context indexes): $200–$800/month
- Storage (context snapshots, encrypted): $100–$500/month
- Context processing (transformation, delivery): negligible (runs client-side)
- API requests (ModelBridge's own integrations, not customer model calls): $100–$300/month
- Observability: $100–$300/month
- Authentication (Auth0/Clerk-style): $200–$500/month
- Security (scans, audits, secrets management): $300–$1,000/month
- Support: $0–$2,000/month (founder-supported early; part-time later)
- Development: founder time (opportunity cost, not cash early); contractor $3,000–$8,000/month if hired
- Customer acquisition: $0–$1,000/month early (organic); scales later

**Early monthly cash burn (founder-operated, no hires):** ~$1,500–$5,500/month
**With 1 developer + part-time support:** ~$8,000–$15,000/month

**Expenses customers incur directly (not ModelBridge's):** model API inference costs, their own model provider subscriptions, their own infrastructure for self-hosted enterprise deployments.

## Revenue scenarios (3-year monthly cadence)

Assumptions (all stated):
- Pro: $20/month, 2% conversion from free users
- Team: $149/month, 5 seats avg
- Enterprise: $10,000/year avg (~$833/month)
- Churn: Pro 8%/month, Team 5%/month, Enterprise 2%/year
- CAC: Pro $50 (organic), Team $500, Enterprise $5,000
- Gross margin: 85% (low COGS due to local-first)

### Scenario A — Conservative
| Month | Free users | Pro subs | Team subs | Enterprise | MRR | ARR |
|---|---|---|---|---|---|---|
| 12 | 1,000 | 15 | 2 | 0 | $598 | $7,176 |
| 24 | 3,000 | 40 | 5 | 1 | $1,913 | $22,956 |
| 36 | 6,000 | 90 | 10 | 2 | $3,993 | $47,916 |

### Scenario B — Moderate
| Month | Free users | Pro subs | Team subs | Enterprise | MRR | ARR |
|---|---|---|---|---|---|---|
| 12 | 3,000 | 50 | 5 | 1 | $2,343 | $28,116 |
| 24 | 10,000 | 180 | 15 | 3 | $6,885 | $82,620 |
| 36 | 25,000 | 450 | 35 | 6 | $16,221 | $194,652 |

### Scenario C — Optimistic
| Month | Free users | Pro subs | Team subs | Enterprise | MRR | ARR |
|---|---|---|---|---|---|---|
| 12 | 8,000 | 150 | 12 | 2 | $5,154 | $61,848 |
| 24 | 30,000 | 600 | 40 | 5 | $17,880 | $214,560 |
| 36 | 75,000 | 1,500 | 80 | 8 | $42,232 | $506,784 |

All MRR/ARR figures are scenario outputs, not commitments.

## Unit economics (Moderate scenario assumptions)

| Metric | Assumption | Basis |
|---|---|---|
| Pro ARPU | $20/month | Pricing analysis 08 |
| Team ARPU | $149/month (5 seats) | Pricing analysis 08 |
| Enterprise ARPU | $833/month ($10K/year) | Pricing analysis 08 |
| Pro gross margin | 85% | Local-first; low COGS |
| Team gross margin | 85% | Same |
| Enterprise gross margin | 75% | Support + security review overhead |
| Pro CAC | $50 | Organic/GitHub/HN |
| Team CAC | $500 | Content + sales-assisted |
| Enterprise CAC | $5,000 | Enterprise sales cycle |
| Pro LTV | $20 / 0.08 churn = $250 | LTV = ARPU / churn |
| Team LTV | $149 / 0.05 = $2,980 | Same formula |
| Enterprise LTV | $833 / (0.02/12) ≈ $500,000 | Annual churn 2% |
| LTV:CAC (Pro) | 5:1 | Healthy |
| LTV:CAC (Team) | 6:1 | Healthy |
| LTV:CAC (Enterprise) | 100:1 | Healthy but CAC heavy |

## Break-even analysis

**Moderate scenario:**
- Monthly burn at month 12 (1 developer + support): ~$12,000/month
- MRR at month 12: ~$2,343 → not break-even
- Break-even MRR needed: ~$12,000/month → reached around month 26–30 in moderate scenario
- Conservative scenario: never reaches break-even in 36 months at these burn rates → either reduce burn or accept longer runway

**Runway implication:** At $12,000/month burn, 18 months of runway = $216,000 capital needed before break-even (moderate scenario), or more if conservative.

## Sensitivity

- Gross margin ±10%: changes break-even by ~2–3 months
- Churn +3 points (Pro 11%): breaks the Pro tier economics (LTV:CAC < 3:1)
- CAC 2x: extends break-even by ~4 months
- Enterprise conversion 0 vs 1-2 deals: materially changes ARR in moderate/optimistic

## What's missing (do not treat as actuals)

- No actual customer acquisition data
- No actual support cost per ticket
- No actual cloud cost per context snapshot
- No refund/churn history
- No payroll data (founder-operated assumption)

## Sources

- Pricing: #8–#14 (competitor official pricing pages)
- Market anchors: #1 Menlo Ventures (74%/32% agent adoption), #4 Kearney (>40% CAGR)
- Customer segments: document 04

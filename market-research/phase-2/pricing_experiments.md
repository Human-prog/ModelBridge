# Pricing Experiments — ModelBridge

**Prepared:** 2026-12-03
**Status:** Draft (not approved for execution; payment infrastructure not implemented)
**Goal:** Measure conversion and willingness-to-pay signals at three Pro price points plus a Team hypothesis. No payment infrastructure. No purchases. No subscriptions.

---

## Pricing hypotheses under test

| Plan | Price | Hypothesized features |
|------|-------|----------------------|
| Pro (individual) | $10/month | Local-first desktop app; cross-agent context transfer; project-state preservation; limited snapshots |
| Pro (individual) | $20/month | All of $10 + higher snapshot limits; cloud sync across devices; desktop auto-updates |
| Pro (individual) | $30/month | All of $20 + priority support; advanced MCP routing; increased model/provider coverage |
| Team | $149/month (5 seats) | Shared project context across team; MCP routing + integrations registry; team billing; admin controls |

These are hypotheses from market-research/08_pricing_analysis.md, not validated prices.

---

## Experiment design

### Experiment A — $10/month Pro
**Hypothesis:** $10/month is an impulse-buy price point for individual AI developers; high conversion from free OSS users.
**What to measure:**
- Sign-up rate from free users to $10/month.
- Time-to-conversion from first use to payment intent.
- Comparison to current spending (post-testing questionnaire Q1–Q3).
- Cancellation intent after first month (do not implement billing; ask retrospectively).

### Experiment B — $20/month Pro (anchor from Letta Pro)
**Hypothesis:** $20/month matches an existing paid anchor (Letta Pro) and will convert developers who already pay $20–$39/mo for adjacent tools.
**What to measure:**
- Conversion rate vs. $10 experiment (relative price sensitivity).
- Share of users who cite an existing $20/mo tool as a budget reference.
- Purchase-authority friction: personal card vs. reimbursement.

### Experiment C — $30/month Pro
**Hypothesis:** $30/month is the upper bound for individual developers without team budget.
**What to measure:**
- Drop-off vs. $20 experiment.
- Minimum feature set required to justify $30 (pricing validation questionnaire Q10).
- Whether $30 triggers "needs approval" behavior.

### Experiment D — Team hypothesis at $149/month (5 seats)
**Hypothesis:** AI startups already paying for agent-infrastructure tooling will consider $149/mo for 5 seats if shared project context + MCP routing are included.
**What to measure:**
- Team purchasing threshold (pricing validation questionnaire Q12 — validate against $300/mo no-CFO approval).
- Required Team-plan feature set (Q13).
- Decision-maker identification (CTO/engineering lead).

---

## How to measure conversion (no payment infrastructure)

Since payment infrastructure is not implemented, conversion is measured as **validated interest + behavioral commitment**, not actual transactions:

1. **Interest capture:** Participant states a price they'd consider (pricing validation questionnaire Q8–Q10). Record verbatim + number.
2. **Behavioral anchor:** Participant currently pays for a comparable tool (post-testing Q13). Record amount + tool.
3. **Commitment proxy:** Participant agrees to test again next week and to share current spending (post-testing Q17).
4. **WTP evidence:** Past spending on adjacent tools (Letta $20/mo, LangSmith $39/seat, etc.) is stronger evidence than stated intent.

Do not treat "would pay" statements as conversion. Report them as stated intent only.

---

## Success criteria (pre-registered, not to be changed mid-experiment)

| Metric | Threshold to proceed |
|--------|---------------------|
| Pro conversion interest at $20/mo | ≥3 of 10 design partners cite $20 as affordable vs. current spend |
| Team threshold validation | ≥2 AI startups confirm ≤$300/mo no-CFO approval (matches $149/mo hypothesis) |
| WTP evidence | ≥5 participants currently pay $20+/mo for adjacent agent tooling |

If thresholds are not met after the design-partner cohort, do not lower prices — reassess whether the wedge is worth paying for (gate: 10 paying pilots required before build-out).

---

## What is NOT included (binding constraints)

- No payment infrastructure implementation.
- No paid subscriptions or purchases.
- No public pricing page or checkout flow.
- No discounting or grandfathering promises.
- No enterprise sales outreach.

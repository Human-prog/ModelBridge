# Product Validation Framework — ModelBridge v1.0.0

**Prepared:** 2026-12-03
**Status:** Draft
**Scope:** Existing v1.0.0 implementation only. No source-code changes. No product expansion.
**Core distinction:** Automated technical tests (measurable, deterministic) vs. actual user validation (behavioral, requires real users).

---

## 1. Measurement categories

| # | Metric | Definition | Automated test? | User validation? |
|---|--------|-----------|-----------------|------------------|
| 1 | Context-transfer accuracy | Does the receiving agent correctly act on transferred context? | Yes (unit/integration) | Yes (post-testing questionnaire Q3, Q9) |
| 2 | Context completeness | % of relevant context transferred vs. lost | Yes (snapshot diff) | Yes (demo gap acknowledgment) |
| 3 | Transfer latency | Time from trigger to receipt of context | Yes (timed API calls) | Yes (demo observation) |
| 4 | Failed transfers | Count of transfers that errored or returned partial data | Yes (error logs) | Yes (post-testing Q12) |
| 5 | Recovery behavior | What happens after a failed transfer (retry, fallback, manual) | Yes (failure injection) | Yes (demo observation) |
| 6 | Project-state preservation | Saved state restored correctly after session break | Yes (restore test) | Yes (demo section 4) |
| 7 | Cross-agent compatibility | Transfer works across provider pairs | Yes (matrix test) | Yes (demo section 3) |
| 8 | Installation friction | Time and steps to install + first successful transfer | No | Yes (post-testing Q1–Q2) |
| 9 | User activation | User completes a transfer unassisted | No | Yes (post-testing Q2) |
| 10 | Repeat usage | User attempts a second transfer | No | Yes (post-testing Q17) |

---

## 2. Automated technical tests

Run against the existing v1.0.0 codebase. Do not modify source code.

### 2.1 Context-transfer accuracy
- Feed a known context object into context/transfer.py; verify the delivered payload matches the source within tolerance.
- Compare against context/access.py delivery verification.

### 2.2 Context completeness
- Snapshot a project state (files + recent commands + conversation history).
- Transfer to a second agent; diff received context vs. source.
- Report % of fields preserved, truncated, or dropped.

### 2.3 Transfer latency
- Instrument context/transfer.py and context/delivery.py calls.
- Measure end-to-end time for small, medium, large context payloads.
- Record p50/p95/p99 across 100 transfers.

### 2.4 Failed transfers
- Inject invalid agent IDs, missing context keys, disconnected providers.
- Verify error handling returns structured failures, not silent drops.
- Count failure modes from events/bus.py and orchestration/engine.py.

### 2.5 Recovery behavior
- Simulate transfer failure; observe whether the engine retries, falls back to local cache, or surfaces actionable error.
- Verify recovery does not duplicate or corrupt context.

### 2.6 Project-state preservation
- Save a project state via integrations/registry.py; restore after a simulated break.
- Verify restored state matches saved state (field-level diff).

### 2.7 Cross-agent compatibility
- Matrix test across the 3 verified providers (ollama, openai-compatible, github) × 16 models.
- Verify transfer succeeds across at least one cross-provider pair.

---

## 3. Actual user validation

Requires real participants. Cannot be automated. Distinct from #2.

### 3.1 Installation friction
- Recruit a participant; time them installing ModelBridge and completing the first transfer unassisted.
- Record steps, errors, time-to-first-transfer.

### 3.2 User activation
- Did the participant complete a transfer without researcher help?
- What did they need help with?

### 3.3 Repeat usage
- Invite the participant back one week later.
- Did they initiate a transfer on their own?

### 3.4 Behavioral evidence (not intent)
- Post-testing questionnaire Section 3: current spending, past purchases, time spent on workarounds.
- Compare self-reported time to observed demo time.

---

## 4. Evidence standards

| Claim type | Required evidence | Example |
|-----------|-------------------|---------|
| Technical performance | Automated test output + logs | "Transfer latency p95 = 840ms" |
| User behavior | Observed + questionnaire + verbatim | "3/5 testers completed a transfer unassisted" |
| Willingness to pay | Past spending + pricing questionnaire answers | "Tester pays $39/mo for LangSmith Plus" |
| Purchase intent | NOT accepted as evidence | Do not record "would pay" statements |

---

## 5. Reporting

- Separate automated results from user-validation results in every report.
- Report failures as prominently as successes.
- Do not extrapolate from n < 10 testers to a market conclusion.

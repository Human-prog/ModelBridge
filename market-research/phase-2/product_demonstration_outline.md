# Product Demonstration Outline — ModelBridge

**Prepared:** 2026-12-03
**Status:** Draft (internal; not approved for external use)
**Purpose:** Structured outline for demonstrating v1.0.0 to design partners. Honest about capabilities and gaps.

---

## Demo agenda (15 minutes)

### 0. Setup verification (2 min, off-camera)
- Confirm ModelBridge running with real backend (3 providers, 16 models).
- Confirm no mock data, no fabricated credentials.

### 1. The problem in 60 seconds (2 min)
- Show a context-loss scenario: Agent A has project state; switch to Agent B; Agent B starts blank.
- Relate to documented evidence (Reddit/HN/GitHub threads #24–#39).

### 2. Capture context (3 min)
- Start a session with Agent A on a sample project.
- Trigger a ModelBridge context snapshot.
- Show the captured context object in the dashboard (real data, no mocks).

### 3. Transfer context (4 min)
- Switch to Agent B on the same project.
- Initiate transfer from A to B.
- Show Agent B receiving transferred context.
- Note what transferred cleanly vs. required manual re-entry.

### 4. Cross-provider transfer (3 min)
- Repeat across a different provider pair (e.g., Ollama → OpenAI-compatible).
- Note fidelity loss or provider-specific limits honestly.

### 5. Project-state restoration (2 min)
- Save a project state; simulate a session break; restore.
- Show what is preserved and what is lost.

### 6. Honest gaps (1 min)
- State what v1.0.0 does NOT do: no cloud sync, no team sharing, no SSO, no payment infra.
- Ask the viewer what's missing for their workflow.

---

## Observer checklist (researcher fills in during demo)

| Observation | Yes / No / Notes |
|-------------|-----------------|
| Viewer completed first transfer unassisted | |
| Transfer accuracy observed | |
| Context completeness noted | |
| Transfer latency observed | |
| Any failed transfers | |
| Viewer's current workaround described | |
| Viewer's current paid tools listed | |
| Willingness-to-pay signal (verbatim) | |

---

## Post-demo follow-up (non-binding)
- Offer post-testing questionnaire.
- Do not promise features, pricing, or access.
- Do not collect contact info without consent.

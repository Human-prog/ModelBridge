# AI Startup Discovery Interview Script — ModelBridge

**Prepared:** 2026-12-03
**Status:** Draft (not approved for use; no outreach without approval)
**Target segment:** AI startups (Segment 3, 2–10 engineers)
**Interview length:** 30–40 minutes
**Goal:** Understand multi-agent context handoff, team spending, and purchasing authority BEFORE introducing ModelBridge. Avoid leading questions such as "Would you pay for this?"

---

## Ground rules for interviewer

1. **Workflow first.** Spend at least 20 minutes on current stack and context problems before ever mentioning ModelBridge.
2. **Talk to the decision-maker.** CTO or engineering lead (team budget up to ~$300/mo without CFO approval).
3. **No leading questions.** Investigate actual spending, workarounds, frequency, purchasing behavior — not intentions.
4. **Traceable notes.** Record verbatim quotes; tag with interview ID + source.
5. **No commitments offered.** Do not promise features, pricing, or access.

---

## Part 1: Team and stack (~10 min)

1. How many engineers on the team? What's your role?
2. What AI agent frameworks and tools are in production? (LangChain/CrewAI/AutoGen/LangGraph + Ollama/LiteLLM/etc.)
3. How many agents run in production? What do they do?
4. Walk me through how context moves between agents in a typical workflow.

## Part 2: Context handoff problems (~12 min)

5. Describe a recent production issue caused by context loss or handoff failure between agents.
6. How often do context handoffs fail? (Weekly? Daily? Per run?)
7. What's the cost when it fails? (Engineer hours, rework, token waste, latency, customer impact?)
8. What workarounds are in place? (Framework-native memory, custom orchestration glue, shared docs?)
9. Which workarounds work? Which don't? Why?
10. How much engineer time per week is spent on context onboarding / re-explaining state to agents?

## Part 3: Team spending and purchasing (~8 min)

11. What agent-infrastructure tools do you pay for? (LangSmith, Zep, Helicone, Mem0, etc.) How much per month/seat?
12. Who approves tool purchases? What's the threshold before CFO/legal involvement?
13. Have you evaluated any context-transfer or memory product? What did you buy / not buy and why?
14. What would make a context tool worth a team budget line item?

## Part 4: Closing (~5 min)

15. What's the biggest bottleneck in your multi-agent workflow today?
16. Would you be open to trying a context-transfer prototype if it integrated with your stack? (Do not collect contact info without consent; note interest level only.)

---

## Note-taking template (per interview)

| Field | Entry |
|-------|-------|
| Interview ID | e.g. STARTUP-001 |
| Date | |
| Segment | AI startup |
| Team size / role | |
| Frameworks/tools | |
| Agents in production | |
| Handoff failure frequency | |
| Cost per failure | |
| Workarounds tried | |
| Paid agent tools | |
| Purchasing threshold | |
| Willingness-to-pay signals | (verbatim) |
| Key quotes | |
| Next step | |

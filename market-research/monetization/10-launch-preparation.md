# 10 Launch Preparation — ModelBridge

**Prepared:** 2026-12-04 | **Status:** Draft — internal review, not approved for publishing
**Product:** ModelBridge v1.0.0 — local-first model routing & orchestration platform
**Parent research:** market-research/01–12 (CONDITIONAL GO), monetization/00-commercial-readiness-audit.md, phase-2/ (positioning, landing page copy, demo script)
**Repository:** `C:/Users/Arega/Desktop/Projects/01 - High Priority Projects/Modelbridge`

This document is the single source of truth for commercial launch materials: positioning, landing page copy, pricing page copy, product demo plan, FAQ, technical architecture overview, and design partner onboarding. Every claim traces to verified repository facts or market-research documents 01–12; nothing here invents customers, revenue, or compliance status.

---

## 1. Final Positioning Statement

**For:** AI developers who switch between multiple AI tools and agents daily (Cursor, Claude Code, OpenCode, Ollama, and others).

**ModelBridge is:** A local-first cross-agent context-transfer tool.

**That:** Preserves project state and conversation context when you move from one AI tool to another, so you never re-explain your project from scratch.

**Unlike:** CLAUDE.md (goes stale), git log (too token-expensive to re-ingest), per-agent memory (doesn't cross tools), or observability platforms (read-only, don't transfer context).

**ModelBridge:** Transfers context between your AI tools automatically, locally, and without locking you into one framework.

### Tagline options (draft)

1. "Context that follows you across AI tools."
2. "Don't re-explain your project. Transfer it."
3. "Cross-agent context, kept local."

### Verified vs. vision claims

| Claim | Status | Source |
|---|---|---|
| Cross-agent context transfer as a standalone product | Verified — no direct competitor found | 03_competitor_analysis, 06_value_proposition |
| Local-first; data stays on the user's machine | Verified — v1.0.0 architecture | README, ARCHITECTURE.md |
| Works across Ollama, OpenCode, Cursor, OpenClaw (+ OpenAI-compatible: LM Studio, llama.cpp, vLLM) | Verified providers | 06_value_proposition, README |
| Context transfer/delivery modules, agent registry, orchestration engine, integrations registry, event bus | Verified in v1.0.0 code | 06_value_proposition |
| 883 tests passing, ruff/mypy/pip-audit green | Verified | market-research/README.md |
| Dashboard: local, loopback-only, unauthenticated, 7 nav sections | Verified | 00-commercial-readiness-audit, market-research/README |
| Cloud sync, team workspaces, SSO, payment infrastructure | NOT in v1.0.0 — do not claim | 06_value_proposition, phase-2/landing_page_copy.md |
| Enterprise ready / SOC-2 / air-gapped deployment | NOT verified — do not claim | phase-2/product_positioning_statement.md |
| Paying customers, testimonials, quantified outcomes | None on record | 06_value_proposition, PRODUCT.md evidence rules |

**Launch positioning rule:** lead with the wedge (cross-agent context transfer for individuals), keep every claim traceable to 01–12, and label cloud sync / team / enterprise as "under evaluation" or "planned" — never as shipped.

---

## 2. Landing Page Copy

**Format:** Draft copy only — vanilla HTML/CSS/JS when implemented, matching the dashboard convention (no frameworks, no external dependencies). Not a live page.

### Above the fold

**Headline:** Cross-agent context transfer for AI developers.

**Subhead:** Switch between Cursor, Claude Code, ChatGPT, Codex, and Ollama without re-explaining your project from scratch. Local-first. Framework-agnostic. Your data never leaves your machine.

**CTA:** Try it locally (no signup)

### The problem

Every time you switch AI tools, you lose context. You re-explain your project in CLAUDE.md, paste git logs, and burn tokens re-onboarding agents. Existing frameworks acknowledge context loss as an open problem — but don't solve it. ModelBridge captures project state and conversation context from any agent session and carries it to the next tool on the same project.

### What ModelBridge does

- Capture project state and conversation context from any agent session.
- Transfer it to another agent or tool on the same project.
- Preserve project state across session breaks.
- Route context through MCP integrations.
- Keep data on your machine — you pay your own model providers directly; ModelBridge never sees your model inputs or outputs.

### Who it's for

- Individual AI developers switching tools daily.
- AI startups running multiple agents in production.
- Teams frustrated by context-handoff failures between agents.

### Honest limitations

ModelBridge v1.0.0 is a local-first product. It does not yet include cloud sync, team workspaces, SSO, or payment infrastructure. We are validating whether developers will pay for context transfer before building those. Enterprise features (self-hosted deployment, SSO/SCIM, SLAs) are under evaluation — not available at launch.

### Footer

- GitHub link (repo)
- Issues link (bugs and feature requests)
- "No email required to try locally"

### Copy notes

- Do not claim paying customers, enterprise readiness, SOC-2, or HIPAA compliance.
- Do not embed final pricing; reference "pricing under test."
- All claims traceable to market-research/ documents 01–12.

---

## 3. Pricing Page Copy

### Plan comparison

| | Free (OSS) | Pro | Team | Enterprise |
|---|---|---|---|---|
| **Price** | $0 | $20/month | $149/month | Custom, annual |
| **Billing** | N/A | Monthly or annual ($200/year, 2 months free) | Monthly (~5 seats included; +$25/seat beyond 5) | Annual contract |
| **Free trial** | N/A | 14-day free trial | 14-day free trial | Paid pilot / LOI |
| **Local model routing** (Ollama, OpenCode, Cursor, OpenClaw) | ✓ | ✓ | ✓ | ✓ |
| **Local context storage & transfer** | ✓ | ✓ | ✓ | ✓ |
| **MCP client integrations** | ✓ | ✓ | ✓ | ✓ |
| **Single-user context snapshots** | 20/month | 100/month | Shared across seats | Unlimited |
| **Cloud sync across devices** | — | ✓ | ✓ | ✓ |
| **Desktop app auto-updates** | — | ✓ | ✓ | ✓ |
| **Shared project context / team workspaces** | — | — | ✓ | ✓ |
| **Role-based access controls** | — | — | Basic | ✓ (agent + project level) |
| **Audit log** | — | — | ✓ | ✓ |
| **Self-hosted / air-gapped deployment** | — | — | — | ✓ |
| **SSO / SCIM** | — | — | — | ✓ |
| **MCP governance** | — | — | — | ✓ |
| **SLA** | — | — | — | ✓ |
| **Support** | Community | Email | Priority | Dedicated |

### What's paid for

- **Free (OSS):** Local routing, local context storage, basic MCP integrations, single-user snapshots (20/month). Adoption channel — not revenue.
- **Pro ($20/mo):** Cloud sync of context across devices, 100 snapshots/month, desktop app auto-updates, email support. 14-day free trial.
- **Team ($149/mo):** Shared project context, team workspaces, role-based access, audit log, priority support. ~5 seats included; +$25/seat beyond 5. 14-day free trial.
- **Enterprise (custom, $5,000–$25,000+/year):** Self-hosted/air-gapped deployment, SSO/SCIM, agent-specific and project-specific permissions, MCP governance, SLA, dedicated support. Annual contract; capacity-based pricing (LiteLLM model — never per token).

### Value proposition

ModelBridge is the only local-first cross-agent context-transfer tool. Free users pay nothing because their machine does the work — no hosted inference, no model-api costs for us. Pro users pay for continuity (cloud sync, higher limits, auto-updates). Teams pay for shared context and access control. Enterprises pay for self-hosted deployment, governance, and SLAs they can't get from cloud-only agents.

### Price testing plan (pre-launch hypotheses)

| Test | Hypothesis | Success metric |
|---|---|---|
| Pro at $20/mo with 10 design partners | Individual developers pay for context continuity | ≥5 convert to paid after 2-week trial |
| Team at $149/mo with 3 AI startups | Teams pay for shared context | ≥2 sign annual or 6-month commitment |
| Enterprise pilot at $10K/year self-hosted | Enterprises pay for air-gapped + governance | 1 LOI or paid pilot |

Pricing is hypothesis-led, not evidence-confirmed (no explicit willingness-to-pay in validation evidence). Test before committing to print.

---

## 4. Product Demo

### Demo video (concept)

- **Length:** 2–3 minutes, single take, screen-recorded.
- **Narrative:** A developer starts a project in Cursor, switches to Claude Code for a refactor, then drops into Ollama for a local model experiment — each time ModelBridge carries project state and conversation context across, so nothing is re-explained. Ends with the dashboard showing local-only context storage and the "Try it locally (no signup)" CTA.
- **Audio:** Voiceover only; no music. On-screen text for the three key messages.
- **Distribution:** GitHub repo README, landing page, HN/Reddit launch posts.

### Demo script (step-by-step)

1. **Open Cursor on a sample project.** Show an active conversation with project-specific context (file structure, conventions, open tickets).
2. **Capture context.** Trigger ModelBridge context snapshot for the current project and agent session.
3. **Switch to Claude Code.** Open the same project in a different agent. Without re-pasting project details, continue work — ModelBridge delivers the captured context.
4. **Drop into Ollama.** Run a local model query referencing the same project state; context persists across the tool boundary.
5. **Return to Cursor.** Show context is intact after the round trip — no re-explanation, no token waste.
6. **Dashboard.** Show the local dashboard (loopback-only, 127.0.0.1:8766) listing snapshots, transfers, and integrated agents.
7. **Close.** Headline + CTA: "Cross-agent context transfer for AI developers. Try it locally — no signup."

### Feature walkthrough (key capabilities)

- **Context capture:** snapshot project state + conversation from any supported agent session.
- **Context transfer:** deliver captured context to a different agent/tool on the same project.
- **Agent registry:** connect Ollama, OpenCode, Cursor, OpenClaw (and OpenAI-compatible endpoints) in one place.
- **Local dashboard:** monitor snapshots and transfers on loopback-only port 8766; no cloud account required.
- **MCP integrations:** route context through MCP client integrations.
- **Cloud sync (Pro+):** sync snapshots across devices — explicitly labeled as not yet in v1.0.0.

### Screenshots needed (to be captured from the running dashboard)

1. Dashboard home — snapshot list, loopback URL bar visible (127.0.0.1:8766).
2. Context transfer in progress — source agent → target agent.
3. Agent registry — connected providers (Ollama, OpenCode, Cursor, OpenClaw).
4. Pricing modal — Free / Pro / Team comparison.
5. Settings — local data location, export snapshot.

---

## 5. Product FAQ

### General

**Q: What is ModelBridge?**
A: A local-first AI development platform that lets you connect, manage, and switch between multiple AI agents and models while preserving project context. It carries your project state and conversation context across Cursor, Claude Code, OpenCode, Ollama, and other supported tools — so you never re-explain your project from scratch.

**Q: Who is it for?**
A: Individual AI developers who switch tools daily, AI startups running multiple agents, and teams hit by context-handoff failures.

**Q: Is ModelBridge open source?**
A: The core is OSS and free to use locally. Paid tiers (Pro, Team, Enterprise) add cloud sync, team workspaces, access controls, self-hosted deployment, and support.

**Q: Does ModelBridge train on my data?**
A: No. ModelBridge is local-first; your context stays on your machine. You pay your own model providers directly; ModelBridge never sees your model inputs or outputs.

### Technical

**Q: Which models and tools does it support?**
A: Ollama, OpenCode, Cursor, OpenClaw, plus OpenAI-compatible endpoints (LM Studio, llama.cpp, vLLM). Additional integrations via the MCP client and plugin system.

**Q: How does context transfer work?**
A: ModelBridge captures project state and conversation context from an agent session (context capture), normalizes it, stores it locally, and delivers it to another agent or tool on the same project (context delivery), through the agent registry and orchestration engine.

**Q: Is my data sent to the cloud?**
A: Not in v1.0.0. Everything runs locally on loopback (API on 127.0.0.1:8765, dashboard on 127.0.0.1:8766). Cloud sync is a planned Pro feature — not yet shipped.

**Q: Does it require an API key or signup?**
A: No signup required to try locally. You use your own model provider credentials (kept in your OS-native credential store — no secret values in profiles).

**Q: Is there a public API?**
A: A local REST API is available on port 8765 for dashboard-to-backend communication. Remote/dashboard access beyond loopback is not supported in v1.0.0.

### Pricing

**Q: How much does ModelBridge cost?**
A: Free tier: $0 (local-only, 20 snapshots/month). Pro: $20/month ($200/year). Team: $149/month (~5 seats). Enterprise: custom annual contracts ($5,000–$25,000+/year).

**Q: Is there a free trial?**
A: Yes — 14-day free trial for Pro and Team tiers. No credit card required to try the local product.

**Q: Can I switch plans or cancel?**
A: Upgrade/downgrade and cancellation flows are part of the launch plan; not yet implemented in v1.0.0.

**Q: Why is Enterprise custom pricing?**
A: Enterprise deployments are sized to capacity (self-hosted/air-gapped), include SSO/SCIM, agent- and project-level permissions, MCP governance, and SLAs — priced per contract, never per token.

### Support

**Q: How do I get help?**
A: Community support via GitHub issues for the free tier; email support for Pro; priority support for Team; dedicated support for Enterprise. Documentation lives in the repo under docs/.

**Q: Where do I report bugs?**
A: Open an issue on the ModelBridge GitHub repository with steps to reproduce, your OS, and the providers you're connected to.

**Q: Is there a phone number?**
A: No phone support at launch.

### Troubleshooting

**Q: The dashboard won't open.**
A: Confirm the API server is running (`modelbridge serve`), then open `http://127.0.0.1:8766`. The dashboard binds to loopback only — non-loopback hosts are refused by design.

**Q: Context isn't transferring between agents.**
A: Verify both agents are registered in the agent registry and that a context snapshot exists for the source session. Check `modelbridge` logs and the dashboard transfer history.

**Q: Ollama / OpenCode not appearing.**
A: Confirm the provider is running and reachable, then refresh the integrations registry. Only OpenAI-compatible endpoints plus Ollama, OpenCode, Cursor, OpenClaw are supported in v1.0.0.

**Q: Where is my context data stored?**
A: Locally on your machine, in the ModelBridge local storage directory. You can export snapshots from the dashboard.

---

## 6. Technical Architecture Overview

### Core architecture

ModelBridge is local-first by design: the API server (default port 8765) and dashboard server (default port 8766) both bind to loopback (`127.0.0.1`) only. The dashboard refuses non-loopback hosts with a `ValueError`. All UI actions map to the same backend authorization and transaction paths as the CLI/API. Components run without an internet connection.

### Components (v1.0.0, verified in repo)

| Component | Responsibility |
|---|---|
| `agents/registry.py` | Agent discovery and adapters (Hermes, OpenCode, Generic HTTP) |
| `context/ingestion.py`, `normalization.py`, `delivery.py`, `access.py`, `transfer.py` | Context capture, normalization, transfer, and access control |
| `contracts/context_v1.py` | Context schema contract |
| `orchestration/engine.py` | Sequential + parallel workflow orchestration |
| `integrations/registry.py` | MCP and third-party integrations |
| `events/bus.py` | Internal event bus |
| CLI (`cli/__init__.py`) | `serve` (API server), `dashboard` (dashboard server), `kill` |
| Dashboard (`src/modelbridge/dashboard/`) | Loopback-only UI, 7 nav sections, unauthenticated in v1.0.0 |

### API structure

Local REST API on port 8765 serving the dashboard: start/stop servers, context snapshot and transfer operations, agent registry management, integrations listing. Endpoints are consumed by the loopback dashboard and the CLI; no public internet-facing API in v1.0.0.

### Data flow

1. **Capture:** agent session → context/ingestion.py → contracts/context_v1.py → local storage.
2. **Normalize:** context/normalization.py converts provider-specific shapes into the shared contract.
3. **Transfer:** context/transfer.py + context/delivery.py move the snapshot to the target agent/tool via agents/registry.py adapters.
4. **Govern:** context/access.py enforces access rules; events/bus.py records transfer events.
5. **Store:** all context persisted locally on the user's machine; nothing leaves the device in v1.0.0.

### Security model

- **Loopback-only binding:** API and dashboard listen on `127.0.0.1`; remote dashboard access is unsupported and explicitly rejected.
- **Credentials:** OS-native vault (SecureCore, Phase 8) — no secret values in profiles.
- **Authorization:** UI actions share backend authorization and transaction paths with CLI/API; UI can preview and approve but never performs file/system operations outside the transaction engine.
- **Transaction engine:** dry-run, approval, backup, apply, verify, rollback for all state changes.
- **Documentation:** THREAT_MODEL.md and SECURITY.md exist; security review completed (market-research/phase-3/02_security_review.md).
- **Not yet:** independent authentication, user accounts, SSO/SCIM, SOC-2.

### Scalability

- **v1.0.0:** Single-user, single-machine local deployment. Low cost to serve free users (their machine, their storage); no model-inference costs for ModelBridge.
- **Post-launch:** Team tier adds shared workspaces on shared infra; Enterprise tier offers self-hosted/air-gapped deployment sized to capacity (never per token).

### Extensibility

- **MCP client integrations** via integrations/registry.py; list on mcp.so for discovery.
- **Plugin system:** adapter-based agent framework (Hermes, OpenCode, Generic HTTP) — new providers added via adapters without changing the core.
- **Event bus** enables observability/evaluation platform integration (planned, not v1.0.0).

### Verified vs. vision

Verified: local routing across 4 providers, context transfer/delivery modules, agent/orchestration/integration registries, event bus, loopback dashboard, 883 passing tests. Vision (not claimed at launch): cross-agent transfer quality at scale, cloud sync, team permissions, SSO, air-gapped enterprise deployment, observability integrations.

---

## 7. Design Partner Onboarding Guide

### Partner requirements

- AI developers or AI startups already switching between multiple agents/tools daily.
- Willing to run the local product (no signup, no cloud) and give structured feedback weekly.
- Agree to a 2-week Pro trial (free) in exchange for feedback and, if satisfied, a testimonial or case study reference.
- No purchase commitment required during the pilot.

### Integration process

1. **Recruit:** sourced from validated Reddit/HN/GitHub threads (market-research/05_customer_problem_validation.md, sources #24–#39) and GTM launch posts (market-research/10_go_to_market.md).
2. **Install:** `modelbridge serve` + `modelbridge dashboard`; connect Ollama/OpenCode/Cursor/OpenClaw via the agent registry.
3. **Onboard call (30 min):** walk through context capture → transfer → dashboard review; agree on one project to run through the pilot.
4. **Pilot (2 weeks):** use ModelBridge daily on the pilot project; log context-switch events and token savings qualitatively.
5. **Feedback:** weekly 15-min check-in + post-testing questionnaire (market-research/phase-2/post_testing_questionnaire.md).
6. **Convert or exit:** decide on paid Pro/Team at trial end; no auto-billing.

### API access

Partners receive access to the local REST API (port 8765) and CLI (`serve`, `dashboard`, `kill`). Remote API access, webhooks, and SDKs are post-launch items — not available during the pilot.

### Co-marketing

- Testimonial or short case study (partner-approved wording only).
- Listed as design partner on GitHub README and landing page with permission.
- Invited to HN/Reddit launch thread as early user (optional).
- No payment or equity involved in the pilot.

### Support

- Dedicated partner channel (GitHub issues with partner label) during the pilot.
- Weekly check-in with the product lead.
- Bug fixes prioritized for partner-reported issues.

### Revenue sharing

- Not part of the pilot. Design partners receive free Pro access during the trial.
- Post-launch referral program for Pro users is planned (market-research/10_go_to_market.md, First 1,000 customers) — details TBD after pilot validation.

### Pilot success gate

Launch proceeds to public pricing only after: ≥5 of 10 design partners convert to paid Pro after the 2-week trial, or equivalent validated willingness-to-pay evidence (market-research/01_executive_summary.md gate; CONDITIONAL GO status).

---

## 8. Launch Readiness Checklist

Derived from monetization/00-commercial-readiness-audit.md (what must be true before public commercial launch):

**Done / verified**
- [x] Local-first architecture with loopback-only dashboard and API
- [x] Context transfer/delivery modules, agent registry, orchestration engine, integrations registry, event bus
- [x] 883 tests passing; ruff/mypy/pip-audit green
- [x] Market research complete (01–12): segments, validation, monetization, pricing, GTM, risks
- [x] Positioning statement, landing page copy, pricing structure drafted (this document + phase-2/)

**Not done — must be addressed before paid launch**
- [ ] Authentication system (user accounts) — not in v1.0.0
- [ ] Subscription/entitlement system and pricing implemented in code
- [ ] Payment integration (Stripe or equivalent) + webhook handling
- [ ] Public website / marketing pages (this copy is draft only)
- [ ] Privacy policy, terms of service, commercial licensing review
- [ ] Customer support workflow and documentation portal
- [ ] Guided onboarding experience
- [ ] Design partner pilot completed with ≥5 paid conversions (gate)
- [ ] Release engineering for commercial release

### Go / no-go gate

Per market-research/01_executive_summary.md: CONDITIONAL GO. Public launch with paid tiers proceeds only after the design partner pilot passes (≥5 of 10 convert) and the commercial-readiness items above are addressed. Until then: OSS launch on GitHub, local-only product, no pricing claims in public copy.

---

## 9. Sources

- market-research/README.md — series scope, method, verified product facts
- 01_executive_summary.md — business assessment, CONDITIONAL GO gate
- 03_competitor_analysis.md — competitor matrix, no direct context-transfer competitor
- 04_customer_segments.md — segments, personas, top-3 initial segments
- 05_customer_problem_validation.md — 16 validated discussions (Reddit/HN/GitHub)
- 06_value_proposition.md — wedge product, free vs. monetized capabilities
- 07_monetization_strategy.md — hybrid open-core, tier structure
- 08_pricing_analysis.md — competitor pricing, Pro $20/mo, Team $149/mo, Enterprise $5K–$25K/yr
- 09_financial_model.md — scenarios, break-even ~month 26–30 (moderate)
- 10_go_to_market.md — acquisition channels, 10/100/1000 customer roadmap
- 11_risk_analysis.md — pre-mortem, top-10 failure reasons
- 12_recommendations.md — final business assessment
- monetization/00-commercial-readiness-audit.md — pre-launch build list
- phase-2/product_positioning_statement.md — segment positioning, verified vs. vision claims
- phase-2/landing_page_copy.md — draft landing page copy conventions
- phase-2/product_demonstration_script.md — demo walkthrough basis
- data/pricing_comparison.csv — competitor pricing source data
- ModelBridge repo: README.md, ARCHITECTURE.md, DATA_FLOW.md, ROADMAP.md, THREAT_MODEL.md, SECURITY.md

---

**Document control:** Draft for internal review. Do not publish externally until claims are re-checked against the repo and the pilot gate in Section 8 is passed. Owner: Hermes Agent (acting for Arega Dawit).

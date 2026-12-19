# ModelBridge — Frontend QA Report (Phase 2)

**Status:** COMPLETED (visual + functional QA of the dashboard overhaul baseline)
**Target:** `src/modelbridge/dashboard/__init__.py` (vanilla HTML/CSS/JS embedded in Python)
**Served at:** http://127.0.0.1:8766 (loopback-only), API at http://127.0.0.1:8765
**Baseline:** frontend overhaul is the baseline — no redesign undertaken in this phase
**Date:** 2026-12-03
**Method:** real browser (local Chrome profile) driving the live instance; every nav route clicked; CDP device emulation for viewports; console captured throughout

---

## Scope tested

**Pages / routes inspected (all 22 nav links clicked):**
overview, connections, workspaces, models, providers, platforms, integrations, agents, capabilities, workflows, context-packages, transfers, archives, transformations, activity, analytics, system-health, security, credentials, permissions, audit-logs, settings, api

**Themes tested:**
- Dark — Midnight (default, `data-theme="midnight"`)
- Dark — Ink (via settings theme select → body switches to `data-theme="ink"`)
- Light theme: NOT present (only two dark themes exist)

**Viewports tested (CDP device emulation):**
- Desktop 1200×800
- Tablet 768×1024
- Mobile 375×812

**Interactions tested:**
- Hash navigation (every sidebar link)
- Theme select (Dark — Midnight ↔ Dark — Ink)
- Theme toggle button (◐)
- Command palette (⌘ K / "Search or run command")
- Refresh controls (multiple "Refresh" buttons)
- Settings panels (General, API access, Credentials)
- API token form (input, Connect, Clear token — all present & enabled; no token entered)
- Switch preview / approve (Approve button correctly disabled)
- User menu, security & posture, close menu

**API behavior tested (via dashboard-injected port 8765):**
- /health, /api/status, /api/providers, /api/platforms, /api/diagnostics, /api/agents, /v1/models — all HTTP 200 (verified independently in Phase 1)
- Dashboard renders provider data (3 providers: ollama, openai-compatible, github; 16 models), platform data (opencode detected, openclaw), analytics (279 requests, 0 failures), audit (65 events)

---

## What works today

| Area | Finding |
|------|---------|
| Route navigation | 18 of 22 nav routes load their view and show real data |
| Console | **Zero JavaScript errors/warnings** across full route sweep + interactions + theme + viewport changes |
| Responsiveness | No horizontal overflow on desktop/tablet/mobile; main content scales 980→548→375 px |
| Themes | Dark Midnight (default) and Dark Ink both switch correctly via settings select |
| Security UI | Loopback indicator ("Loopback-only on 127.0.0.1:8765"); CSP connect-src limited to loopback; security page shows "Loopback only" |
| P0 guard | "Approve change" button is `disabled` until a preview is made — cannot approve a real switch without authorization |
| Data loading | Provider, model, platform, analytics, audit data load from the API (16 models, 3 providers, opencode platform) |
| Empty states | "No integrations/agents/workflows/… yet" rendered correctly for unset features |
| Settings forms | API token input, Connect, Clear token all present and enabled |

---

## Defects discovered

| ID | Page / component | Description | Reproduction | Severity | Recommended correction |
|----|------------------|-------------|--------------|----------|------------------------|
| MQ-001 | Navigation — `capabilities`, `system-health`, `credentials`, `audit-logs`, `api` | Clicking these sidebar links changes the hash but renders **no route-view section** (empty/broken page). `system-health` links to `#system-health` but the section id is `route-health` (ID mismatch); the others have no matching `route-*` section at all. | Click each link in the top-nav sidebar; observe the main area stays blank / previous route. | P2 | Add the missing `route-capabilities`, `route-system-health` (or retarget the link to `#health`), `route-credentials`, `route-audit-logs`, `route-api` sections, or remove/disable the dangling nav links. |
| MQ-002 | Themes | Only dark themes exist ("Dark — Ink", "Dark — Midnight"). The QA plan calls for both dark and light; no light theme is implemented. The theme toggle button (◐) did not change the theme on a single click (remained "midnight"). | Open Settings → theme select (only 2 dark options); click ◐ toggle. | P3 | Implement a light theme variant and/or make the ◐ toggle cycle themes consistently. |
| MQ-003 | Command palette (⌘ K) | Clicking the palette button makes the input visible, but the palette overlay/list did not visibly open; unconfirmed whether query results render. | Click "Search or run command…" button; type a query. | P3 | Verify the palette list renders on input and that the overlay is visible; clarify whether ⌘K opens input only or full overlay. |
| MQ-004 | Async routes | Several routes show "Loading …" (agents, context-packages, transfers, workflows, integrations, permissions, notifications, workspaces, archives, transformations) at first paint; most resolve to "No X yet". Not confirmed whether all loading states resolve or can stall. | Navigate to each route immediately after load. | P2 | Confirm each async fetch resolves to data or a clean empty state; add a timeout/fallback for stalled loads. |

**No P0 or P1 defects were found.** The "Approve change" disable guard (P0 security) works as intended.

---

## Defects fixed

MQ-001: 5 dangling nav routes now have dedicated route-view sections:
`route-capabilities`, `route-system-health` (ID mismatch fixed — `#system-health` link now matches section id), `route-credentials`, `route-audit-logs`, `route-api`. Each section shows real data loaded from existing API endpoints (agent capabilities, status/resources, provider API cards, content-free audit events, local API status). No route produces a blank page. Nav metadata (ROUTE_META), sidebar entries, command palette commands, hash navigation, active nav states, and `showRoute` viewKey were all updated consistently. All 22 nav routes now load.

---

## Outstanding issues

- MQ-002: No light theme; theme toggle behavior unclear. P3.
- MQ-003: Command palette list rendering unconfirmed. P3.
- MQ-004: Async loading-state resolution unconfirmed on 10 routes. P2.
- Provider credentials show "unknown"/not configured (e.g. ollama) — a backend/config gap, not a UI defect (see Phase 3).

---

## Overall QA assessment

The dashboard overhaul is **solid and functional**: clean navigation for the majority of routes, real data loading from the API, zero console errors, no layout overflow, correct security posture (loopback-only, CSP, approve-disabled guard), and proper empty states. The defects are concentrated in **navigation completeness** (5 dangling routes) and **theme/palette polish**, none of which are security or data-loss issues. The frontend is ready for Phase 3 backend capability work; the dangling nav routes (MQ-001) should be corrected before or alongside that work so the new backend capabilities have working UI surfaces.

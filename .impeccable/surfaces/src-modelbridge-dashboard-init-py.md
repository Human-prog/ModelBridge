---
version: 1
slug: "src-modelbridge-dashboard-init-py"
primary_target: "src/modelbridge/dashboard/__init__.py"
related_targets: []
---

Scope: the existing local dashboard served by ModelBridge. Mode: Operate.
Audience and task: a developer locally checks runtime health and inspects
providers, models, agents, activity, and security state. Content and proof:
live values from existing API routes, with explicit loading, empty, unavailable,
and unknown states. Constraints: retain all current routes and transaction
guards; keep the loopback-only boundary and offline operation; never fabricate
financial metrics or imply hosted authentication.

## Direction contract

THESIS: Make the real local system legible at a glance in the light, compact
workspace shown by the user's dashboard reference.
OWN-WORLD: Follow the reference's white work surface, restrained borders,
compact left navigation, small data labels, clear colored states, and dense
dashboard grid; preserve a visible dark outer frame and ModelBridge identity.
STORY: Confirm runtime status, then inspect current models/providers, recent
activity, and supported agent state. Actions continue to use existing API and
authorization paths.
FIRST VIEWPORT: Left navigation anchors a white overview canvas. A single
overview heading and current-state line lead into real status/registry figures,
followed by a usage/activity chart, provider/model distribution, and recent
activity; responsive layouts collapse into a readable single column.
FORM: First direction, pinned by the user's words, "copy the designs and
implement them all"; use the supplied dashboard screenshot as the approved
composition, translating its finance-specific sample data to ModelBridge.
seed: none (pinned).
FINISH: unreviewed and undocumented is unfinished; this build ends with the
finish review, the verdict, DESIGN.md, and every shipping raster carrying its
provenance

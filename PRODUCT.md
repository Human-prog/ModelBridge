# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Developers and operators connecting AI models, agents, tools, and applications
through a shared local runtime. This audience is inferred from the repository's
README and architecture; it has not been confirmed directly by the product
owner.

## Product Purpose

ModelBridge provides a local-first infrastructure layer for connected AI
systems. It centralizes model/provider connections, routing, permissions,
context handling, credential references, and audit metadata so applications
and agents can use a consistent local API. This summary is inferred from
repository documentation, not newly confirmed product requirements.

## Positioning

ModelBridge is the shared infrastructure between AI agents and the resources
they use, rather than a chatbot or a single agent. The local runtime and API
are the differentiating mechanism described in the repository README.

## Operating Context

The local dashboard is served alongside the backend and is loopback-only.
Provider and model availability can vary with the user's local installation.
The public marketing pages are static frontend pages.

## Capabilities and Constraints

- Preserve the local-first and loopback-only security boundary in the dashboard.
- Render current backend data and explicit unavailable/empty states; do not
  substitute invented usage, uptime, pricing, or financial metrics.
- The repository contains no contact or waitlist submission endpoint. Until a
  service is confirmed, those forms must not imply that a submission was saved.
- No public subscription pricing has been approved. The monetization strategy
  in the repository is a proposal, not verified pricing.
- Sign-in, registration, and checkout must not be presented as working flows
  unless backed by a verified service.

## Brand Commitments

The user supplied Figma screenshots as the visual reference for the landing,
waitlist, contact, pricing, and dashboard surfaces and asked that those designs
be copied. Keep the ModelBridge name. Translate finance-specific dashboard
content into truthful ModelBridge data rather than copying unrelated metrics.

## Evidence on Hand

- Repository product and architecture descriptions: `README.md`,
  `docs/architecture/ARCHITECTURE.md`, and `docs/ROADMAP.md`.
- The existing local dashboard and its backend-backed route content are in
  `src/modelbridge/dashboard/__init__.py`.
- No approved pricing, testimonials, contact destination, or waitlist service
  is documented.

## Product Principles

- Keep local operation and the loopback boundary explicit.
- Show only data the product can actually provide.
- Make security and approval states legible without implying unsupported
  guarantees.
- Treat provider availability and unknown capabilities honestly.


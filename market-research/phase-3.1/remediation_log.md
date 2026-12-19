ModelBridge Phase 3.1 — Remediation Log
========================================

Project: ModelBridge
Version: 0.6.0
Phase: Pre-Launch Remediation (Phase 3.1)
Date: 2026-12-03
Constraint: Nothing published, released, or tagged.

1. Task 1 — Version Source of Truth (COMPLETE)
---------------------------------------------
Source of truth: pyproject.toml and src/modelbridge/__init__.py both declare
`version = "0.6.0"`. `modelbridge --version` confirms `0.6.0`. CHANGELOG.md
ends at 0.6.0 (2026-10-16). No git tags exist. Marketing claims of v1.0.0 are
NOT reflected in any repository metadata and must not be assumed correct.

Deliverable: market-research/phase-3.1/versioning_decision.md (created)

2. Task 2 — README Correction (COMPLETE)
-----------------------------------------
Removed false claims about nonexistent files:
- Dockerfile / docker-compose.yml (Docker install section removed)
- install-ubuntu.sh / systemd service (Ubuntu section removed)
- modelbridge.bat / installer/* / create_shortcuts.bat / ModelBridge.url
  (Windows desktop section removed)

Install section now reads: source-only installation via pip.
Added Documentation section linking docs/ROADMAP.md, docs/PHASE_STATUS.md,
docs/architecture/*.md, docs/security/*.md, SECURITY.md,
docs/integrations/PROVIDER_ADAPTERS.md.
README now distinguishes Supported / Experimental / Planned functionality.

Deliverable: README.md (edited)

3. Task 3 — Community Documentation (COMPLETE)
-----------------------------------------------
Created CONTRIBUTING.md (contribution workflow, reporting bugs, code style).
Created CODE_OF_CONDUCT.md (contributor covenant, enforcement, contact).
SECURITY.md already existed (vulnerability reporting, security policy).

Deliverables: CONTRIBUTING.md, CODE_OF_CONDUCT.md (created); SECURITY.md (existing)

4. Task 4 — Third-Party Dependency Licensing (COMPLETE)
-------------------------------------------------------
Audited requirements.lock (69 pinned packages, all transitive dependencies).
Identified no GPL/AGPL/LGPL/copyleft dependencies. All licenses permissive
(MIT, BSD-3-Clause, Apache-2.0, PSF).

Deliverable: THIRD_PARTY_NOTICES.md (created)

5. Task 5 — Persistence Architecture Decision (COMPLETE, no implementation)
---------------------------------------------------------------------------
Compared SQLite vs existing in-memory vs JSONL event log. Recommended hybrid:
keep in-memory registries for runtime/API state (rebuilt from provider
discovery on each start), keep/extend JSON PersistenceStore for durable user
data (credentials, profiles, config). Defer SQLite implementation.

Deliverable: market-research/phase-3.1/persistence_decision.md (created)

6. Task 6 — Marketplace / Payment Safety Review (COMPLETE, no transactions)
----------------------------------------------------------------------------
Found real Stripe payment code in `src/modelbridge/plugins/marketplace/` but
the marketplace FastAPI app is NOT mounted in LocalAPIServer. Stripe gated
behind unset STRIPE_SECRET_KEY. No auth on marketplace endpoints. Hardcoded
dev JWT secret present. Test/prod config not separated.

Recommendation: keep marketplace/payment DISABLED for initial OSS release;
gate behind explicit opt-in flag; remove hardcoded secret; add auth; separate
test/prod config before any commercial use. No transactions initiated, no
payment credentials configured, no payment providers connected.

Deliverable: market-research/phase-3.1/marketplace_safety_review.md (created)

7. Task 7 — Regression Validation (COMPLETE)
---------------------------------------------
Ran full pytest suite (`python3 -m pytest -q --tb=short`).
Result: 1 failure, remaining passed/skipped.

Failure: tests/contract/test_context_package_contract.py::
test_no_raw_credential_values_transfer_automatically
Expected ValidationError when raw credential values transfer automatically;
test did NOT raise. This is a pre-existing credential-handling contract issue
unrelated to Phase 3.1 documentation changes.

Deliverable: market-research/phase-3.1/regression_results.md (created)

8. Release Readiness Assessment (CREATED)
------------------------------------------
See market-research/phase-3.1/release_readiness_assessment.md.

9. Files Modified / Created
-----------------------------
Created:   CONTRIBUTING.md, CODE_OF_CONDUCT.md, THIRD_PARTY_NOTICES.md
Created:   market-research/phase-3.1/versioning_decision.md
Created:   market-research/phase-3.1/persistence_decision.md
Created:   market-research/phase-3.1/marketplace_safety_review.md
Created:   market-research/phase-3.1/regression_results.md
Created:   market-research/phase-3.1/release_readiness_assessment.md
Edited:    README.md (removed false claims; added Documentation section)

10. Nothing Published
----------------------
No git tags pushed. No public release created. No PyPI upload.
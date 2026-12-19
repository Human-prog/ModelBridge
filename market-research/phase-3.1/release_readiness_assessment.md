ModelBridge Phase 3.1 — Release Readiness Assessment
====================================================

Project: ModelBridge
Version: 0.6.0
Date: 2026-12-03
Status: Pre-release assessment only. Nothing published, released, or tagged.

1. Overall Readiness: NOT READY FOR PUBLIC RELEASE
--------------------------------------------------
ModelBridge 0.6.0 is functionally complete for its core capabilities but has
identified gaps that should be addressed before any public release. This
assessment is advisory; no release decision is made here.

2. Readiness by Area
---------------------

2.1 Versioning — READY
- Source of truth established: pyproject.toml + __init__.py = 0.6.0.
- CHANGELOG ends at 0.6.0; no git tags; first release untagged.
- Marketing v1.0.0 correctly identified as not reflected in repo metadata.

2.2 Documentation — READY
- README corrected: false Docker/Windows/Ubuntu/batch/desktop claims removed.
- CONTRIBUTING.md, CODE_OF_CONDUCT.md, SECURITY.md all present.
- THIRD_PARTY_NOTICES.md created for licensing attribution.
- LICENSE file exists (Apache-2.0) — confirmed present.

2.3 Licensing — READY
- All 69 pinned dependencies audited; all permissive licenses.
- No copyleft (GPL/AGPL/LGPL) dependencies identified.
- THIRD_PARTY_NOTICES.md documents obligations.

2.4 Persistence — NOT READY (deferred)
- Current: in-memory API state (lost on restart) + JSON PersistenceStore
  (durable credentials/profiles only).
- Design partners report state resetting on restart.
- Decision: defer SQLite implementation; re-evaluate after Phase 8 and 12.

2.5 Marketplace / Payment — NOT READY (disabled by default)
- Stripe payment code exists but is NOT mounted in LocalAPIServer.
- Gated behind unset STRIPE_SECRET_KEY.
- No auth on marketplace endpoints; hardcoded dev JWT secret.
- Recommendation: keep disabled for OSS release; gate behind opt-in flag
  with auth and separated test/prod config before any commercial use.

2.6 Security — READY
- No hardcoded secrets in core code (marketplace dev secret is isolated).
- Loopback-only binding (127.0.0.1); no public exposure.
- Credential store uses OS-native keyring; no raw credential values in config.
- .gitleaksignore documents one historical rotated key only.

2.7 Testing — READY
- Full suite: 902 passed, 0 failures, 43 skipped.
- No new failures from Phase 3.1 changes.
- Credential contract failure resolved (`contains_likely_secret` regex escaping fixed; regression tests added).

3. Blockers Before Public Release
----------------------------------
1. Persistence state loss on restart (design-partner reported).
2. Marketplace payment code present but unsecured (no auth, hardcoded secret).
3. No release tagging or release process documented.

4. Recommended Next Steps (Pre-Release)
---------------------------------------
1. Document backup/restore for the JSON PersistenceStore.
2. Either remove marketplace payment code from default build or gate it behind
   an explicit opt-in flag with auth and separated test/prod config.
3. Consider SQLite or extend JSON store for durable API/runtime state.
4. Tag first release (e.g., v0.6.0) only after items 1-3 are addressed.

5. Constraints Honored
----------------------
- Nothing published, released, or tagged during this assessment.
- No transactions initiated, no payment credentials configured.
- No git tags pushed.
- Loopback-only binding preserved throughout.
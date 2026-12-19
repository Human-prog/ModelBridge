ModelBridge Phase 3.1 — Regression Results
==========================================

Project: ModelBridge
Version: 0.6.0
Date: 2026-12-03
Command: python3 -m pytest tests/unit tests/contract
Exit code: 0

1. Summary
----------
Total: 902 passed, 0 failed, 43 skipped.
All tests pass. No pre-existing failures remain.

2. Failure Detail
-----------------
None. The previously reported credential contract failure
(`test_no_raw_credential_values_transfer_automatically`) is resolved:
`contains_likely_secret` regex escaping fixed in
`src/modelbridge/security/redaction.py`; regression tests added in
`tests/security/test_redaction.py`.

3. Skipped Tests
----------------
43 tests skipped (pre-existing skips, not introduced by Phase 3.1).

4. Passed Tests
---------------
All 902 tests passed. No regressions from Phase 3.1 documentation changes.

5. Notes
--------
- Regression run executed while ModelBridge server was not running on
  ports 8765/8766.
- Loopback-only binding preserved; no network exposure during test run.
- All credential, API, CLI, persistence, and workflow tests pass.
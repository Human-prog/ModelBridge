# Resume bullets — ModelBridge (branch `modelbridge-maturity`)

Maturity work completed against the repository implementation; public claims corrected to match verified behavior.

- Built a local-first Python CLI and API for discovering, routing, and switching AI model connections across Ollama, OpenAI-compatible servers, OpenCode, and OpenClaw.
- Implemented transactional configuration changes with dry-run preview, approval, byte-level backups, minimal edits, verification, rollback, and redacted audit history.
- Added authenticated encrypted credential and profile storage with opaque references, associated data, tamper detection, key rotation, and unit tests for failure cases.
- Developed loopback-first local API and dashboard services with explicit opt-in for non-loopback exposure.

## Verification (this branch, not merged)

- `pytest tests` — 1160 passed, 44 skipped (skips: AEGISFORGE-X dependent encrypted-store tests)
- `ruff format --check .` — 290 files formatted, 20 would be reformatted (pre-existing, untouched)
- `mypy` — 172 errors in 17 files (pre-existing, untouched)
- `pip-audit` — not installed; dependency-vulnerability check skipped
- `tests/unit/test_loopback_default.py` (new) — pytest passed; `ruff check` and `ruff format --check` clean. Verifies default API bind is loopback `127.0.0.1:8765` and non-loopback requires explicit `--allow-remote`.
- `installer/install.bat` — `.url`/`.lnk` shortcut contradiction fixed: installer now calls `create_shortcuts.bat`; README and deployment docs describe only the mechanism that works.
- README/security docs — loopback-first binding, remote-binding opt-in, encrypted credential/profile stores, optional crypto deps, OS vault fallback, and unit-tested vs live-verified distinctions corrected; CI badge and workflow link added (`.github/workflows/ci.yml` confirmed valid; badge kept).

Branch: `modelbridge-maturity` (created from default branch; not merged, not published).

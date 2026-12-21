# Resume bullets — ModelBridge (combined branch `main`)

Maturity work completed against the repository implementation; public claims corrected to match verified behavior.

- Built a local-first Python CLI and API for discovering, routing, and switching AI model connections across Ollama, OpenAI-compatible servers, OpenCode, and OpenClaw.
- Implemented transactional configuration changes with dry-run preview, approval, byte-level backups, minimal edits, verification, rollback, and redacted audit history.
- Added authenticated encrypted credential and profile storage with opaque references, associated data, tamper detection, key rotation, and unit tests for failure cases.
- Developed loopback-first local API and dashboard services with explicit opt-in for non-loopback exposure.

## Verification (on `main`)

- `pytest -o addopts='' -q --disable-warnings` — 1273 passed, 62 skipped in 421.76s (skips: AEGISFORGE-X dependent encrypted-store tests)
- `ruff check .` — all checks passed
- `ruff format --check .` — 355 files already formatted
- `mypy` — no issues in 210 source files
- `pip-audit` — passed via pre-commit hook
- `cargo build --workspace --locked` / `cargo test --workspace --locked --no-fail-fast` — passed (all Rust workspace test binaries green)
- `tests/unit/test_loopback_default.py` (new) — pytest passed; `ruff check` and `ruff format --check` clean. Verifies default API bind is loopback `127.0.0.1:8765` and non-loopback requires explicit `--allow-remote`.
- `installer/install.bat` — `.url`/`.lnk` shortcut contradiction fixed: installer now calls `create_shortcuts.bat`; README and deployment docs describe only the mechanism that works.
- README/security docs — loopback-first binding, remote-binding opt-in, encrypted credential/profile stores, optional crypto deps, OS vault fallback, and unit-tested vs live-verified distinctions corrected; CI badge and workflow link added (`.github/workflows/ci.yml` confirmed valid; badge kept).

Branch: `main` (combined; Python application + Rust workspace). Current verification above; branch-specific notes retained.

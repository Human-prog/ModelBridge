# Integration tests

Integration tests verify ModelBridge against real components: a live local
Ollama server, an installed OpenCode/OpenClaw configuration, real filesystem
transactions. They are separate from unit and contract tests because they
depend on the environment.

## Policy

- Integration tests must be explicitly opt-in or skip themselves cleanly when
  their external dependency is unavailable (no silent passes).
- Mocked HTTP responses belong in `tests/unit/`; anything in this directory
  exercises a real process, socket or file.
- CI runs only the tests that need no external services. Real integrations are
  run locally and their results recorded in `docs/STATUS.md`.

Phase 0 ships one integration test, `test_cli_entrypoint.py`, which runs the
installed package as a real subprocess. Provider/platform integration tests
arrive with Phase 1 (Ollama -> OpenCode).

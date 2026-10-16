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
  run locally and their results recorded in `docs/PHASE_STATUS.md`.

Phase 1 shipped `test_cli_entrypoint.py`, which runs the installed package as a
real subprocess. Phase 2 added `test_ollama_live.py` (a real Ollama server) and
`test_opencode_live.py` (the real `opencode` binary plus Ollama, completing a
full switch transaction against a temporary `OPENCODE_CONFIG_DIR` - the user's
global configuration is never touched). Phase 3 added `test_profiles_live.py`:
two real models switched through saved profiles with live verification, a
byte-identical restore through the transaction engine, stale/active matching
after hand edits, and a corrupted backup that fails safely. Phase 4 added
`test_registry_live.py`: an incremental, idempotent refresh against the real
Ollama server with verbatim facts, preserved `UNKNOWN` capabilities and a
persisted, reopened registry. Phase 5 added
`test_openai_compatible_live.py`: real-socket fixture servers for the
OpenAI-compatible adapter (happy path, auth-required, wrong base URL,
non-OpenAI body), a probe for a real local server on the common ports
(Ollama's documented `/v1` layer answers on the development machine), and a
full switch through the real OpenCode binary asserting the endpoint is written
verbatim. All of these skip with an explicit reason when their dependency is
missing.

OpenCode live checks use `opencode models --standalone`, which starts a
private server that reads exactly the configuration directory under test:
without it the command talks to any running background service and can read a
different (or stale) configuration - observed 2026-10-16, see decision 0006.

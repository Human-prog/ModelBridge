# Testing ModelBridge

## Running the suite

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"

.venv\Scripts\python.exe -m ruff check .        # lint
.venv\Scripts\python.exe -m ruff format --check # formatting
.venv\Scripts\python.exe -m mypy                # strict type check
.venv\Scripts\python.exe -m pytest -q           # tests
.venv\Scripts\python.exe -m pytest --cov=modelbridge --cov-report=term-missing
.venv\Scripts\python.exe -m pip_audit           # dependency audit
```

## Layout

| Directory | Purpose |
| --- | --- |
| `tests/unit/` | Logic with fakes/injected transports: registries, compatibility engine, adapters (MockTransport / fake command runner), transaction engine, CLI, paths |
| `tests/contract/` | Schema guarantees: validation, serialization round-trips, secret rejection, version enforcement |
| `tests/security/` | Security behaviour: redaction patterns, audit-log redaction at write time, no-secrets-in-serialization |
| `tests/integration/` | Real subprocesses/sockets/files; skip cleanly when a dependency is absent |
| `tests/fixtures/` | Builders for valid contract objects (`factories.py`) and configurable adapter doubles (`fake_adapters.py`) |

## Frameworks and style

- **pytest** only; no custom test runners.
- Tests verify behaviour, never "module imports".
- Contract tests assert *rejection* cases as carefully as acceptance cases.
- Mocks are explicit: HTTP interactions are mocked with deterministic payloads;
  a mocked test may never be described as a real integration.
- Every bug fix adds a regression test; failing tests are never deleted to get
  a green run, and security checks are never weakened to pass CI.

## Real vs mocked

- CI runs unit, contract, security and self-contained integration tests.
- Real integrations (a live Ollama server, an installed OpenCode/OpenClaw
  configuration) run locally and explicitly; their results are recorded in
  `docs/PHASE_STATUS.md` with commands and observed output.
- Paid cloud APIs are never required for CI.

## Live integration tests

`tests/integration/` exercises real components:

| Test | Needs | Notes |
| --- | --- | --- |
| `test_cli_entrypoint.py` | nothing | Runs the installed package as a real subprocess (also runs in CI) |
| `test_ollama_live.py` | a running local Ollama | Skips with an explicit reason when unreachable |
| `test_opencode_live.py` | Ollama + installed `opencode` | Full switch transaction against a temporary `OPENCODE_CONFIG_DIR`; the user's global OpenCode configuration is never read or written |
| `test_profiles_live.py` | Ollama + installed `opencode` | Profile persistence across re-opens, two profile switches, byte-identical restore, corrupted-backup safety (Phase 3) |
| `test_registry_live.py` | a running local Ollama | Incremental idempotent refresh, persisted reopened document, outage path against a real connection refusal (Phase 4) |
| `test_openai_compatible_live.py` | nothing (self-contained servers) | Real-socket fixture servers for the OpenAI-compatible adapter; probes the common local ports for a real server (Ollama's `/v1` layer answers on the development machine); a full switch through the real `opencode` binary when installed (Phase 5) |

Run them explicitly with:

```powershell
.venv\Scripts\python.exe -m pytest tests/integration -v
```

A skipped live test is reported and never counts as evidence; live results are
recorded with commands and observed output in `docs/PHASE_STATUS.md`.

## Coverage

Coverage is reported (`--cov=modelbridge`) as a signal, not a target. Missing
coverage in `src/` must be explainable; CLI display paths and defensive
branches may legitimately remain uncovered in early phases.

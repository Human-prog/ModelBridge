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
| `tests/unit/` | Logic with fakes/mocks: registries, compatibility engine, redaction, paths, CLI |
| `tests/contract/` | Schema guarantees: validation, serialization round-trips, secret rejection, version enforcement |
| `tests/security/` | Security behaviour: redaction patterns, no-secrets-in-serialization |
| `tests/integration/` | Real subprocesses/sockets/files; skip cleanly when a dependency is absent |
| `tests/fixtures/` | Builders for valid contract objects (`factories.py`) |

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
  `docs/STATUS.md` with commands and observed output.
- Paid cloud APIs are never required for CI.

## Coverage

Coverage is reported (`--cov=modelbridge`) as a signal, not a target. Missing
coverage in `src/` must be explainable; CLI display paths and defensive
branches may legitimately remain uncovered in early phases.

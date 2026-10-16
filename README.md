# ModelBridge

Local-first model provider connection and switching for AI development tools.

ModelBridge exists to remove one specific kind of friction: when you switch
between AI models, providers, hosting methods or development platforms, you
should not have to hand-edit configuration files, re-map model identifiers, or
re-enter endpoint settings every time. Instead: discover what is available,
see whether a combination is actually supported (and what its limits are),
preview the exact change, approve it, and let ModelBridge apply, verify and -
if anything fails - roll it back.

## Current state: Phase 1 (Ollama → OpenCode) - complete locally, awaiting review

The first vertical slice switches models for real: it discovers local Ollama
models, previews and applies a minimal change to the OpenCode configuration
with a backup, verifies the result through `opencode models`
(`live_connection` depth) and appends a redacted audit record. Evidence with
exact commands is in [`docs/STATUS.md`](docs/STATUS.md).

| Capability | State |
| --- | --- |
| Installable Python package + CLI | Working (`modelbridge status`) |
| Versioned contracts (provider, platform, profile, operation, compatibility) | Defined, schema v1, tested |
| Adapter protocols + registries | Defined, tested |
| Compatibility engine (rule-based, pure) | Implemented, unit-tested |
| Ollama provider adapter (health, listing, per-model detail) | Working, verified live |
| OpenCode platform adapter (detect/plan/apply/verify/restore) | Working, verified live |
| Transactional `switch` (dry-run, approval, backup, verify, rollback, audit) | Working, verified live |
| Secret redaction + redacted audit log | Implemented, security-tested |
| Named profiles, operation history, rollback command | **Not implemented - Phase 2** |
| Credential vault (SecureCore) | **Not implemented - Phase 5** |
| Desktop UI, GitHub integration | **Not implemented - later phases** |

The authoritative, evidence-based status is in [`docs/STATUS.md`](docs/STATUS.md).

## Requirements

- Python 3.11 or later
- Ollama installed and running locally (for `--provider ollama`)
- OpenCode installed (for `--platform opencode`)
- No cloud account, API key, or GitHub login is required for any current or
  planned local workflow (Ollama → OpenCode).

## Install (development)

```powershell
git clone <repository-url>
cd modelbridge
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

## Use

```powershell
modelbridge --version
modelbridge status
modelbridge providers inspect ollama
modelbridge models list --provider ollama
modelbridge platforms inspect opencode
modelbridge compatibility check --provider ollama --model qwen2.5-coder:7b --platform opencode
modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform opencode --dry-run
modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform opencode
```

`switch` is a transaction: it previews the exact change, asks for approval,
backs the original file up under the data directory
(`%LOCALAPPDATA%\modelbridge` on Windows), applies the smallest possible
change, verifies the result through the platform itself, rolls back on
failure and appends a redacted audit record. The OpenCode file is rewritten as
strict JSON - comments and formatting are not preserved, and every preview
says so. Commands that are not implemented are not listed in `--help`, and
there are no hidden stubs.

## Quality gates

```powershell
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m mypy
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m pip_audit
```

CI (`.github/workflows/`) runs the same checks on Python 3.11-3.13 with pinned
actions, plus dependency auditing and secret scanning.

## Repository map

| Path | Contents |
| --- | --- |
| `src/modelbridge/contracts/` | Versioned schemas shared by core and adapters |
| `src/modelbridge/core/` | Registries, compatibility engine, transaction engine, error hierarchy |
| `src/modelbridge/providers/`, `platforms/` | Adapter protocols + the Ollama and OpenCode adapters |
| `src/modelbridge/security/` | Redaction + audit log; SecureCore/CodeShield/KernelGuard later |
| `docs/` | Architecture, phases, status, threat model, policies |
| `tests/` | unit / contract / integration / security |

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) - system design and extension points
- [`docs/PHASES.md`](docs/PHASES.md) - the phased plan and acceptance criteria
- [`docs/STATUS.md`](docs/STATUS.md) - verified state of every capability
- [`docs/PROVIDER_ADAPTERS.md`](docs/PROVIDER_ADAPTERS.md) - registered provider adapters and their endpoints
- [`docs/PLATFORM_ADAPTERS.md`](docs/PLATFORM_ADAPTERS.md) - registered platform adapters and their configuration semantics
- [`docs/COMPATIBILITY_MATRIX.md`](docs/COMPATIBILITY_MATRIX.md) - evaluated provider/model/platform combinations
- [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md) - assets, threats, mitigations
- [`docs/CONFIGURATION_CHANGE_POLICY.md`](docs/CONFIGURATION_CHANGE_POLICY.md) - how configuration is changed safely
- [`docs/SECURITY.md`](docs/SECURITY.md) - credential and cryptography policy
- [`docs/TESTING.md`](docs/TESTING.md) - how to run and reason about the tests

## Safety promises

- Configuration changes are transactions: preview, approval, backup, minimal
  edit, validation, verification, rollback, redacted audit.
- Credentials live in OS-native secure storage (Phase 5) and are referenced by
  ID; profiles, logs and results never contain secret values.
- Unknown and unsupported are different answers, and both are reported
  honestly. A written config file is not a verified connection.
- No arbitrary command execution, no silent model substitution, no implicit
  model downloads.

## License

Not yet selected - an owner decision that must be made before any public
release.

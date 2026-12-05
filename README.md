# ModelBridge

Local-first model connection, routing and switching for AI development tools.

ModelBridge exists to remove one specific kind of friction: when you switch
between AI models, providers, hosting methods or development platforms, you
should not have to hand-edit configuration files, re-map model identifiers, or
re-enter endpoint settings every time. Instead: discover what is available,
see whether a combination is actually supported (and what its limits are),
preview the exact change, approve it, and let ModelBridge apply, verify and -
if anything fails - roll it back. The roadmap extends this into task routing
and a unified local API for connected applications.

## Current state: all 20 phases plus MB-2, MB-3 (version 0.6.0)

This is version 0.6.0. The 20-phase roadmap plus the MB-2 (encrypted profile
store) and MB-3 (profile sync) extensions are implemented and tested. The
current state covers:

- Real APIs (`modelbridge serve`): loopback-first local server on 8765 and a
  dashboard on 8766, both served from real sockets (not stubs); CORS allows the
  same-host dashboard origin only; non-loopback binds require `--allow-remote`
  / `MODELBRIDGE_ALLOW_REMOTE=1`.
- Real deployment: source installation only. Install from source using the
  development instructions below; run `modelbridge serve` directly. There is no
  Docker deployment file, no Ubuntu systemd service, and no Ubuntu installation
  script in this release. Windows: `installer/install.bat` creates the venv,
  installs the package editable, and runs `installer/create_shortcuts.bat` plus
  `installer/create_shortcuts.ps1`, which create real `.lnk` shortcuts on the
  Desktop and Start Menu (PowerShell/WScript.Shell) and remove any legacy `.url`
  shortcuts; `modelbridge.bat` is the batch launcher behind those shortcuts.
  `uninstaller/uninstall.bat` removes them.
- Real security: loopback-first (`127.0.0.1`) by default; non-loopback binds
  require `--allow-remote` (`allow_remote=0` blocks `0.0.0.0`). `EncryptedCredentialStore` (AES-256-GCM + AAD `b"modelbridge:credential"`) and `EncryptedProfileStore` (`MBENC1:` + AAD `b"profile-store"`) are unit-tested in `tests/unit/test_encrypted_credential_store.py` and `tests/unit/test_encrypted_profiles.py`; both suites skip when the optional `crypto` extra / AEGISFORGE-X module is not installed (12 and 11 tests skipped in this environment). `ProfileSync` (envelope format v1, AAD with platform label, last-write-wins) is unit-tested in `tests/unit/test_profile_sync.py` — also skipped without the optional crypto extra (9 tests skipped in this environment). `test_apple_adapter.py` (18 tests) passes off macOS: `ApplePlatformAdapter` reports `not_installed` and `verify_connection` reports `verified=False` without Keychain. `ModelBridgeCrypto` uses typed intermediates; `rotate_key` takes `(bytes, bytes)` pairs; sync AAD is `b"modelbridge-profile-sync-v1"`. These security results are unit-tested with fakes and doubles, not live-verified against a real OS keychain or vault.
- Apple adapter (`ApplePlatformAdapter`): detects `not_installed` honestly
  on non-Darwin; `verify_connection` reports `verified=False` off macOS; docs
  updated so Apple and Workflow rows say "Works (unit)" rather than "Works
  live"; `test_apple_adapter.py` (18 tests) covers subprocess and Keychain
  doubles.
- Persistence and registry: `Migration` uses typed `Callable` functions and
  `Migration` instances; registry errors (`ModelRegistryError`) are never
  silently reset; `/api/status` reports real adapter and registry state.

For verified, command-level evidence see [`docs/PHASE_STATUS.md`](docs/PHASE_STATUS.md).

ModelBridge switches models for real: it discovers local Ollama models and
generic OpenAI-compatible servers (LM Studio, llama.cpp, vLLM, ...) into a
durable registry, stores named connection profiles, previews and applies
minimal changes to the OpenCode and OpenClaw configurations with a backup,
verifies results through each platform's own CLI (`live_connection` depth),
records a redacted audit history, detects configurations that no longer match
any saved profile, restores recorded backups byte-for-byte after verifying
their SHA-256, and keeps discovered model knowledge across refreshes (stale
entries are marked, never deleted; unknown capabilities stay unknown).
OpenAI-compatible endpoints follow a loopback-first policy: only loopback
addresses work without credentials, remote endpoints are refused until a
credential reference is configured. OpenClaw switches go through the
platform's documented `config patch` validated write when available (with an
atomic ModelBridge fallback when it cannot run), never write credentials, and
are verified keyless against a real installation. Evidence with exact
commands is in [`docs/PHASE_STATUS.md`](docs/PHASE_STATUS.md).

| Capability | State |
| --- | --- |
| Installable Python package + CLI | Working (`modelbridge status`) |
| Versioned contracts (provider, platform, profile, operation, compatibility) | Defined, schema v1, tested |
| Adapter protocols + registries | Defined, tested |
| Compatibility engine (rule-based, pure) | Implemented, unit-tested |
| Ollama provider adapter (health, listing, per-model detail) | Working, verified live |
| OpenAI-compatible provider adapter (loopback-first, capability-honest) | Working, verified live (Phase 5; Ollama `/v1` layer + real-socket fixtures) |
| OpenCode platform adapter (detect/plan/apply/verify/restore) | Working, verified live |
| OpenClaw platform adapter (documented `config patch` validated write, keyless local switching, atomic fallback) | Working, verified live (Phase 6; real CLI switch + automated live suite, isolated state) |
| Transactional `switch` (dry-run, approval, backup, verify, rollback, audit) | Working, verified live |
| Secret redaction + redacted audit log | Implemented, security-tested |
| Named profiles, `switch --profile`, active-profile detection, history, rollback | Working, verified live (Phase 3) |
| Durable model discovery registry (`models refresh` / `stored` / `show`) | Working, verified live (Phase 4) |
| Routing engine, unified local API (`serve`, `dashboard`) | Works | Real sockets on 8765/8766; `serve` blocks until Ctrl+C; CORS allows same-host dashboard; `--allow-remote`/`MODELBRIDGE_ALLOW_REMOTE` required for non-loopback; 4 CLI tests; 14 (+ new) API tests; 12 dashboard tests |
| Credential vault (SecureCore / MB-1) | Works (unit) | 12 encrypted-credential tests + adapter tests; rotation stores rotated ciphertext; secret guard prevents storing raw secrets; typed intermediates; AEGISFORGE-X optional |
| Secure profile storage (MB-2) | Works (unit) | `EncryptedProfileStore` (`MBENC1:`); 11 tests |
| Cross-platform profile sync (MB-3) | Works (unit) | `ProfileSync` (v1 envelope, last-write-wins); 9 tests |
| Dashboard | Works (unit) | Inline HTML; no external dependencies; works through remote hostname via `window.location.hostname` |
| Apple platform adapter | Works (unit) | 18 new tests (`test_apple_adapter.py`); honest `not_installed` on non-Darwin |
| Workflow automation | Works (unit) | Tests exist; docs updated to "Works (unit)" |

The authoritative, evidence-based status is in
[`docs/PHASE_STATUS.md`](docs/PHASE_STATUS.md); the plan is in
[`docs/ROADMAP.md`](docs/ROADMAP.md).

## Requirements

- Python 3.11 or later
- Ollama installed and running locally (for `--provider ollama`)
- An OpenAI-compatible local server such as LM Studio, llama.cpp or vLLM
  (for `--provider openai-compatible`, endpoint overridable)
- OpenCode installed (for `--platform opencode`)
- OpenClaw installed (for `--platform openclaw`; JSON5 configuration, written
  through its documented `config patch` command when available)
- No cloud account, API key, or GitHub login is required for any current or
  planned local workflow (Ollama or a local OpenAI-compatible server →
  OpenCode or OpenClaw).

## Install (development)

ModelBridge is distributed as an installable Python package. A Windows
desktop installer (`installer/install.bat`) is included that creates the
venv, installs the package editable, and adds Desktop/Start Menu shortcuts.
No Docker image, no Ubuntu systemd service in this release. Install from
source and run the `modelbridge` CLI directly.

```powershell
git clone <repository-url>
cd modelbridge
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

On Linux/macOS:

```bash
git clone <repository-url>
cd modelbridge
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Verify the install:

```bash
modelbridge --version
modelbridge status
```

The `modelbridge` command is the CLI entry point declared in `pyproject.toml`
under `[project.scripts]`. The Windows installer also creates a `modelbridge.bat`
batch launcher behind the Desktop/Start Menu shortcuts; use `modelbridge`
directly from any terminal.

### Example commands

```powershell
modelbridge --version
modelbridge status
modelbridge providers inspect ollama
modelbridge models list --provider ollama
modelbridge platforms inspect opencode
modelbridge compatibility check --provider ollama --model qwen2.5-coder:7b --platform opencode
modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform opencode --dry-run
modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform opencode
modelbridge profile seed --provider ollama --platform opencode
modelbridge profile list
modelbridge profile active --platform opencode
modelbridge switch --profile ollama/qwen2.5-coder:7b
modelbridge history
modelbridge rollback --list
modelbridge rollback --backup <backup-id>
modelbridge models refresh
modelbridge models stored
modelbridge models show qwen2.5-coder:7b --provider ollama
modelbridge providers inspect openai-compatible
modelbridge models list --provider openai-compatible --endpoint http://127.0.0.1:11434/v1
modelbridge models refresh --provider openai-compatible --endpoint http://127.0.0.1:11434/v1
modelbridge compatibility check --provider openai-compatible --model qwen2.5-coder:7b --platform opencode --endpoint http://127.0.0.1:11434/v1
modelbridge switch --provider openai-compatible --model qwen2.5-coder:7b --platform opencode --endpoint http://127.0.0.1:11434/v1 --dry-run
modelbridge platforms list
modelbridge platforms inspect openclaw
modelbridge compatibility check --provider ollama --model qwen2.5-coder:7b --platform openclaw
modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform openclaw --dry-run
modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform openclaw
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
modelbridge profile seed --provider ollama --platform opencode
modelbridge profile list
modelbridge profile active --platform opencode
modelbridge switch --profile ollama/qwen2.5-coder:7b
modelbridge history
modelbridge rollback --list
modelbridge rollback --backup <backup-id>
modelbridge models refresh
modelbridge models stored
modelbridge models show qwen2.5-coder:7b --provider ollama
modelbridge providers inspect openai-compatible
modelbridge models list --provider openai-compatible --endpoint http://127.0.0.1:11434/v1
modelbridge models refresh --provider openai-compatible --endpoint http://127.0.0.1:11434/v1
modelbridge compatibility check --provider openai-compatible --model qwen2.5-coder:7b --platform opencode --endpoint http://127.0.0.1:11434/v1
modelbridge switch --provider openai-compatible --model qwen2.5-coder:7b --platform opencode --endpoint http://127.0.0.1:11434/v1 --dry-run
modelbridge platforms list
modelbridge platforms inspect openclaw
modelbridge compatibility check --provider ollama --model qwen2.5-coder:7b --platform openclaw
modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform openclaw --dry-run
modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform openclaw
```

`switch` is a transaction: it previews the exact change, asks for approval,
backs the original file up under the data directory
(`%LOCALAPPDATA%\modelbridge` on Windows), applies the smallest possible
change, verifies the result through the platform itself, rolls back on
failure and appends a redacted audit record. `rollback` runs the same pipeline
for restoring a recorded backup: it verifies the backup's SHA-256, takes a
safety backup of the state being replaced, restores, re-validates and records
the result. The OpenCode file is rewritten as strict JSON - comments and
formatting are not preserved, and every preview says so. Commands that are not
implemented are not listed in `--help`, and there are no hidden stubs.

## Quality gates

```powershell
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m mypy
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m pip_audit
```

CI (`.github/workflows/`) runs the same checks on Python 3.11-3.13 with pinned
actions, plus dependency auditing and secret scanning. See the workflow:
`.github/workflows/ci.yml` (no status badge, since this repo has no remote CI runs yet).

## Repository map

| Path | Contents |
| --- | --- |
| `src/modelbridge/contracts/` | Versioned schemas shared by core and adapters |
| `src/modelbridge/core/` | Registries, compatibility engine, transaction engine, profile store, model registry, error hierarchy |
| `src/modelbridge/providers/`, `platforms/` | Adapter protocols + the Ollama and OpenAI-compatible provider adapters and the OpenCode platform adapter |
| `src/modelbridge/security/` | Redaction + audit log; credential vault (Phase 8) and posture checks (Phase 15) later |
| `docs/` | Roadmap, phase status, architecture, security, integrations, decisions |
| `tests/` | unit / contract / integration / security |

## Documentation

- [`docs/ROADMAP.md`](docs/ROADMAP.md) - the 20-phase plan and acceptance criteria
- [`docs/PHASE_STATUS.md`](docs/PHASE_STATUS.md) - verified state of every capability
- [`docs/architecture/ARCHITECTURE.md`](docs/architecture/ARCHITECTURE.md) - system design and extension points
- [`docs/architecture/DATA_FLOW.md`](docs/architecture/DATA_FLOW.md) - what data moves where
- [`docs/security/THREAT_MODEL.md`](docs/security/THREAT_MODEL.md) - assets, threats, mitigations
- [`docs/security/CONFIGURATION_CHANGE_POLICY.md`](docs/security/CONFIGURATION_CHANGE_POLICY.md) - how configuration is changed safely
- [`SECURITY.md`](SECURITY.md) - credential, cryptography and reporting policy
- [`docs/integrations/PROVIDER_ADAPTERS.md`](docs/integrations/PROVIDER_ADAPTERS.md) - registered provider adapters and their endpoints
- [`docs/integrations/PLATFORM_ADAPTERS.md`](docs/integrations/PLATFORM_ADAPTERS.md) - registered platform adapters and their configuration semantics
- [`docs/integrations/COMPATIBILITY_MATRIX.md`](docs/integrations/COMPATIBILITY_MATRIX.md) - evaluated provider/model/platform combinations
- [`docs/TESTING.md`](docs/TESTING.md) - how to run and reason about the tests
- [`CHANGELOG.md`](CHANGELOG.md) - release history

## Safety promises

- Configuration changes are transactions: preview, approval, backup, minimal
  edit, validation, verification, rollback, redacted audit.
- Credentials live in OS-native secure storage (Phase 8) and are referenced by
  ID; profiles, logs and results never contain secret values.
- Unknown and unsupported are different answers, and both are reported
  honestly. A written config file is not a verified connection.
- No arbitrary command execution, no silent model substitution, no implicit
  model downloads.

## License

[Apache-2.0](https://opensource.org/licenses/Apache-2.0)

## Documentation

- [`docs/ROADMAP.md`](docs/ROADMAP.md) - the 20-phase plan and acceptance criteria
- [`docs/PHASE_STATUS.md`](docs/PHASE_STATUS.md) - verified state of every capability
- [`docs/architecture/ARCHITECTURE.md`](docs/architecture/ARCHITECTURE.md) - system design and extension points
- [`docs/architecture/DATA_FLOW.md`](docs/architecture/DATA_FLOW.md) - what data moves where
- [`docs/security/THREAT_MODEL.md`](docs/security/THREAT_MODEL.md) - assets, threats, mitigations
- [`docs/security/CONFIGURATION_CHANGE_POLICY.md`](docs/security/CONFIGURATION_CHANGE_POLICY.md) - how configuration is changed safely
- [`SECURITY.md`](SECURITY.md) - credential, cryptography and reporting policy
- [`docs/integrations/PROVIDER_ADAPTERS.md`](docs/integrations/PROVIDER_ADAPTERS.md) - registered provider adapters and their endpoints
- [`docs/integrations/PLATFORM_ADAPTERS.md`](docs/integrations/PLATFORM_ADAPTERS.md) - registered platform adapters and their configuration semantics
- [`docs/integrations/COMPATIBILITY_MATRIX.md`](docs/integrations/COMPATIBILITY_MATRIX.md) - evaluated provider/model/platform combinations
- [`docs/TESTING.md`](docs/TESTING.md) - how to run and reason about the tests
- [`CHANGELOG.md`](CHANGELOG.md) - release history


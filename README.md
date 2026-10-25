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
- Real Docker/Ubuntu deployment: `Dockerfile` runs `CMD ["serve"]`; `docker-compose.yml`
  binds loopback by default; `deploy/modelbridge.service` starts the server; the
  `install-ubuntu.sh` script verifies the health endpoint.
- Real Windows desktop packaging: `modelbridge.bat` launches the CLI; `serve`
  with no arguments starts the API and dashboard; `create_shortcuts.bat` / the
  PowerShell version create real `.lnk` files (Desktop + Start Menu); the
  legacy `.url` shortcuts (which pointed at `.bat` files and could not launch
  anything) are removed.
- Real security: loopback-first (`127.0.0.1`) by default, non-loopback binds
  require `--allow-remote`; `EncryptedCredentialStore` (AES-256-GCM + AAD
  `b"modelbridge:credential"`) and `EncryptedProfileStore` (`MBENC1:` + AAD
  `b"profile-store"`) pass 12 and 11 unit tests against the installed
  `crypto` extra; `ProfileSync` (envelope format v1, AAD with platform label,
  last-write-wins) passes 9 unit tests; `ModelBridgeCrypto` uses typed
  intermediates; `rotate_key` takes `(bytes, bytes)` pairs; sync AAD is
  `b"modelbridge-profile-sync-v1"`.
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

```powershell
git clone <repository-url>
cd modelbridge
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

## Install (Windows desktop application)

To install ModelBridge as a desktop application accessible from Windows Start Menu search:

```powershell
# Clone and install
git clone <repository-url>
cd modelbridge

# Run the installer
.\installer\install.bat

# Or manually create shortcuts
.\installer\create_shortcuts.bat
```

After installation, you can launch ModelBridge from:
- **Desktop**: Double-click `ModelBridge.url`
- **Start Menu**: `Start > All Programs > ModelBridge > ModelBridge.url`
- **Taskbar**: Right-click the desktop shortcut → "Pin to taskbar"
- **Windows Search**: Type "ModelBridge" in the Windows search bar
- **Command line**: `modelbridge --help` or `modelbridge.bat --help`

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
actions, plus dependency auditing and secret scanning.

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

Not yet selected - an owner decision that must be made before any public
release.

## Install (Docker)

Run ModelBridge as a Docker container:

```bash
# Clone the repository
git clone <repository-url>
cd modelbridge

# Build and run with Docker Compose
docker compose up -d

# Or build and run with plain Docker
docker build -t modelbridge:0.6.0 .
docker run -d \
  --name modelbridge \
  -p 8765:8765 \
  -p 8766:8766 \
  -v modelbridge-config:/app/config \
  -v modelbridge-data:/app/data \
  -v modelbridge-cache:/app/cache \
  modelbridge:0.6.0
```

Access the API at `http://localhost:8765` and the dashboard at `http://localhost:8766`.

Stop with:
```bash
docker compose down
```

## Install (Ubuntu Server)

Install ModelBridge as a systemd service on Ubuntu 22.04+:

```bash
# Clone the repository
git clone <repository-url>
cd modelbridge

# Run the installer (requires sudo)
sudo bash install-ubuntu.sh
```

The installer will:
1. Install Python 3.12 and build dependencies
2. Create the `modelbridge` system user
3. Install ModelBridge to `/opt/modelbridge`
4. Create systemd service at `/etc/systemd/system/modelbridge.service`
5. Start and enable the service

Manage the service with:
```bash
sudo systemctl status modelbridge
sudo systemctl start modelbridge
sudo systemctl stop modelbridge
sudo systemctl restart modelbridge
journalctl -u modelbridge -f  # View logs
```

Run ModelBridge commands as the `modelbridge` user:
```bash
sudo -u modelbridge /opt/modelbridge/.venv/bin/modelbridge status
sudo -u modelbridge /opt/modelbridge/.venv/bin/modelbridge providers list
sudo -u modelbridge /opt/modelbridge/.venv/bin/modelbridge route explain "code generation"
```

Web API: `http://localhost:8765`  
Dashboard: `http://localhost:8766`  
Config: `/etc/modelbridge`  
Data: `/var/lib/modelbridge`  
Cache: `/var/cache/modelbridge`

Example usage:
```bash
sudo -u modelbridge /opt/modelbridge/.venv/bin/modelbridge status
sudo -u modelbridge /opt/modelbridge/.venv/bin/modelbridge providers list
sudo -u modelbridge /opt/modelbridge/.venv/bin/modelbridge route explain "code generation"
```

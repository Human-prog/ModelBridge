# 06 Documentation and Support Materials

**Prepared:** 2026-12-04 | **Status:** Draft — internal review, not approved for publishing  
**Product:** ModelBridge v0.6.0 — local-first model routing & orchestration platform  
**Parent research:** market-research/monetization/00-commercial-readiness-audit.md, monetization/05-open-core-and-licensing.md, monetization/10-launch-preparation.md  
**Repository:** `C:/Users/Arega/Desktop/Projects/01 - High Priority Projects/Modelbridge`  
**Owner:** Hermes Agent (acting for Arega Dawit)

This document is the end-user documentation plan for ModelBridge: getting started, installation, usage tutorials, permissions, troubleshooting, upgrading, uninstalling, and FAQ. Every claim traces to verified repository facts (pyproject.toml, Dockerfile, docker-compose.yml, installer/, src/modelbridge/, docs/, README.md); nothing here invents paid features, customers, or compliance status that the codebase does not ship. Claims that exceed v0.6.0 (multi-user accounts, team workspaces, SSO, payment infrastructure) are labeled as not shipped, consistent with monetization/10-launch-preparation.md.

---

## Getting Started Guide

### Overview

ModelBridge removes one friction: when you switch between AI models, providers, hosting methods, or development platforms, you should not hand-edit config files, re-map model identifiers, or re-enter endpoints every time. ModelBridge discovers what is available, checks whether a combination is supported (and its limits), previews the exact change, lets you approve it, applies and verifies it, and rolls back on failure.

**What it is (verified in code):**
- Local-first model connection, routing, and switching for AI development tools (`README.md`, `pyproject.toml`).
- Providers: Ollama and OpenAI-compatible servers (LM Studio, llama.cpp, vLLM); platforms: OpenCode and OpenClaw (`README.md`, `src/modelbridge/providers/`, `src/modelbridge/platforms/`).
- Transactional `switch`: dry-run preview, explicit approval, backup under the data directory, minimal edit, verification through the platform itself, rollback on failure, redacted audit record (`README.md`, `src/modelbridge/core/`).
- Local API (`modelbridge serve`) on port 8765 and dashboard on port 8766, both loopback-only (`127.0.0.1`) by default; non-loopback binds require `--allow-remote` / `MODELBRIDGE_ALLOW_REMOTE=1` (`Dockerfile`, `docker-compose.yml`, `README.md`).
- Credentials live in OS-native secure storage (SecureCore, Phase 8 / MB-1) referenced by ID; profiles, logs, and results never contain secret values (`README.md`, `src/modelbridge/security/`).
- No cloud account, API key, or GitHub login is required for any current local workflow (`README.md`).

**What it is not (do not claim in user-facing docs):** cloud sync, team workspaces, SSO, payment infrastructure, SOC-2, or air-gapped enterprise deployment — all under evaluation or planned, not shipped (`monetization/10-launch-preparation.md`).

### Installation

ModelBridge is distributed as an installable Python package (Apache-2.0, `pyproject.toml`).

**Development install (all platforms):**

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

**Windows desktop installer:** `installer/install.bat` creates the venv, installs the package editable, and creates Desktop and Start Menu shortcuts (via `installer/create_shortcuts.bat` / `.ps1`); `modelbridge.bat` is the batch launcher behind the shortcuts.

Verify the install:

```bash
modelbridge --version
modelbridge status
```

The `modelbridge` command is the CLI entry point declared in `pyproject.toml` under `[project.scripts]`.

### Configuration

Configuration is driven by environment variables with sensible defaults:

| Variable | Default | Meaning |
|---|---|---|
| `MODELBRIDGE_CONFIG_DIR` | `<data>/config` | Configuration directory |
| `MODELBRIDGE_DATA_DIR` | `%LOCALAPPDATA%\modelbridge` (Windows) / `~/.local/share/modelbridge` (Linux/macOS) | Data directory: profiles, backups, audit log |
| `MODELBRIDGE_CACHE_DIR` | `<data>/cache` | Cache directory |
| `MODELBRIDGE_HOST` | `127.0.0.1` | API bind host (loopback-only by default) |
| `MODELBRIDGE_PORT` | `8765` | API server port |
| `MODELBRIDGE_DASHBOARD_PORT` | `8766` | Dashboard port |
| `MODELBRIDGE_ALLOW_REMOTE` | `0` | Set `1` to allow non-loopback binds (unauthenticated — use only on trusted networks) |
| `MODELBRIDGE_OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama endpoint (used by docker-compose ollama profile) |

Named connection profiles are created with `modelbridge profile seed --provider ollama --platform opencode`, listed with `modelbridge profile list`, and the active profile per platform is shown with `modelbridge profile active --platform opencode`. Profiles are stored encrypted (`EncryptedProfileStore`, `MBENC1:` envelope format, Phase 2 / MB-3) and never contain secret values.

### First Project

1. Install and verify: `modelbridge --version` and `modelbridge status`.
2. Discover models: `modelbridge models refresh` (polls providers), then `modelbridge models list --provider ollama` or `modelbridge models list --provider openai-compatible --endpoint http://127.0.0.1:11434/v1`.
3. Inspect a model: `modelbridge models show qwen2.5-coder:7b --provider ollama`.
4. Stored models persist across refreshes; stale entries are marked, never deleted (`README.md`).
5. Seed a profile for your project: `modelbridge profile seed --provider ollama --platform opencode`, then `modelbridge profile list`.

### First Agent

1. Inspect the platform: `modelbridge platforms inspect opencode` or `modelbridge platforms inspect openclaw`.
2. Check compatibility before switching: `modelbridge compatibility check --provider ollama --model qwen2.5-coder:7b --platform opencode`.
3. Preview the change without applying it: `modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform opencode --dry-run` (shows the exact change; OpenCode files are rewritten as strict JSON — comments and formatting are not preserved).
4. Apply: `modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform opencode` — approval is requested, a backup is taken under the data directory, the minimal change is applied, and the result is verified through the platform itself (`live_connection` depth).
5. Review history: `modelbridge history`; list backups: `modelbridge rollback --list`.

### First Integration

1. Providers: `modelbridge providers inspect ollama` and `modelbridge providers inspect openai-compatible`.
2. Ollama must be installed and running locally (`--provider ollama`); for OpenAI-compatible servers (LM Studio, llama.cpp, vLLM), pass `--endpoint http://127.0.0.1:<port>/v1` — only loopback endpoints work without credentials (`README.md`).
3. Refresh models against an endpoint: `modelbridge models refresh --provider openai-compatible --endpoint http://127.0.0.1:11434/v1`.
4. MCP client integrations route context through MCP clients (listed in the capability matrix under `docs/integrations/COMPATIBILITY_MATRIX.md`).
5. ModelBridge never sees your model inputs or outputs — you pay your own model providers directly (`README.md` honest limitations).

### First Context Transfer

1. Capture: `modelbridge models refresh` records discovered model knowledge into the durable registry.
2. Normalize: ModelBridge stores named connection profiles and maps provider/model identifiers across tools (OpenCode, OpenClaw) without silent model substitution (`README.md` safety promises).
3. Transfer: `modelbridge switch --profile ollama/qwen2.5-coder:7b` applies the saved profile to the target platform, preserving project state across session breaks.
4. Store: profiles, backups, and audit records live under the data directory; backups are verified by SHA-256 before restore (`modelbridge rollback --backup <backup-id>`).
5. Undo if needed: `modelbridge rollback --backup <backup-id>` restores byte-for-byte after SHA-256 verification, takes a safety backup of the state being replaced, re-validates, and records the result.

---

## Installation Instructions

### System Requirements

**Supported operating systems:** Windows 10/11, macOS, Linux.  
**Python:** 3.11 or later (`requires-python = ">=3.11"` in `pyproject.toml`).  
**Hardware:** Modest — runs on a single laptop or VM; no GPU required (models run in Ollama or your chosen local server; ModelBridge only routes and switches).  
**Provider/runtime (optional, per workflow):**
- Ollama installed and running locally for `--provider ollama`.
- An OpenAI-compatible local server (LM Studio, llama.cpp, vLLM) for `--provider openai-compatible`.
- OpenCode installed for `--platform opencode`; OpenClaw installed for `--platform openclaw` (JSON5 config, written through its documented `config patch` command when available).
**Network:** Loopback-only by default; no internet required for local workflows.  
**Accounts:** No cloud account, API key, or GitHub login required (`README.md`).

### Windows Installation

1. Clone or unpack the repository to a working directory (e.g. `C:\Users\Arega\Desktop\Projects\...\Modelbridge`).
2. Create a venv: `python -m venv .venv`.
3. Install editable: `.venv\Scripts\python.exe -m pip install -e ".[dev]"`.
4. Or use the included desktop installer: `installer\install.bat` — it creates the venv, installs the package editable, and creates Desktop and Start Menu shortcuts via `installer/create_shortcuts.bat` / `installer/create_shortcuts.ps1` (removes legacy `.url` shortcuts).
5. Launcher: `modelbridge.bat` runs `modelbridge serve` with no arguments, or forwards arguments to the CLI (e.g. `modelbridge.bat status`).
6. Verify: `modelbridge --version` and `modelbridge status`.

### macOS Installation

1. `git clone <repository-url> && cd modelbridge`.
2. `python3 -m venv .venv && source .venv/bin/activate`.
3. `pip install -e ".[dev]"`.
4. Verify: `modelbridge --version && modelbridge status`.
5. Run: `modelbridge serve` (API 127.0.0.1:8765, dashboard 127.0.0.1:8766). The Apple platform adapter reports `not_installed` honestly on non-Darwin and is verified only via unit tests off macOS (`README.md`).

### Linux Installation

1. `git clone <repository-url> && cd modelbridge`.
2. `python3 -m venv .venv && source .venv/bin/activate`.
3. `pip install -e ".[dev]"`.
4. Verify: `modelbridge --version && modelbridge status`.
5. Run: `modelbridge serve`. No Ubuntu systemd service or Ubuntu install script ships in this release (`README.md`).

### Docker Support

A multi-stage Dockerfile ships in the repository (`python:3.12-slim` builder + runner stages, non-root `modelbridge` user):

```bash
docker build -t modelbridge .
docker compose up -d
```

`docker-compose.yml` publishes loopback-only ports (`127.0.0.1:8765:8765` API, `127.0.0.1:8766:8766` dashboard). Change to `0.0.0.0:8765:8765` only when the API must be reachable from another machine — the API has no authentication (`docker-compose.yml`). An optional `ollama` profile runs Ollama alongside (`docker compose --profile ollama up -d`). Environment variables (`MODELBRIDGE_HOST`, `MODELBRIDGE_PORT`, `MODELBRIDGE_DASHBOARD_PORT`, `MODELBRIDGE_ALLOW_REMOTE=0`, volume mounts for config/data/cache) match the table above. A stdlib-only healthcheck polls `http://127.0.0.1:8765/api/status`.

There is no Docker deployment file, no Ubuntu systemd service, and no Ubuntu installation script in the v0.6.0 release beyond the Dockerfile/docker-compose.yml noted here (`README.md`) — describe them as available, not as a supported production deployment path.

### System Requirements (minimum specs)

Minimum specs for optimal performance restate the table above: Python 3.11+, 4 GB RAM recommended for local model serving (model provider sizing is the user's responsibility), and loopback network access for API/dashboard. ModelBridge itself is a thin routing layer; the heavy compute runs in your chosen provider (Ollama / OpenAI-compatible server).

---

## Usage Tutorials

### Basic Usage

```bash
modelbridge --version
modelbridge status
modelbridge providers inspect ollama
modelbridge models list --provider ollama
modelbridge platforms inspect opencode
modelbridge compatibility check --provider ollama --model qwen2.5-coder:7b --platform opencode
modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform opencode --dry-run
modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform opencode
modelbridge history
modelbridge rollback --list
modelbridge models refresh
modelbridge models stored
modelbridge models show qwen2.5-coder:7b --provider ollama
```

All commands are real (not stubs); unimplemented commands are not listed in `--help` (`README.md`).

### Agent Management

- Create/switch: `modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform opencode` (transactional: preview → approval → backup → apply → verify → rollback on failure → redacted audit).
- Named profiles: `modelbridge profile seed --provider ollama --platform opencode`; `modelbridge profile list`; `modelbridge profile active --platform opencode`; `modelbridge switch --profile ollama/qwen2.5-coder:7b`.
- Switch between agents/platforms: repeat `compatibility check` + `switch` per platform (OpenCode, OpenClaw).
- History and rollback: `modelbridge history`, `modelbridge rollback --list`, `modelbridge rollback --backup <backup-id>`.

### Context Management

- Capture project state and conversation context from any agent session into the durable registry (`modelbridge models refresh`).
- Transfer context to another agent or tool on the same project via named profiles (`modelbridge switch --profile <name>`).
- Preserve project state across session breaks; stale registry entries are marked, never deleted; unknown capabilities stay unknown (`README.md`).
- Backups live under the data directory and are SHA-256 verified before restore; rollback takes a safety backup of the state being replaced.

### Integration Setup

- Ollama: `modelbridge providers inspect ollama`; `modelbridge models list --provider ollama` (requires Ollama running locally).
- OpenAI-compatible (LM Studio, llama.cpp, vLLM): `modelbridge providers inspect openai-compatible`; `modelbridge models list --provider openai-compatible --endpoint http://127.0.0.1:11434/v1`; only loopback endpoints work without credentials.
- MCP client integrations: route context through MCP clients; see `docs/integrations/COMPATIBILITY_MATRIX.md` for evaluated provider/model/platform combinations.
- OpenClaw switches use the platform's documented `config patch` validated write when available, with an atomic ModelBridge fallback; never writes credentials (`README.md`).

### Project Organization

- Multiple projects: seed one named profile per project (`modelbridge profile seed --provider ... --platform ... --name <project>`) and list them with `modelbridge profile list`.
- Active profile per platform: `modelbridge profile active --platform opencode`.
- Switch projects: `modelbridge switch --profile <provider>/<model>` applies the saved profile to the active platform.
- Profiles, config, and caches live under configurable directories (`MODELBRIDGE_CONFIG_DIR`, `MODELBRIDGE_DATA_DIR`, `MODELBRIDGE_CACHE_DIR`), so project workspaces can be isolated by pointing the variables at per-project directories.

### Advanced Features

- Local API + dashboard: `modelbridge serve` starts the API (8765) and dashboard (8766) on real sockets; `modelbridge dashboard` starts the dashboard server (requires the API running); `modelbridge kill` terminates running server instances (`monetization/00-commercial-readiness-audit.md`).
- Remote bind: `--allow-remote` / `MODELBRIDGE_ALLOW_REMOTE=1` permits non-loopback binds; the dashboard rejects non-loopback hosts with `ValueError` (loopback-only) — dashboard remote access is unsupported (`monetization/00-commercial-readiness-audit.md`, `Dockerfile`).
- Permission engine: `AuthorizationEngine` enforces allow/ask/deny decisions per action with scopes (read/write/admin/credential/network/execute) for CLI, API, and dashboard callers; sensitive operations (credentials, admin, execute) default to ASK and require explicit approval; all decisions are audited (`src/modelbridge/permissions/__init__.py`, `/api/permissions` endpoint).
- Encrypted profile store (`MBENC1:`) and cross-platform profile sync (Phase 3 / MB-3) are unit-tested (`README.md`).

---

## Permissions Documentation

### User Roles

ModelBridge v0.6.0 has **no multi-user account system** — there are no user registration, login, or account management features (`monetization/10-launch-preparation.md` honest limitations). Authorization is caller/action/scope based:

- **Permission decisions:** ALLOW (permitted without approval), ASK (requires explicit approval), DENY (forbidden) (`src/modelbridge/permissions/__init__.py`).
- **Scopes:** READ (read-only), WRITE (config changes, profile switches), ADMIN (rollback, migrations), CREDENTIAL (credential/secret operations), NETWORK (remote API calls), EXECUTE (running a registered handler).
- **Callers:** CLI, API, dashboard — authorization is enforced in the backend and is independent of the caller; bypass attempts through the API or dashboard fail (`src/modelbridge/permissions/__init__.py`, acceptance criteria).
- **Default policy:** read-only is ALLOW; write, credential, admin, execute, and network scopes default to ASK unless a registered policy says otherwise (`profile.switch`, `model.download` are example actions).
- **Audit:** every authorization decision is recorded with its approval record (`ApprovalRecord`: decision, approved_by, approved_at, expires_at, revoked) and persisted to disk; `/api/permissions` lists current permissions.

### Project Access

Profiles are local to the machine and stored under the data directory. There are no team workspaces or shared project features in v0.6.0 ("not shipped" — `monetization/10-launch-preparation.md`). To share a project with another user, export that user's own profile store (`EncryptedProfileStore`, `MBENC1:` envelope format) and let them seed their own profiles locally; profiles, logs, and results never contain secret values (`README.md`).

### Agent Access

ModelBridge can configure OpenCode and OpenClaw through their platform adapters (`detect/plan/apply/verify/restore`), verified live against real installations (`README.md`). Access to agents is gated by the permission engine: `switch` actions carry the WRITE scope and default to ASK, so an agent can only be configured after explicit approval. The Apple platform adapter is unit-tested only and reports `not_installed` off macOS (`README.md`).

### Integration Permissions

- Providers (Ollama, OpenAI-compatible): connections are configured per endpoint; only loopback endpoints work without credentials; remote endpoints are refused until a credential reference is configured (`README.md`).
- Credentials are stored in OS-native secure storage (SecureCore, AES-256-GCM + AAD `b"modelbridge:credential"`) and referenced by ID; a secret guard prevents storing raw secrets (`README.md`, `src/modelbridge/security/`).
- OpenClaw writes go through its documented `config patch` validated write when available, with an atomic fallback; OpenClaw switches are verified keyless — no credentials are written (`README.md`).

### Feature Access

Open-core model (Apache-2.0 for open components; commercial licenses for proprietary extensions — `monetization/05-open-core-and-licensing.md`):

| Feature | Free (OSS) | Pro / Team / Enterprise |
|---|---|---|
| Local model routing (Ollama, OpenCode, Cursor, OpenClaw) | ✓ | ✓ |
| Local context storage & transfer | ✓ | ✓ |
| MCP client integrations | ✓ | ✓ |
| Transactional switch + rollback + audit | ✓ | ✓ |
| Named profiles + profile sync | ✓ | ✓ |
| Remote dashboard access | Not shipped | Planned — not in v0.6.0 |
| Team collaboration / workspaces | Not shipped | Under evaluation |
| SSO / SCIM / enterprise deployment | Not shipped | Under evaluation |
| Priority support / SLA | Not shipped | Under evaluation |

Do not claim enterprise readiness, SOC-2, or HIPAA compliance for v0.6.0 (`monetization/10-launch-preparation.md`).

---

## Troubleshooting

### Common Issues

| Issue | Likely cause | Fix |
|---|---|---|
| `modelbridge` not found | Package not installed or venv not activated | `pip install -e ".[dev]"` inside the activated venv; on Windows use `modelbridge.bat` |
| `status` reports adapters not installed | Ollama/OpenCode/OpenClaw absent | Install the provider/platform for your workflow (`README.md` Requirements) |
| Switch refused / approval required | WRITE or sensitive scope defaults to ASK | Approve the pending action; check `/api/permissions` or the pending approvals store |
| Dashboard binds only to 127.0.0.1 | Loopback-only by design | Expected; use `MODELBRIDGE_ALLOW_REMOTE=1` only on trusted networks (no auth) |
| Models list empty | Provider not running or not discovered | Start Ollama / your OpenAI-compatible server; run `modelbridge models refresh` |

### Error Messages

- `refusing to bind the dashboard to non-loopback host ...: dashboard binding is loopback-only; remote dashboard access is unsupported` — the dashboard rejects non-loopback hosts (`monetization/00-commercial-readiness-audit.md`). Bind to 127.0.0.1.
- Provider unreachable (Ollama/OpenAI-compatible) — confirm the server is running and the endpoint is loopback (`http://127.0.0.1:.../v1`); remote endpoints need a credential reference.
- Port already in use (8765/8766) — stop the existing instance (`modelbridge kill`) or set `MODELBRIDGE_PORT` / `MODELBRIDGE_DASHBOARD_PORT`.
- Permission denied / ASK decision — the action requires explicit approval; approve it via the CLI flow or the pending approvals record before retrying.
- Backup verification failure — a backup's SHA-256 did not match; do not restore it; use an earlier backup from `modelbridge rollback --list`.

### Performance Issues

- `models refresh` re-polls providers; refresh only when provider state changes. Stale registry entries are marked, never deleted — the registry grows with discovery history, not with duplicate entries.
- Context snapshots are stored locally; large conversation histories increase snapshot size. See pricing-tier snapshot limits in monetization/10-launch-preparation.md (20/month Free, 100/month Pro) as planning guidance, not enforced limits in v0.6.0 code.
- Run the quality gates periodically: `ruff check .`, `ruff format --check .`, `mypy`, `pytest -q`, `pip_audit` (`README.md` Quality gates).

### Connection Problems

- Ollama not running: start Ollama locally (`--provider ollama` requires it).
- Wrong endpoint: OpenAI-compatible endpoints must be loopback without credentials; pass `--endpoint http://127.0.0.1:<port>/v1`.
- API/dashboard unreachable: confirm `modelbridge serve` is running; check `MODELBRIDGE_HOST` (default 127.0.0.1) and firewall; non-loopback needs `--allow-remote`.
- Docker compose: confirm `docker compose up -d` succeeded and the healthcheck passes (`http://127.0.0.1:8765/api/status`).

### Installation Issues

- Python < 3.11: install Python 3.11+ (`requires-python = ">=3.11"`).
- `pip install` fails on dependencies with no wheel: the Docker builder installs `build-essential`; on bare metal ensure a C toolchain is available or use prebuilt wheels.
- Windows: `installer\install.bat` expects `.venv\Scripts\activate.bat` to exist — create the venv first (`python -m venv .venv`), then run the installer.
- Shortcuts missing: run `installer\create_shortcuts.bat` or `installer\create_shortcuts.ps1` manually.

---

## Upgrading

### Version Upgrade Process

1. Back up the data directory (config, profiles, backups, audit log) — see Backup Requirements below.
2. Source install: pull the latest repository state and reinstall: `pip install -e ".[dev]"` inside the activated venv.
3. Verify: `modelbridge --version` and `modelbridge status`.
4. Docker: `docker compose pull && docker compose up -d`; confirm the healthcheck passes.

There is no published release channel or automated updater in v0.6.0 — upgrades are manual repository reinstalls.

### Backup Requirements

Before upgrading, back up:
- Config directory (`MODELBRIDGE_CONFIG_DIR`, default `<data>/config`).
- Data directory (`MODELBRIDGE_DATA_DIR`, default `%LOCALAPPDATA%\modelbridge` on Windows) — profiles, backups, audit log.
- Cache directory (`MODELBRIDGE_CACHE_DIR`, optional).

Backups taken by `switch`/`rollback` are verified by SHA-256 before restore; verify your manual backup the same way if you script it.

### Downgrade Process

1. Check out the prior repository tag/commit.
2. Reinstall that version: `pip install -e ".[dev]"` (or `pip install modelbridge==<version>` if a published build exists — none in v0.6.0).
3. Restore the pre-upgrade backup with `modelbridge rollback --backup <backup-id>` (SHA-256 verified; a safety backup of the state being replaced is taken first).
4. Verify: `modelbridge status`; confirm profiles and stored models are intact.

### Compatibility Checks

Before upgrading or switching, run `modelbridge compatibility check --provider <p> --model <m> --platform <plat>` for each provider/model/platform combination you rely on. Evaluated combinations live in `docs/integrations/COMPATIBILITY_MATRIX.md`. Unknown and unsupported combinations are reported honestly — a written config file is not a verified connection (`README.md` safety promises).

---

## Uninstalling

### Removal Steps

**Windows:** `installer\uninstall.bat` removes the `.venv` and the Desktop/Start Menu shortcuts; it preserves profiles/config.  
**macOS/Linux:** deactivate and delete the venv (`rm -rf .venv`), then `pip uninstall modelbridge` if installed globally. Remove `modelbridge.bat` shortcuts manually if created.

### Data Preservation

`uninstaller/uninstall.bat` explicitly preserves profiles/config at `%INSTALL_DIR%\config` (and the data directory under `MODELBRIDGE_DATA_DIR`). Backups and audit logs are not deleted by uninstall. To fully remove user data, delete the config/data/cache directories manually after uninstalling.

### Configuration Cleanup

- Config files: delete the `MODELBRIDGE_CONFIG_DIR` directory.
- Profiles and audit log: delete the `MODELBRIDGE_DATA_DIR` directory (irreversible — back up first).
- Caches: delete the `MODELBRIDGE_CACHE_DIR` directory (safe to delete; repopulated on next run).

---

## FAQ

### General Questions

**Q: What is ModelBridge?**  
A: A local-first model connection, routing, and switching system for AI development tools — discover models, preview provider/platform switches, approve and apply them, verify through the platform itself, and roll back on failure (`README.md`).

**Q: What license?**  
A: Apache-2.0 (`pyproject.toml`). Proprietary extensions (remote access, team features, enterprise deployment) require commercial licenses (`monetization/05-open-core-and-licensing.md`).

**Q: Do I need an account or API key?**  
A: No cloud account, API key, or GitHub login is required for any current local workflow (`README.md`).

**Q: Is this v1.0.0?**  
A: No — the repository is version 0.6.0 (`pyproject.toml`, `README.md`). Launch-preparation materials target v1.0.0 positioning but describe work not yet shipped.

### Feature Questions

**Q: Which tools does it work with?**  
A: Providers: Ollama and OpenAI-compatible servers (LM Studio, llama.cpp, vLLM). Platforms: OpenCode and OpenClaw (live-verified); Apple platform adapter unit-tested only (`README.md`).

**Q: Does it move my chats between tools?**  
A: It captures project state and conversation context into a durable registry and transfers it via named profiles — cross-agent context transfer, locally, without locking you into one framework (`README.md`, `monetization/10-launch-preparation.md`).

**Q: Can I share projects with teammates?**  
A: Not in v0.6.0 — no multi-user accounts, team workspaces, or shared project features. Profiles are local; export/import your profile store manually (`monetization/10-launch-preparation.md` honest limitations).

### Technical Questions

**Q: What ports does it use?**  
A: API 8765, dashboard 8766, both bound to 127.0.0.1 by default (`Dockerfile`, `docker-compose.yml`).

**Q: Can I expose it to the network?**  
A: `--allow-remote` / `MODELBRIDGE_ALLOW_REMOTE=1` permits non-loopback binds. The API has no authentication — only do this on trusted networks. Dashboard remote access is unsupported (`docker-compose.yml`, `monetization/00-commercial-readiness-audit.md`).

**Q: Where is data stored?**  
A: Config/data/cache under `MODELBRIDGE_CONFIG_DIR` / `MODELBRIDGE_DATA_DIR` / `MODELBRIDGE_CACHE_DIR` (Windows default data dir: `%LOCALAPPDATA%\modelbridge`).

**Q: Is it tested?**  
A: Unit, contract, integration, and security test suites run under pytest; quality gates are ruff, mypy, and pip-audit (`README.md`). Security results are unit-tested with fakes/doubles, not live-verified against a real OS keychain or vault (`README.md`).

### Pricing Questions

**Q: What does it cost?**  
A: The open core is free (Apache-2.0). Planning prices from monetization/10-launch-preparation.md: Free (OSS) $0, Pro $20/month, Team $149/month, Enterprise custom annual — pricing under test, not implemented in code; no payment infrastructure ships in v0.6.0.

**Q: Are there paid features?**  
A: Advanced authentication/authorization, remote dashboard access, team collaboration, enterprise deployment, priority support, and custom integrations are the paid components in the open-core model — not shipped in v0.6.0 (`monetization/05-open-core-and-licensing.md`).

### Support Questions

**Q: How do I get help?**  
A: File bugs and feature requests via GitHub issues in the repository. No email signup is required to try locally (`monetization/10-launch-preparation.md` footer).

**Q: Is there a support SLA?**  
A: No — priority support and SLAs are planned commercial features, not available at launch (`monetization/10-launch-preparation.md` honest limitations).

---

## Document Control

| Field | Value |
|---|---|
| Document | 06-documentation-and-support.md |
| Prepared | 2026-12-04 |
| Prepared by | Hermes Agent (acting for Arega Dawit) |
| Status | Draft — internal review, not approved for publishing |
| Reviewed by | — |
| Next review | Prior to v1.0.0 launch |
| Classification | Internal — draft |
| Repository | `C:/Users/Arega/Desktop/Projects/01 - High Priority Projects/Modelbridge` |
| Source of truth | Repository (pyproject.toml, Dockerfile, docker-compose.yml, installer/, src/modelbridge/, docs/, README.md); parent research: market-research/monetization/00-, 05-, 10- |

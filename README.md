# ModelBridge

One infrastructure layer. Connected AI systems.

[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)

**ModelBridge** is an open-source AI infrastructure bridge that connects agents, models, tools, APIs, and integrations through centralized infrastructure, permissions, context management, routing, and observability.

It provides a shared infrastructure layer between AI agents and the resources they interact with — so teams stop managing models, agents, APIs, external services, tools, and project-specific context as disconnected silos.

> **Branch scope:** `main` is the default combined branch: it contains both the Python application (`src/`) and the Rust workspace (`rust/`). The `python` branch is Python-only; the `rust` branch is Rust-only.

## What ModelBridge is

ModelBridge is a local-first control plane for connected AI systems. Agents and applications reach models, providers, platforms, and external APIs through ModelBridge instead of talking to each resource directly. ModelBridge handles routing, permission checks, context transformation, credential storage, and audit logging in one place.

## What ModelBridge is not

- An AI chatbot.
- An individual AI agent.
- Merely a model switcher.
- Just an MCP client.
- A simple API wrapper.

Model switching and provider management remain documented capabilities, but they do not define the product.

## The problem it solves

AI systems increasingly depend on multiple models, agents, APIs, external services, tools, integrations, and project-specific context. Managing these independently creates fragmented configurations, inconsistent permissions, duplicated integrations, and limited visibility. ModelBridge centralizes this infrastructure behind a single local runtime and API.

## Dashboard

The ModelBridge dashboard is a local HTML UI served alongside the backend on `http://127.0.0.1:8766`. It is loopback-only and has no dashboard-level authentication.

![ModelBridge Dashboard](docs/assets/modelbridge-dashboard.png)

Verified dashboard areas include Overview (system posture, provider/model counts, process-local API requests and token usage, provider distribution, registered agents, and content-free audit summary), System activity, System health, Models, Providers, Platforms, Integrations, Agents, Capabilities, Workflows, Context packages, Transfers, Archives, Transformation history, Activity, Analytics, Security, Credentials, Permissions, Audit logs, and Settings.

Start the backend and dashboard together:

```bash
modelbridge serve
```

Then open `http://127.0.0.1:8766`. The API is available at `http://127.0.0.1:8765`.

## Public website

The static landing, waitlist, contact, and pricing pages are in `site/` and are
served by the Cloudflare Worker asset binding in `wrangler.toml`. Preview them
locally with:

```bash
npx wrangler pages dev site
```

Waitlist and contact forms clearly identify themselves as previews and do not
send or store information. Commercial pricing has not been announced.

> [!IMPORTANT]
> 🚀 **Join the ModelBridge early-access waitlist:** https://modelbridge.modelbridgehq.workers.dev/waitlist
>
> Get invited to try the runtime and share feedback while the surface is still taking shape.

## Architecture

The diagram below reflects the implemented local runtime. Agents and applications call the ModelBridge API, which applies permissions, routes to providers, and manages context — all over loopback.

```mermaid
graph TD
    subgraph External["External services & APIs"]
        O[Ollama]
        OAI[OpenAI-compatible endpoints]
        GH[GitHub]
        MCP[MCP / tool servers]
    end
    subgraph MB["ModelBridge — local runtime (loopback-only)"]
        API[REST API<br/>GET /v1/models<br/>POST /v1/chat/completions]
        PERM[Agent permissions<br/>READ/WRITE/ADMIN/CREDENTIAL/NETWORK/EXECUTE]
        CTX[Context management<br/>& transformation]
        ROUTE[Provider-independent<br/>routing]
        SEC[Security<br/>redaction · audit log ·<br/>encrypted credentials]
        DB[(Local storage<br/>file-locked)]
    end
    subgraph Agents["Agents & applications"]
        OC[OpenCode]
        OCW[OpenClaw]
        APP[Custom agents / tools]
    end

    Agents -->|requests| API
    API --> PERM
    PERM --> ROUTE
    ROUTE --> External
    CTX -.-> API
    SEC -.-> API
    API <--> DB
```

Core implementation modules: `src/modelbridge/api/` (server), `src/modelbridge/cli/` (13 commands), `src/modelbridge/dashboard/` (HTML UI), `src/modelbridge/providers/` (Ollama, OpenAI-compatible), `src/modelbridge/platforms/` (OpenCode, OpenClaw), `src/modelbridge/permissions/` (scopes), `src/modelbridge/context/`, `src/modelbridge/persistence/` (StorageEngine with cross-platform file locking), `src/modelbridge/security/` (redaction, audit log), `src/modelbridge/contracts/` (versioned schemas), `src/modelbridge/execution/gateway.py` (CapabilityExecutionService).

## Core capabilities

| Capability | What it does | Modules | Status |
|---|---|---|---|
| API server | Loopback-first REST API on 127.0.0.1:8765; `GET /v1/models`, `POST /v1/chat/completions`, `/api/status` | `api/server.py` | Implemented · verified |
| Dashboard | Local HTML UI on 127.0.0.1:8766, served with the backend | `dashboard/` | Implemented · verified |
| CLI | `modelbridge serve/status/providers/models/platforms/compatibility/switch/profile/history/rollback` | `cli/` (13 modules) | Implemented · structure verified |
| Providers | Ollama and OpenAI-compatible (LM Studio, llama.cpp, vLLM, …) adapters into a durable registry | `providers/` | Implemented · not live-tested |
| Platforms | OpenCode and OpenClaw configuration switching with backup, preview, and rollback | `platforms/` | Implemented · not live-tested |
| Permissions | Agent scopes READ/WRITE/ADMIN/CREDENTIAL/NETWORK/EXECUTE; ALLOW/ASK/DENY | `permissions/` | Implemented · not runtime-verified |
| Credentials | Encrypted credential store (keyring-based) | `security/`, `credentials/` | Implemented · unit-tested |
| Profiles | Encrypted profile storage and profile synchronization | `context/`, `profile/` | Implemented · unit-tested |
| Persistence | StorageEngine with cross-platform file locking | `persistence/storage.py` | Implemented · unit-tested |
| Security | Redaction, content-free audit logging, loopback-only default | `security/` | Implemented · unit-tested |
| Context | Context management and transformation | `context/` | Implemented · transformation not live-verified |
| Workflows | CapabilityExecutionService for routing and execution | `execution/gateway.py` | Implemented · not live-verified |
| Routing | Provider-independent routing between agents and external services | `api/`, `execution/` | Implemented · verified |
| Docker | `Dockerfile` + `docker-compose.yml` (127.0.0.1:8765/8766, `MODELBRIDGE_ALLOW_REMOTE=0`) | repo root | Tracked · not build-tested here |
| Windows | `installer/install.bat`, shortcut creators, `modelbridge.bat` launcher, uninstaller | `installer/` | Tracked · not run here |
| Ubuntu | `install-ubuntu.sh` + `deploy/modelbridge.service` (systemd) | repo root | Tracked · not run here |

Status key: **Implemented · verified** = code present and exercised against the running product; **Implemented · structure verified** = module/command present, not every invocation executed; **Implemented · not live-tested** = adapter present, not exercised against a live provider/platform; **Implemented · unit-tested** = covered by unit tests (some skip without the optional crypto extra); **Tracked · not run here** = deployment file present in git, not exercised in this session.

Nothing in this table is advertised as planned-only.

## Installation and setup

Requirements: Python 3.11+, pip.

### Development installation

```bash
git clone <repository>
cd Modelbridge
pip install -e .
```

### Building both on main

`main` contains the Python application and the Rust workspace. Build and test each component:

```bash
# Python application
python -m pip install -e ".[dev,marketplace,auth]"
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m mypy

# Rust workspace (from the repository root)
cargo build --workspace --locked --manifest-path rust/Cargo.toml
cargo test --workspace --locked --no-fail-fast --manifest-path rust/Cargo.toml
cargo fmt --all --manifest-path rust/Cargo.toml -- --check
```

The `python` and `rust` branches each contain only their own build.

### Windows installation

```bash
installer/install.bat
```

Creates the venv, installs the package editable, and creates Desktop/Start Menu shortcuts backed by `modelbridge.bat`. Use `installer/uninstall.bat` to remove them.

### Docker

```bash
docker compose up
```

Binds `127.0.0.1:8765` (API) and `127.0.0.1:8766` (dashboard), loopback-only. Remote binds require `MODELBRIDGE_ALLOW_REMOTE=1`. An optional `ollama` compose profile is available.

### Ubuntu / Linux

```bash
./install-ubuntu.sh
```

Installs dependencies and the package; `deploy/modelbridge.service` provides a systemd unit.

### Environment configuration

| Variable | Default | Purpose |
|---|---|---|
| `MODELBRIDGE_HOST` | `127.0.0.1` | API bind host (loopback-only by default) |
| `MODELBRIDGE_PORT` | `8765` | API port |
| `MODELBRIDGE_DASHBOARD_PORT` | `8766` | Dashboard port |
| `MODELBRIDGE_ALLOW_REMOTE` | `0` | Set `1` to allow non-loopback binds |

### Starting the product

```bash
modelbridge serve
```

API: `http://127.0.0.1:8765`
Dashboard: `http://127.0.0.1:8766`

### Running tests

```bash
pytest
```

The project also uses `ruff` (lint/format) and `mypy` (type checks). Some security unit tests skip when the optional crypto extra is not installed.

## Usage

CLI examples (verified against the current CLI):

```bash
modelbridge --version
modelbridge status
modelbridge providers inspect
modelbridge models list
modelbridge platforms inspect
modelbridge compatibility check
modelbridge switch --dry-run
modelbridge profile list
modelbridge profile active
modelbridge history
modelbridge rollback
```

API example (backend must be running):

```bash
curl http://127.0.0.1:8765/v1/models
curl -X POST http://127.0.0.1:8765/v1/chat/completions   -H "Content-Type: application/json"   -d '{"model":"...","messages":[{"role":"user","content":"..."}]}'
curl http://127.0.0.1:8765/api/status
```

## Security

- **Network exposure:** Loopback-only (`127.0.0.1`) by default; non-loopback binds require `--allow-remote` / `MODELBRIDGE_ALLOW_REMOTE=1`. The dashboard has no dashboard-level authentication and is intended for local use only.
- **Authentication:** Local loopback auth mode; no remote authentication scheme is exposed.
- **Authorization:** Agent-specific permissions with scopes READ, WRITE, ADMIN, CREDENTIAL, NETWORK, EXECUTE; ALLOW/ASK/DENY policy.
- **Credential management:** Encrypted credential store (keyring-based); credentials are never written to platform configs.
- **Secret handling:** Encrypted profile store; audit log is content-free and append-only.
- **Audit logging:** Redaction applied to sensitive values; audit history records changes without secrets.

Implemented controls are distinguished from architectural intentions throughout this README; nothing here is advertised as future-only.

## Project status

Version 0.6.0 — Development Status :: 2 - Pre-Alpha. The 20-phase roadmap plus the MB-2 (encrypted profile store) and MB-3 (profile sync) extensions are implemented and tested, with results documented in `docs/PHASE_STATUS.md`. See the capability table above for per-feature status.

See also `docs/architecture/ARCHITECTURE.md` for the Track A Core / Track B Security architecture.

## Repository branches

- `main` — default branch; the combined build with both the Python application and the Rust workspace.
- `python` — Python application build only (`src/`, `pyproject.toml`, packaging, Docker/launcher scripts); no Rust workspace.
- `rust` — Rust workspace build only (`rust/`, 12 crates); no Python application tree or packaging.

This README describes the default combined branch. `main` contains both the Python application and the Rust workspace; `python` and `rust` are single-language alternatives. Use **Building both on main** for the combined tree.

## Roadmap

The existing 20-phase roadmap plus MB-2 and MB-3 extensions are retained in `docs/PHASE_STATUS.md`. Completed work is not duplicated as future work. In-development M4 items are tracked in `docs/ROADMAP.md` and delivered through pull requests; there is no separate maturity branch.

## Contributing

1. Fork the repository and create a feature branch from `main`.
2. Build and test the branch you are changing. On `main`, run both:
   - Python: `pip install -e ".[dev,marketplace,auth]"`, then `pytest`, `ruff check`, `ruff format --check`, and `mypy`.
   - Rust: from `rust/`, `cargo build --workspace --locked`, `cargo test --workspace --locked --no-fail-fast`, and `cargo fmt --all -- --check`.
3. Do not modify `docs/PHASE_STATUS.md` or `docs/architecture/ARCHITECTURE.md` without updating this README to match.
4. Open a pull request against `main`.

See the existing documentation links above for deeper technical reference.

## License

Apache-2.0. See `LICENSE`.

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

## Vision

ModelBridge's long-term purpose is to be the shared infrastructure layer for interconnected AI systems — a single place where agents, models, tools, APIs, and context are routed, permissioned, observed, and managed together, rather than as independent silos.

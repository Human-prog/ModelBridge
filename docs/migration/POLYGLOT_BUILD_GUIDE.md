# ModelBridge Polyglot Build Guide

**Date:** 2026-12-17  
**Status:** Draft — Phase 0

## Prerequisites

### Rust Backend

| Tool | Version | Purpose |
|---|---|---|
| Rust (cargo/rustc) | 1.99+ | Build Rust crates |
| Rust toolchain | `stable-x86_64-pc-windows-gnu` | GNU/MinGW target (avoids MSVC linker issues) |

**Toolchain configuration:** A `rust-toolchain.toml` in the repository root pins the toolchain to `stable-x86_64-pc-windows-gnu`. This avoids MSVC linker issues (missing `kernel32.lib`, `msvcrt.lib`, etc.) on Windows.

**Linker flag:** The Rust standard library's panic unwinding requires `-lunwind`. Set via `RUSTFLAGS="-C link-arg=-lunwind"` or in `.cargo/config.toml`.

### TypeScript Frontend

| Tool | Version | Purpose |
|---|---|---|
| Node.js | 26+ | Runtime |
| npm | Bundled | Package manager |

### Python (Retained Components)

| Tool | Version | Purpose |
|---|---|---|
| Python | 3.11-3.13 | Retained research tooling |
| pip | Bundled | Package manager |

## Building the Rust Backend

```bash
# From the rust/ directory
# Required on Windows: link -lunwind for panic unwinding
$env:RUSTFLAGS="-C link-arg=-lunwind"

cargo build              # Debug build
cargo build --release    # Release build
cargo test               # Run all tests
cargo clippy             # Lint
cargo fmt                # Format
cargo audit              # Security audit
```

### Workspace Structure

```
rust/
├── Cargo.toml              # Workspace manifest
├── crates/
│   ├── modelbridge-common/     # Shared errors, logging, config
│   ├── modelbridge-auth/       # Authentication (Principal, sessions, tokens)
│   ├── modelbridge-permissions/# Authorization (ALLOW/ASK/DENY, scopes)
│   ├── modelbridge-tenancy/    # Tenant isolation
│   ├── modelbridge-credentials/# Credential management
│   ├── modelbridge-database/   # Persistence (SQLx)
│   ├── modelbridge-core/       # Core (transactions, profiles, compatibility)
│   ├── modelbridge-business/   # Business/project management
│   ├── modelbridge-projects/   # Project management
│   ├── modelbridge-context/    # Context Engine
│   ├── modelbridge-connectors/ # Connector framework
│   ├── modelbridge-integrations/# Tier 1-4 integrations
│   ├── modelbridge-models/     # Model registry, providers
│   ├── modelbridge-agents/     # Agent infrastructure
│   ├── modelbridge-execution/  # Execution gateway
│   ├── modelbridge-workflows/  # Workflow engine
│   ├── modelbridge-audit/      # Audit logging
│   └── modelbridge-api/        # Axum HTTP server
├── apps/
│   └── modelbridge-server/     # Server binary
└── tests/                      # Integration tests
```

### Configuration

Environment variables:

| Variable | Default | Description |
|---|---|---|
| `MODELBRIDGE_LOG` | `info` | Tracing log level |
| `MODELBRIDGE_CONFIG_DIR` | `~/.modelbridge/config` | Config directory |
| `MODELBRIDGE_DATA_DIR` | `~/.modelbridge/data` | Data directory |
| `MODELBRIDGE_CACHE_DIR` | `~/.modelbridge/cache` | Cache directory |
| `MODELBRIDGE_HOST` | `127.0.0.1` | API bind host |
| `MODELBRIDGE_PORT` | `8765` | API port |
| `MODELBRIDGE_ALLOW_REMOTE` | `0` | Allow non-loopback binding |
| `MODELBRIDGE_AUTH_TOKEN` | (none) | Bearer token for remote access |

## Building the TypeScript Frontend

```bash
# From the frontend/ directory (to be created)
npm install
npm run dev          # Development server
npm run build        # Production build
npm run typecheck    # TypeScript type checking
npm run lint         # ESLint
npm run format       # Prettier
npm test             # Unit tests
```

## Building Python Retained Components

```bash
# From repository root
.venv\Scripts\python.exe -m pip install -e ".[dev,marketplace,auth]"
.venv\Scripts\python.exe -m pytest tests/unit tests/integration tests/marketplace -q
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m mypy
```

## CI/CD

### Rust CI

| Job | Steps |
|---|---|
| `lint` | `cargo fmt --check`, `cargo clippy` |
| `typecheck` | `cargo check` |
| `tests` | `cargo test` |
| `audit` | `cargo audit` |

### TypeScript CI

| Job | Steps |
|---|---|
| `lint` | `eslint`, `prettier --check` |
| `typecheck` | `tsc --noEmit` |
| `tests` | `npm test` |
| `build` | `npm run build` |

### Python CI (Retained Components)

| Job | Steps |
|---|---|
| `lint` | `ruff check`, `ruff format --check` |
| `typecheck` | `mypy` |
| `tests` | `pytest` |
| `audit` | `pip-audit` |

## Cross-Language Testing

| Test Type | Command | Scope |
|---|---|---|
| API contract | `pytest tests/unit/test_api.py` + Rust equivalent | Endpoints match |
| Authentication | `pytest tests/unit/test_auth_http.py` + Rust equivalent | Auth parity |
| Authorization | `pytest tests/unit/test_permissions.py` + Rust equivalent | Authz parity |
| Tenant isolation | `pytest tests/unit/test_tenant_isolation.py` + Rust equivalent | Tenancy parity |
| Marketplace | `pytest tests/marketplace/` + Rust equivalent | Billing parity |

## Troubleshooting

### Windows SDK Missing (MSVC linker errors)

```
ld.lld: error: could not open 'kernel32.lib'
```

**Solution:** Install Windows SDK 10.0.18362:
```powershell
winget install "Microsoft.WindowsSDK.10.0.18362"
```

Then restart your terminal and rebuild.

### Cargo Index Issues

```
failed to select a version for the requirement
```

**Solution:** Run `cargo update` to refresh the registry index.

### Build Script Failures

Build scripts may fail if system libraries are missing. Ensure the Windows SDK and build-essential are installed.

## Reproducible Builds

- `Cargo.lock` is committed for Rust dependency locking
- `package-lock.json` will be committed for TypeScript
- Python `pyproject.toml` pins dependency versions
- All builds use specified toolchain versions

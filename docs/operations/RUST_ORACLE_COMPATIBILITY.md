# Rust Oracle Compatibility Report

**Date:** 2024-12-18  
**Environment:** Windows 11 (MSYS2/MinGW), rustc 1.99 (stable-x86_64-pc-windows-gnu)  
**Target Oracle:** Ubuntu 24.04 (Tailscale IP 100.117.65.18), x86_64-unknown-linux-gnu

---

## 1. Rust Toolchain Status

| Item | Status | Details |
|------|--------|---------|
| `rustc` version | 1.99 (channel: stable-x86_64-pc-windows-gnu) | MinGW toolchain via WinGet |
| `cargo` version | 1.100.1 | |
| Installed targets | `x86_64-pc-windows-gnu` only | `x86_64-unknown-linux-gnu` **not installed** |
| `rustup target add x86_64-unknown-linux-gnu` | **fails** (linker errors) | See §2 |

---

## 2. Cross-Compilation Blocker

Attempting `cargo check --target x86_64-unknown-linux-gnu` from the Windows MinGW toolchain fails during build-script linking for `panic_unwind`:

```
ld.lld: error: undefined symbol: _Unwind_RaiseException
ld.lld: error: undefined symbol: _Unwind_DeleteException
clang-23: error: linker command failed with exit code 1
```

**Root cause:** The MinGW `g++`/`ld.lld` supplied by WinGet lacks the `libunwind` / `libgcc_eh` symbols required by Rust's panic unwind runtime when targeting Linux. This is a known MinGW-on-Windows cross-compile limitation.

**Impact:** **No Linux artefact can be produced on this Windows host with the current toolchain.**

---

## 3. Native Windows Build

`cargo check` (native `x86_64-pc-windows-gnu`) **also fails** with the identical linker errors, meaning **even native Windows builds are broken** on this machine.

The failure occurs in build scripts of fundamental crates (`anyhow`, `serde`, `thiserror`, `proc-macro2`, `getrandom`, …). All are workspace dependencies of `modelbridge-common`.

**Conclusion:** The Rust workspace **cannot be built at all** on the current Windows host.

---

## 4. Workarounds (pick one)

| Option | Effort | Notes |
|--------|--------|-------|
| **Install MSVC toolchain** (`rustup toolchain install stable-x86_64-pc-windows-msvc` + Visual Studio Build Tools) | Medium | Requires VS Build Tools (~5 GB). Then `rustup default stable-x86_64-pc-windows-msvc`. Native builds will work; cross-compile to Linux still needs a Linux linker (use `cross` or Docker). |
| **Develop inside Linux container** (`docker run --rm -v %cd%:/src -w /src rust:1.99 bash -c "cargo build --target x86_64-unknown-linux-gnu"`) | Low | Uses official Rust Docker image with native Linux linker. No Windows toolchain issues. |
| **Use `cross` crate** (`cargo install cross`; `cross build --target x86_64-unknown-linux-gnu`) | Low | `cross` wraps Docker automatically. Requires Docker daemon (already present). |
| **GitHub Actions Linux runner** (push to trigger CI) | None locally | CI already runs on `ubuntu-latest`; verify `cargo build` passes there. |
| **Remote build on Oracle VM** (SSH + cargo) | Requires Oracle SSH | Once `ORACLE_*` secrets configured, `ssh … "cd ModelBridge/rust && cargo build --release"`. |

**Recommended immediate path:** Use `cross` or Docker container for Linux artefacts; fix Windows native build by switching to MSVC if local Windows artefacts are needed.

---

## 5. Workspace Layout

```
rust/
├── Cargo.toml                 # workspace, members = ["crates/modelbridge-common"]
├── rust-toolchain.toml        # channel = "stable-x86_64-pc-windows-gnu"
└── crates/
    └── modelbridge-common/    # only crate so far
        ├── Cargo.toml
        └── src/
            ├── lib.rs
            ├── errors.rs
            └── logging.rs
```

No other crates exist yet (`modelbridge-auth`, `modelbridge-credentials`, `modelbridge-business`, `modelbridge-infrastructure-monitor`, …).

---

## 6. Oracle Deployment Compatibility Checklist

| Requirement | Status | Notes |
|-------------|--------|-------|
| Linux `x86_64-unknown-linux-gnu` binary | **BLOCKED** | Cross-compile broken on Windows host |
| Static / dynamic linking suitable for Ubuntu 24.04 | UNKNOWN | Requires successful build first |
| `sqlx` with `runtime-tokio-rustls` + SQLite / Postgres | PENDING | Workspace dep declared |
| `axum` + `tokio` + `tower` + `hyper` stack | PENDING | Workspace dep declared |
| TLS via `rustls` (no OpenSSL) | PENDING | `sqlx` feature `rustls` selected |
| Configuration via `config` crate (TOML/env) | PENDING | Workspace dep declared |
| Health endpoints (liveness/ready/deps) | NOT IMPLEMENTED | Design in `ORACLE_HEALTH_MONITOR.md` |
| Structured logging (`tracing`) | PENDING | Workspace dep declared |
| Graceful shutdown (SIGTERM) | NOT IMPLEMENTED | |
| Process isolation / capabilities | NOT IMPLEMENTED | |

---

## 7. Next Steps

1. **Unblock local builds** – install MSVC toolchain **or** adopt `cross`/`docker` workflow for Linux artefacts.
2. **Verify CI Linux build** – check latest GitHub Actions run for any Rust job (currently none; CI only runs Python). Add a Rust CI job (see `GITHUB_ACTIONS_AUDIT.md`).
3. **Create missing crates** per `MIGRATION_MATRIX.md` (start with `modelbridge-auth`).
4. **Implement health monitor crate** (`modelbridge-infrastructure-monitor`) – can be developed with `cargo test --lib` (no linking) while build is blocked.
5. **Run full integration test on Oracle VM** once SSH secrets configured and Linux binary produced.

---

## 8. Verdict

**Rust backend does NOT build independently of Python on the current development machine.**  
The blocker is the Windows MinGW toolchain missing unwind symbols.  
**No Linux-compatible binary can be produced until the toolchain is fixed or an alternative build environment (Docker/`cross`/CI) is used.**

Python backend remains the only runnable artefact today.
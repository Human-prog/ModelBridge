# Rust Migration Release Gate

**Purpose:** Single source of truth for "is the Rust-first ModelBridge ready to release?"  
**Date:** 2024-12-18  
**Evaluator:** Local evidence + GitHub Actions live status

---

## 1. Gate Definition

| Category | Check | Required Result | Current Evidence | Status |
|----------|-------|-----------------|------------------|--------|
| **Rust Formatting** | `cargo fmt --check` | Pass | Not run (build broken) | ❌ BLOCKED |
| **Rust Linting** | `cargo clippy -D warnings` | Pass | Not run (build broken) | ❌ BLOCKED |
| **Rust Tests** | `cargo test --workspace` | Pass | Not run (build broken) | ❌ BLOCKED |
| **Rust Build (native)** | `cargo build --release` | Pass | **Fails** (MinGW unwind symbols) | ❌ BLOCKED |
| **Rust Build (Linux target)** | `cargo build --release --target x86_64-unknown-linux-gnu` | Pass | **Fails** (cross-compile linker) | ❌ BLOCKED |
| **TypeScript Checks** | `npm ci && npx tsc --noEmit && npm run lint` | Pass | Not run locally; Cloudflare bot passes | ⚠️ NOT VERIFIED |
| **TypeScript Build** | `npm run build` (production) | Pass | Not run locally | ⚠️ NOT VERIFIED |
| **Retained Python Checks** | `ruff`, `mypy --strict`, `pytest`, `bandit`, `pip-audit` | Pass | **All pass locally** (1139 tests) | ✅ PASS |
| **Security Checks** | `cargo audit`, `cargo deny`, `pip-audit`, `gitleaks`, `bandit` | Pass | Python pass; Rust not configured | ⚠️ PARTIAL |
| **API Contract Tests** | Rust ↔ TypeScript ↔ Python contract compliance | Pass | Not implemented | ❌ MISSING |
| **Database Tests** | Migrations up/down, query compatibility | Pass | Not implemented (SQLx) | ❌ MISSING |
| **Integration Tests** | End-to-end (auth, tenant, connectors, agents) | Pass | Python only | ⚠️ PARTIAL |
| **Tenant Isolation Tests** | Cross-tenant denial, loopback bypass | Pass | Python tests pass | ✅ PASS (Python) |
| **Oracle Connectivity** | `modelbridge doctor oracle` → all Healthy/Degraded | Verified or Explicitly Blocked | **BLOCKED** (secrets missing) | ❌ BLOCKED |
| **Oracle Application Health** | Remote API / dashboard / tunnel healthy | Verified or Explicitly Blocked | **NOT VERIFIED** (no SSH) | ❌ BLOCKED |
| **GitHub Actions CI** | All required workflows green | Pass | CI in-progress; Deploy failing | ❌ FAIL |
| **Deployment Workflow** | Deploy workflow succeeds | Pass or Explicitly Blocked | **FAIL** (GHCR_PAT missing) | ❌ FAIL |

**Overall Gate: 🔴 FAIL** – multiple hard blockers.

---

## 2. Blocker Details

| Blocker | Category | Resolution |
|---------|----------|------------|
| MinGW linker missing `_Unwind_*` symbols | Rust Build (native & cross) | Switch to MSVC toolchain **or** use Docker/`cross` for Linux artefacts |
| `GHCR_PAT` secret missing | Deploy (Docker push) | Add classic PAT with `write:packages` to repo secrets |
| Oracle SSH secrets missing | Deploy (SSH) + `doctor oracle` | Add `ORACLE_HOST`, `ORACLE_SSH_USER`, `ORACLE_SSH_KEY` to repo secrets |
| No Rust CI job | GitHub Actions CI | Add `rust` job to `ci.yml` (see `GITHUB_ACTIONS_AUDIT.md`) |
| No `cargo audit` / `cargo deny` | Security | Add to `security.yml` |
| No API contract tests | Cross-language CI | Implement contract test suite (OpenAPI / JSON Schema) |
| No database migration tests | Database | Add SQLx migrate test job |
| No Rust artifact signing | Release | Extend `sigstore-sign.yml` for Rust binaries |

---

## 3. "No False Green" Policy

This gate **must fail** when:

- Any required check above is ❌ FAIL / ❌ BLOCKED / ❌ MISSING.
- A required secret is missing – never silently treated as success.
- An external dependency (Oracle VM, GHCR, Cloudflare) is unreachable – mark **BLOCKED**, not **PASS**.
- A workflow is failing in GitHub Actions – gate reflects the **actual remote run**, not local optimism.

**Current gate evaluation honors this policy:** every missing/failed item is explicitly red.

---

## 4. Path to Green (Minimum Viable)

1. **Fix Rust toolchain** – install MSVC or adopt `cross`/`docker` for Linux builds.
2. **Add `GHCR_PAT`** – unblocks Docker push → Deploy can reach SSH step.
3. **Add Oracle secrets** – enables `doctor oracle` and Deploy SSH.
4. **Add Rust CI job** – `cargo fmt`, `clippy`, `test`, `build --target x86_64-unknown-linux-gnu`.
5. **Add `cargo audit` + `cargo deny`** to Security workflow.
6. **Run `modelbridge doctor oracle`** – must return only Healthy/Degraded (or explicit Blocked with remediation).
7. **Verify Deploy workflow** – green run that reaches `deploy` job and reports Oracle service health.
8. **Add contract tests** – at minimum OpenAPI schema diff between Rust Axum and Python FastAPI/Starlette.

Only after **all** above are ✅ PASS / ✅ VERIFIED does the gate turn 🟢.

---

## 5. Evidence Links

- Local test suite: `TEST_RESULTS.md` – 1139 Python tests pass.
- Quality gates: `mypy` strict clean, `ruff` clean, `bandit` 0 HIGH/MED, `pip-audit` clean.
- GitHub Actions: `GITHUB_ACTIONS_STATUS.md` – live run IDs, conclusions.
- Oracle infra: `ORACLE_INFRASTRUCTURE_STATUS.md` – BLOCKED (no secrets).
- Rust compat: `RUST_ORACLE_COMPATIBILITY.md` – BLOCKED (toolchain).
- Health monitor design: `ORACLE_HEALTH_MONITOR.md` – ready to implement.

---

## 6. Sign-Off

| Role | Name | Date | Decision |
|------|------|------|----------|
| Release Engineer | — | — | **GATE FAIL** – blockers documented above |
| Security Lead | — | — | — |
| Platform Owner | — | — | — |

*No sign-off until gate is 🟢.*
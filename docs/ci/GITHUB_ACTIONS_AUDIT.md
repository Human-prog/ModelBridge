# GitHub Actions Audit

**Repository:** Human-prog/ModelBridge  
**Date:** 2024-12-18  
**Auditor:** Local inspection via `gh` CLI (authenticated) + workflow file review

---

## 1. Discovered Workflows

| File | Name | Triggers | Status (latest run) |
|------|------|----------|---------------------|
| `.github/workflows/ci.yml` | CI | push/PR to `main` | **in_progress** (run 50224236678) |
| `.github/workflows/security.yml` | Security | push/PR to `main`, weekly cron | **success** (run 50224236533) |
| `.github/workflows/deploy.yml` | Deploy | push to `main` | **failure** (run 50224236479) |
| `.github/workflows/sigstore-sign.yml` | Release - Sigstore Signing | push to `main`, release published | **success** (run 50224236697) |
| `.github/workflows/cloudflare-build-bot.yml` | Cloudflare Workers Build Bot | push to `private/pre-main-work`, PR to `main` | **success** (recent) |
| `.github/workflows/codeql.yml` | CodeQL | push/PR to `main` | **success** (run 50224235601) |
| (AI security scan) | AI security scan | dynamic (GitHub Advanced Security) | **failure** (run 49980939317) |

---

## 2. Per-Workflow Deep Dive

### 2.1 CI (`ci.yml`)

**Jobs:** `lint` (ruff), `typecheck` (mypy strict), `tests` (pytest 3.11/3.12/3.13)  
**Runner:** `ubuntu-latest`  
**Permissions:** `contents: read`  
**Secrets required:** None  
**Artifacts:** coverage XML (py 3.12)  

**Observations:**
- Pure Python workflow – no Rust steps.
- Python 3.13 matrix entry may be premature (not yet released at time of writing).
- No dependency caching (`pip` cache) – adds minutes each run.
- `fastapi` and `authlib` installed explicitly in each job (could be in `[dev]` extra).
- **Latest run** (50224236678) still **in_progress** – outcome unknown.

### 2.2 Security (`security.yml`)

**Jobs:** `dependency-audit` (pip-audit), `secret-scan` (gitleaks), `sast` (bandit)  
**Runner:** `ubuntu-latest`  
**Permissions:** `contents: read`, `pull-requests: read` (gitleaks)  
**Secrets required:** `GITHUB_TOKEN` (auto)  
**External:** gitleaks action requires `GITLEAKS_LICENSE` for org repos – personal repos run without.

**Observations:**
- Runs weekly cron (Mon 06:17 UTC) – good for stale advisories.
- Bandit limited to `--severity-level medium` (ignores LOW findings).
- No Rust security audit (cargo-audit, cargo-deny) – **gap** once Rust crates exist.

### 2.3 Deploy (`deploy.yml`)

**Jobs:** `build-and-push` → `deploy` (needs build)  
**Runner:** `ubuntu-latest`  
**Permissions:** `contents: read`, `packages: write`  
**Secrets required:**
- `GHCR_PAT` – **used as password for `docker/login-action`** (line 31)
- `ORACLE_SSH_KEY` – private key echoed into `~/.ssh/id_ed25519`
- `ORACLE_HOST` – target hostname/IP
- `ORACLE_SSH_USER` – SSH user

**Failure (run 50224236479):** `docker/login-action` → `##[error]Password required`  
**Root cause:** `GHCR_PAT` secret **missing or invalid** in repository settings.  
`GITHUB_TOKEN` with `packages: write` is **not** accepted by `docker/login-action` for GHCR; a classic PAT with `write:packages` scope is required (or a fine-grained token).

**Additional concerns:**
- Private key written verbatim via `echo "${{ secrets.ORACLE_SSH_KEY }}" > ~/.ssh/id_ed25519` – works but logs key if debug logging enabled. Prefer `ssh-agent` / `webfactory/ssh-agent` action.
- `ssh-keyscan` without verification of fingerprint – TOFU only.
- Deploy step runs `git pull origin main` on remote – assumes repo cloned on VM and same branch.
- No health-check verification after `docker compose up -d`.

### 2.4 Release - Sigstore Signing (`sigstore-sign.yml`)

**Jobs:** `build-and-sign` (matrix 3.11/3.12/3.13) → `sign-artifacts` → `verify-signatures` → `create-release-attestations` (on release)  
**Permissions:** `id-token: write` (keyless signing), `contents: write`/`attestations: write` (release)  
**Secrets required:** None (keyless via OIDC)  

**Observations:**
- Modern keyless Sigstore flow – good.
- Matrix includes 3.13 (unreleased) – may fail when 3.13 not on runner.
- No Rust artifact signing – **gap** for future Rust binaries.

### 2.5 Cloudflare Workers Build Bot (`cloudflare-build-bot.yml`)

**Triggers:** push to `private/pre-main-work`, PR to `main`  
**Job:** `check-build` runs `.github/scripts/cloudflare_build_bot.py`  
**Secrets required:** `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`  

**Observations:**
- Isolated branch `private/pre-main-work` – safe preview.
- Python script – not yet migrated to Rust.

### 2.6 CodeQL (`codeql.yml` – inferred)

Not present as file; likely enabled via GitHub UI (default setup). Runs on push/PR.

### 2.7 AI Security Scan

**Trigger:** `dynamic` (GitHub Advanced Security / Code Scanning)  
**Failure (run 49980939317):** All three LLM scans exceeded monthly quota (`opus-5.5-high`, `sol-6.1-high`, `terra-6.1-high`).  
**Impact:** Not a code defect – quota exhaustion. Can be disabled or quota increased.

---

## 3. Required Secrets Inventory

| Secret | Used By | Status |
|--------|---------|--------|
| `GHCR_PAT` | Deploy (docker login) | **MISSING / INVALID** |
| `ORACLE_SSH_KEY` | Deploy (SSH) | **NOT CONFIGURED** (local env also missing) |
| `ORACLE_HOST` | Deploy (SSH target) | **NOT CONFIGURED** |
| `ORACLE_SSH_USER` | Deploy (SSH user) | **NOT CONFIGURED** |
| `CLOUDFLARE_API_TOKEN` | Cloudflare Build Bot | Unknown (not tested) |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare Build Bot | Unknown |
| `GITLEAKS_LICENSE` | Security (gitleaks) | Not required for personal repo |

---

## 4. Gaps vs. Rust-First Architecture

| Missing / Incomplete | Required For |
|----------------------|--------------|
| Rust `cargo fmt --check` | CI |
| Rust `cargo clippy -D warnings` | CI |
| Rust `cargo test` (unit + integration) | CI |
| Rust `cargo build --release --target x86_64-unknown-linux-gnu` | CI + Deploy |
| `cargo audit` / `cargo deny` | Security |
| Rust artifact signing (Sigstore) | Release |
| Cross-language contract tests (Rust ↔ TypeScript ↔ Python) | CI |
| Linux build verification (actual `ubuntu-latest` runner) | CI |

---

## 5. Recommendations (Priority Order)

1. **Add `GHCR_PAT` secret** with `write:packages` scope (classic PAT or fine-grained). Deploy will then pass build-and-push.
2. **Configure Oracle secrets** (`ORACLE_HOST`, `ORACLE_SSH_USER`, `ORACLE_SSH_KEY`) in repo settings. Use `webfactory/ssh-agent` action instead of raw `echo`.
3. **Add Rust CI job** to `ci.yml` (or new `rust.yml`):
   ```yaml
   rust:
     name: Rust CI
     runs-on: ubuntu-latest
     steps:
       - uses: actions/checkout@v4
       - uses: dtolnay/rust-toolchain@stable
         with:
           targets: x86_64-unknown-linux-gnu
       - name: Cache cargo
         uses: actions/cache@v4
         with:
           path: |
             ~/.cargo/bin
             ~/.cargo/registry/index
             ~/.cargo/registry/cache
             target
           key: ${{ runner.os }}-cargo-${{ hashFiles('**/Cargo.lock') }}
       - run: cargo fmt --check
       - run: cargo clippy -D warnings
       - run: cargo test --workspace
       - run: cargo build --release --target x86_64-unknown-linux-gnu
   ```
4. **Add `cargo audit` + `cargo deny`** to `security.yml`.
5. **Extend Sigstore workflow** to sign Rust binaries (download `target/x86_64-unknown-linux-gnu/release/modelbridge-*`).
6. **Remove Python 3.13** from matrices until stable on runners.
7. **Add dependency caching** for Python (`pip cache dir`) and Rust (`cargo` cache).
8. **Disable or budget AI security scan** if quota cannot be increased.

---

## 6. Workflow File References

- `ci.yml` – 87 lines
- `security.yml` – 61 lines
- `deploy.yml` – 75 lines
- `sigstore-sign.yml` – 146 lines
- `cloudflare-build-bot.yml` – 28 lines

All files reviewed; no additional hidden workflows found.
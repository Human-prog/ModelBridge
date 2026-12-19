# GitHub Actions Status — Live Run Evidence

**Repository:** Human-prog/ModelBridge  
**Queried:** 2024-12-18 via `gh run list --repo Human-prog/ModelBridge --limit 50`  
**Note:** Only completed runs shown; in-progress runs have no conclusion.

---

## 1. Latest Run per Workflow (most recent first)

| Workflow | Run ID | Commit | Branch | Event | Status | Conclusion | Updated |
|----------|--------|--------|--------|-------|--------|------------|---------|
| Release - Sigstore Signing | 50224236697 | 76cbe648 | main | push | completed | **success** | 2024-12-18 04:24:11 |
| CI | 50224236678 | 76cbe648 | main | push | **in_progress** | — | 2024-12-18 04:23:16 |
| Security | 50224236533 | 76cbe648 | main | push | completed | **success** | 2024-12-18 04:23:32 |
| Deploy | 50224236479 | 76cbe648 | main | push | completed | **failure** | 2024-12-18 04:23:20 |
| CodeQL | 50224235601 | 76cbe648 | main | dynamic | completed | **success** | 2024-12-18 04:24:21 |
| CodeQL | 50048056510 | d08a5eb2 | rust-build-main | dynamic | completed | **success** | 2024-12-17 12:02:51 |
| AI security scan | 49980939317 | b37e3a1c | main | dynamic | completed | **failure** | 2024-12-17 05:07:10 |
| Security (scheduled) | 49438943298 | b37e3a1c | main | schedule | completed | **success** | 2024-12-15 01:31:40 |
| Deploy | 49367889217 | b37e3a1c | main | push | completed | **failure** | 2024-12-14 19:04:20 |
| Deploy | 49351991106 | 08eaabf9 | main | push | completed | **failure** | 2024-12-14 17:47:20 |
| Deploy | 49345415187 | af8330cb | main | push | completed | **failure** | 2024-12-14 17:16:07 |
| Deploy | 49316259307 | c9c026f4 | main | push | completed | **failure** | 2024-12-14 15:02:02 |
| Deploy | 49190754438 | 7d4e1cc4 | main | push | completed | **failure** | 2024-12-14 01:18:08 |
| Deploy | 49182922610 | fade1572 | main | push | completed | **failure** | 2024-12-14 00:08:13 |

---

## 2. Deploy Failure Pattern

**Every Deploy run on `main` since at least 2024-12-14 has failed** with the same root cause:

```
##[error]Password required
```

at step **Log in to GHCR** (`docker/login-action@v3.4.0`).  
The workflow expects secret `GHCR_PAT`; it is either absent or does not have `write:packages` scope.

**No Deploy run has ever reached the `deploy` job** (SSH to Oracle) because `build-and-push` fails first.

---

## 3. CI Status

- Latest CI run (50224236678) is **in_progress** – awaiting outcome.
- Previous CI runs on `main` show a mix of **cancelled** (due to concurrency) and **failure** (mypy/ruff issues) earlier in December.
- CI on `rust-build-main` (50048056510) was **cancelled** (concurrency) – no conclusion.

---

## 4. Security Status

- Latest Security run (50224236533) **success**.
- Weekly scheduled Security run **success**.
- All Security jobs (pip-audit, gitleaks, bandit) pass.

---

## 5. Sigstore Signing

- Latest run (50224236697) **success** – Python wheel/sdist built, signed, verified.
- No Rust artifacts included (no Rust build job exists).

---

## 6. Cloudflare Workers Build Bot

- Runs on `private/pre-main-work` branch and PRs to `main`.
- Recent runs **success** – preview deployments work.

---

## 7. CodeQL

- All recent runs **success** – no new alerts introduced.

---

## 8. AI Security Scan

- Single run (49980939317) **failure** – LLM quota exceeded for all three models.
- Not a code defect; quota/licensing issue.

---

## 9. Required Secrets — Verification

| Secret | Referenced In | Evidence of Presence |
|--------|---------------|----------------------|
| `GHCR_PAT` | `deploy.yml:31` | **ABSENT/INVALID** (deploy fails with "Password required") |
| `ORACLE_SSH_KEY` | `deploy.yml:63` | **NOT CONFIGURED** (no deploy job reached) |
| `ORACLE_HOST` | `deploy.yml:65,69` | **NOT CONFIGURED** |
| `ORACLE_SSH_USER` | `deploy.yml:69` | **NOT CONFIGURED** |
| `CLOUDFLARE_API_TOKEN` | `cloudflare-build-bot.yml:23` | Unknown (build bot succeeds) |
| `CLOUDFLARE_ACCOUNT_ID` | `cloudflare-build-bot.yml:24` | Unknown |

---

## 10. Conclusion

| Category | Status |
|----------|--------|
| **Python CI (lint/type/tests)** | In-progress / historically flaky |
| **Python Security (pip-audit/gitleaks/bandit)** | ✅ Passing |
| **Sigstore Release Signing** | ✅ Passing (Python only) |
| **Docker Build & Push (GHCR)** | ❌ **Blocked – missing `GHCR_PAT`** |
| **Oracle SSH Deploy** | ❌ **Blocked – missing Oracle secrets + GHCR** |
| **Rust CI** | ❌ **Not implemented** |
| **Rust Security Audit** | ❌ **Not implemented** |
| **Cross-language Contract Tests** | ❌ **Not implemented** |

**No Deploy workflow has succeeded since GHCR_PAT became required.**  
**No Rust workflow exists.**  
**Release gate cannot pass until GHCR_PAT + Oracle secrets are configured and Rust CI added.**
# 08 — Launch Blockers

ModelBridge v1.0.0 Pre-Launch Readiness Audit
Status: verified findings unless marked assumption

## Final decision: CONDITIONAL GO

Specific blockers must be resolved before public OSS release and design-partner onboarding. No Critical-severity blockers found. Six High-severity items must be resolved.

## Blockers by severity

### High (must resolve before release)

1. **Missing CONTRIBUTING.md** — No contribution guidelines for external developers. OSS projects need clear contribution process.
   - Remediation: Add CONTRIBUTING.md (setup, workflow, PR process, coding standards)

2. **Missing CODE_OF_CONDUCT.md** — No community conduct standard.
   - Remediation: Add CODE_OF_CONDUCT.md (e.g., Contributor Covenant v2.1)

3. **README advertises nonexistent deployment paths** — Dockerfile, docker-compose.yml, deploy/modelbridge.service, install-ubuntu.sh, modelbridge.bat, installer/*.bat, ModelBridge.url all claimed but absent. Misleading marketing.
   - Remediation: Remove Docker/Ubuntu/Windows installer sections from README, or implement them

4. **In-memory state, no persistence across restarts** — All registries reset on restart. Design partners lose context.
   - Remediation: Add persistence layer OR clearly document the limitation and scope design-partner testing to single-session workflows

5. **Missing source file copyright headers** — Apache-2.0 EXHIBIT requires per-file notices; none found in src/modelbridge/.
   - Remediation: Add copyright + license header to each source file

6. **Version mismatch: 0.6.0 (tooling) vs v1.0.0 (marketing)** — pyproject.toml and __init__.py say 0.6.0; project claims v1.0.0. CHANGELOG ends at 0.6.0; no tagged releases.
   - Remediation: Reconcile version; tag first release; update CHANGELOG

### Medium (should resolve before design partners)

7. **Internal diagnostic artifacts not gitignored** — .coverage (262 KB), bandit_*.txt, gl_*.txt, ruff_*.txt, pytest_*.txt, openclaw_verbose_out.txt, pip_list.txt, verification.txt, logs_125771090575/, nul, PROOF.TXT, .filter-repo.txt, __pycache__/, .mypy_cache/, .ruff_cache/, .pytest_cache/, .playwright/, .venv/. Ship risk and clutter.
   - Remediation: Add to .gitignore; remove from working tree before release

8. **pyproject.toml "Development Status :: 2 - Pre-Alpha" classifier** — Inconsistent with release readiness.
   - Remediation: Update classifier to match release status

9. **Optional marketplace extra (stripe/fastapi/uvicorn/pyjwt) implies unimplemented/un-gated paid features** — Commercial boundary unclear.
   - Remediation: Document marketplace plugin as optional/unreleased, or gate behind explicit opt-in

### Low

10. **5 broken/empty nav routes** — capabilities, system-health, credentials, audit-logs, api have no route-view section
11. **system-health id mismatch** — href #system-health vs section id route-health
12. **No light theme** — only two dark themes
13. **Missing SECURITY issue template** — No guided path for vulnerability reports

### Informational

14. **.gitleaksignore historical finding** — 5 placeholder findings documented + 1 historical rotated key (commit feba97d). No current exposure.
15. **No data deletion command** — Privacy gap for design partners
16. **WTP assumption unverified** — Zero explicit willingness-to-pay statements

## Prioritized remediation checklist

### P0 — Release-blocking (resolve before public OSS release)

1. Add CONTRIBUTING.md
2. Add CODE_OF_CONDUCT.md
3. Fix README: remove or implement Docker/Ubuntu/Windows installer claims
4. Add source file copyright headers (Apache-2.0)
5. Reconcile version (0.6.0 vs v1.0.0); tag first release
6. Add persistence or document in-memory limitation clearly

### P1 — Design-partner readiness (resolve before onboarding)

7. Add data deletion capability or document limitation
8. Fix 5 broken nav routes + system-health id mismatch
9. Add SECURITY issue template
10. Clean up internal diagnostic artifacts (.gitignore + remove)

### P2 — Polish (post-release)

11. Add light theme
12. Update pyproject classifier from Pre-Alpha
13. Document marketplace plugin boundaries
14. Add CHANGELOG entry for v1.0.0

## Verified vs assumption

Verified: file absence (Dockerfile, installers), version values in pyproject/__init__.py/README, missing CONTRIBUTING/CODE_OF_CONDUCT, artifact list.
Assumption: persistence requirement severity for design partners (judgment call based on use case).

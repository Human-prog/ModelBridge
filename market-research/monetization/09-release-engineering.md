# 09 Release Engineering — ModelBridge

**Product:** ModelBridge — Local-first model provider connection and switching system for AI development tools.
**Current version:** 0.6.0
**Next target:** 1.0.0 (release candidate)
**Status:** Draft — preparing for commercial release
**Prepared:** 2026-12-04
**Source of truth:** `pyproject.toml` (version), `CHANGELOG.md` (changes), `src/` layout (package)

---

## 1. Versioning Strategy

ModelBridge uses Semantic Versioning (MAJOR.MINOR.PATCH), tracked in `pyproject.toml` and mirrored in `CHANGELOG.md` (Keep a Changelog format).

| Component | Meaning | Example trigger |
|-----------|---------|-----------------|
| **MAJOR** | Breaking changes to the public API / CLI | Changing the `modelbridge` CLI command shape, removing a contract field, changing config file schema |
| **MINOR** | New features, backward-compatible | New provider/platform adapter, new CLI command, new optional extra |
| **PATCH** | Bug fixes and security patches | Bug fix in transaction engine, credential store fix, dependency security patch |

**Current state:** `pyproject.toml` declares `version = "0.6.0"`. `CHANGELOG.md` already records 0.1.0–0.6.0 and an unreleased `1.0.0` release-candidate entry (loopback-first binding, transactional config, encrypted stores, Windows installer shortcuts).

**Version bump process:** Edit `version` in `pyproject.toml`, add a `CHANGELOG.md` entry under the new version, tag the commit `v<version>`, then build. No automated version-bumping script exists yet — see Build Scripts below.

---

## 2. Release Checklist

Status as of this writing (grounded in the actual repository):

| # | Item | Status | Evidence / notes |
|---|------|--------|------------------|
| 1 | Code Quality: code reviewed and tested | In progress | CODE_REVIEW.md exists; ruff + mypy + bandit configured in pyproject; ruff_errors.txt shows lint findings to clear before release |
| 2 | Build Validation: build passes all checks | Not verified | `pip install -e .` works (installer path); no CI release build executed yet |
| 3 | Package Validation: packages install and work | Partial | Windows `installer/install.bat` performs `pip install -e .`; editable install, not a redistributable package (wheel/sdist) |
| 4 | Dependency Checks: dependencies compatible | Partial | `requirements.lock` + `uv.lock` pin the transitive closure (69 packages); `pip-audit` in dev extras but no recent audit output on file |
| 5 | Test Report: all tests pass with good coverage | Partial | pytest run: large majority pass; `FAILED tests/integration/test_openai_compatible_live.py::TestRealLocalServer::test_switch_through_real_opencode_uses_the_endpoint_verbatim` (requires a real local OpenCode server — opt-in live test); several skips (live integration tests skip cleanly when services absent); `.coverage` present |
| 6 | Security Review: vulnerabilities checked | Partial | `SECURITY.md`, `SECURITY_SANDBOX.md` exist; bandit output files present (`bandit_out.txt`, `bandit_final.txt`, `bandit_check.txt`); gitleaks report present; no formal penetration test |
| 7 | License Inventory: licenses documented and compliant | Complete | `THIRD_PARTY_NOTICES.md` (generated 2026-12-03, v0.6.0): all permissive (MIT/BSD-3-Clause/Apache-2.0/PSF), no GPL/AGPL/LGPL, attribution guidance included |
| 8 | Documentation Review: docs updated and accurate | Partial | `README.md`, `AGENTS.md`, `DEPLOYMENT.md`, `SECURITY.md`, `CONTRIBUTING.md`, `CODE_REVIEW.md`, `docs/` exist; no public-facing website or customer FAQ yet (per 00-commercial-readiness-audit) |
| 9 | Changelog: updated with new changes | Complete | `CHANGELOG.md` maintained in Keep a Changelog format through 0.6.0 + 1.0.0 release-candidate draft |
| 10 | Release Notes: clear, concise release notes prepared | Not started | No standalone release-notes document exists yet |
| 11 | Upgrade Instructions: clear instructions for upgrading | Not started | No upgrade guide exists; `installer/uninstall.bat` exists for removal |
| 12 | Rollback Instructions: rollback plan | Partial | Transaction engine supports `rollback --list` / `rollback --backup <id>` with SHA-256 verification; no documented release-level rollback procedure |

---

## 3. Build Scripts

No single automated build/release script exists yet. The following are the real build/packaging artifacts in the repository:

| Artifact | Path | Purpose |
|----------|------|---------|
| Python package build | `pyproject.toml` | setuptools build backend, `src/` layout, console entry point `modelbridge = modelbridge.cli:main` |
| Windows installer | `installer/install.bat` | Prerequisite check, venv activation, `pip install -e .`, shortcut creation |
| Windows shortcuts | `installer/create_shortcuts.bat`, `create_shortcuts.ps1` | Create `.lnk` shortcuts (referenced in CHANGELOG 1.0.0 entry) |
| Windows uninstaller | `installer/uninstall.bat` | Complete removal |
| Ubuntu install | `install-ubuntu.sh` | Linux install script |
| Container image | `Dockerfile` | Multi-stage (builder/python:3.12-slim → runner/python:3.12-slim), non-root `modelbridge` user, loopback-only default bind, healthcheck on `:8765/api/status` |
| Systemd unit | `deploy/modelbridge.service` | Linux service definition |
| Compose | `docker-compose.yml` | Multi-container local run |

**Recommended build script (to be created):** `scripts/release.py` or a Makefile target performing: version bump → run ruff/mypy/pytest → `pip-audit` → build wheel + sdist (`python -m build`) → sign artifacts → tag `v<version>` → draft GitHub release. This does not exist yet and is a tracked open item below.

---

## 4. Package Validation

| Check | Method | Status |
|-------|--------|--------|
| Windows Installer | `installer/install.bat` on fresh Windows | Untested in this cycle — installer references `.venv` at `%INSTALL_DIR%.venv`, which must be pre-created |
| Clean Installation | Fresh system, `pip install -e .` | Works per installer design; not a wheel/sdist redistributable |
| Upgrade Path | Re-run installer over existing install | Not tested |
| Database Migration | Config/store migration (profiles.json, models.json) | Transaction engine provides versioned stores with backup/restore; no migration tooling documented |
| Configuration | Different config scenarios | Loopback-only default; `--allow-remote` opt-in for non-loopback; env vars `MODELBRIDGE_CONFIG_DIR`, `MODELBRIDGE_HOST`, `MODELBRIDGE_PORT`, etc. |

**Gap:** Package validation currently means an editable install (`pip install -e .`), not building/installing a wheel or sdist. A true release should build `dist/modelbridge-0.6.0-py3-none-any.whl` and `dist/modelbridge-0.6.0.tar.gz`, install from the wheel into a clean venv, and run `modelbridge status`.

---

## 5. Test Report

**Suite layout:** `tests/{contract,fixtures,integration,security,unit}`.

**Last observed run (pytest_counts.txt):**
- Large majority of tests pass (dots across 100%).
- **1 failure:** `tests/integration/test_openai_compatible_live.py::TestRealLocalServer::test_switch_through_real_opencode_uses_the_endpoint_verbatim` — requires a real local OpenCode server; an opt-in live integration test, not a unit failure.
- **Skips:** several live integration tests skip cleanly when services (Ollama/OpenCode) are absent — expected behavior.
- Coverage: `.coverage` file present; `coverage` configured with `branch = true`, source `modelbridge`.

**Test categories from the release plan:**
- Regression Tests — run via `pytest`; mostly green, one live-test failure noted above.
- Integration Tests — Ollama/OpenCode live tests (opt-in, skip cleanly); OpenClaw live suite (6 tests against real binary).
- Performance Tests — no benchmark suite configured (no `pytest-benchmark` in dev extras).
- Security Tests — `tests/security/` directory exists; bandit scans run separately.
- Compatibility Tests — CI matrix on Python 3.11–3.13 (per CHANGELOG 0.1.0 entry).

**Test command:** `pytest` (strict markers/config), dev extras: `pytest>=8.2`, `pytest-cov>=5.0`.

---

## 6. Security Review

| Check | Status | Evidence |
|-------|--------|----------|
| Vulnerability Scan | Partial | bandit configured in dev extras (`bandit>=1.7`); bandit output files present; no recent `pip-audit` output |
| Penetration Testing | Not done | No penetration test performed |
| Dependency Scanning | Partial | `pip-audit>=2.7` in dev extras; `requirements.lock` + `uv.lock` pin 69-package transitive closure |
| Code Review | Partial | `CODE_REVIEW.md` exists; ruff lint with security rules (`S`, `T20`, `B`, `S603` allowed in tests) |

**Notable built-in security controls:** loopback-only (`127.0.0.1`) API/dashboard binding by default; non-loopback requires explicit `--allow-remote`; credentials held in-memory only (never serialized to config); redacted JSONL audit log; SHA-256-verified transaction backups; encrypted credential/profile stores (unit-tested, not live-verified); non-root Docker user.

**Open item:** formal dependency audit (`pip-audit`) and a clean bandit run with zero findings before the 1.0.0 release.

---

## 7. License Inventory

**ModelBridge license:** Apache-2.0 (`LICENSE`).

**Inventory document:** `THIRD_PARTY_NOTICES.md` (generated 2026-12-03, v0.6.0).

| Category | Result |
|----------|--------|
| Open Source Licenses documented | Complete — core, crypto extra, marketplace extra, dev dependencies each listed with pinned/declared versions and licenses |
| Compliance Check | All permissive (MIT, BSD-3-Clause, Apache-2.0, PSF) |
| Attribution | Third-party notices document satisfies reproduction of copyright notices/disclaimers |
| Copyleft Check | No GPL, AGPL, or LGPL dependencies identified in the pinned lockfile |

Core dependencies: httpx (BSD-3), json5 (BSD-3), keyring (MIT/PSF), pydantic (MIT), platformdirs (MIT), rich (MIT), typer (MIT). All attribution-required.

---

## 8. Documentation Review

| Doc | Path | Status |
|-----|------|--------|
| User Documentation | `README.md` | Exists; covers install and basic usage |
| API Documentation | `docs/` | Exists; architecture/security/integration docs moved into `docs/` per CHANGELOG 0.3.0 |
| Installation Guide | `DEPLOYMENT.md`, `installer/` | Exists for dev install; no customer-facing installation guide |
| FAQ | None | No FAQ document exists |
| Changelog | `CHANGELOG.md` | Complete, Keep a Changelog format through 0.6.0 + 1.0.0 RC draft |

**Gap:** no public-facing website, marketing pages, or customer documentation portal (noted in 00-commercial-readiness-audit as required for commercial launch).

---

## 9. Release Testing

| Test | Status | Notes |
|------|--------|-------|
| Clean Installation | Not tested | Fresh-system install not executed in this cycle |
| Upgrade Test | Not tested | No upgrade-path test |
| Database Test | Partial | Transaction engine backup/restore with SHA-256 verification exists at operation level; no release-level DB compatibility test |
| Login/Logout | N/A (v1) | No independent auth system yet (per 00-commercial-readiness-audit); auth maps to CLI/backend authorization |
| Project Creation | N/A | Not a ModelBridge concept in v0.6.0 |
| Agent Registration | N/A | Not a ModelBridge concept in v0.6.0 |
| Context Transfer | Partial | Context/config switching via transaction engine; `switch` with dry-run/verify |
| Permission Enforcement | N/A | No per-user/team access control in v0.6.0 (enterprise feature) |
| Billing Test | N/A | No payment integration yet |
| Feature Entitlements | N/A | No entitlement system yet |
| Uninstallation | Partial | `installer/uninstall.bat` exists; not tested |
| Regression Suite | Partial | `pytest` mostly green; one live-test failure; skips are clean |

---

## 10. Release Notes (1.0.0 release candidate — draft)

Draft content for the 1.0.0 release, based on the `CHANGELOG.md` [1.0.0] entry:

**ModelBridge 1.0.0 — Release Candidate**

- Loopback-first local API and dashboard binding; non-loopback exposure requires explicit `--allow-remote` opt-in
- Transactional configuration changes with dry-run preview, byte-level backups, verification, and rollback
- Encrypted credential and profile stores with key rotation (unit-tested; not live-verified)
- Windows installer creates `.lnk` shortcuts via `create_shortcuts.bat`

This document should be expanded into full release notes (what's new, what's changed, breaking changes, upgrade steps) before the 1.0.0 release.

---

## 11. Upgrade Instructions

**Draft — not yet validated.**

1. Back up the configuration directory (`MODELBRIDGE_CONFIG_DIR`, default `<config_dir>`), including `profiles.json`, `models.json`, and any platform config files under management.
2. Review `CHANGELOG.md` for breaking changes between the installed version and 1.0.0.
3. Re-run the installer (`installer/install.bat` on Windows, `install-ubuntu.sh` on Ubuntu) or `pip install -U modelbridge==1.0.0` once a wheel is published.
4. Restart the API/dashboard: `modelbridge kill` then `modelbridge serve`.
5. Verify `modelbridge status` reports the expected platforms/providers.

**Rollback:** use `modelbridge rollback --list` to list backups and `modelbridge rollback --backup <id>` to restore a previous configuration through the transaction engine (SHA-256 verified). For package-level rollback, uninstall and reinstall the previous version.

---

## 12. Rollback Instructions (release level)

**Not yet documented.** A release rollback should cover:

1. **Package rollback:** uninstall current version, reinstall previous version from the archived wheel/sdist.
2. **Configuration rollback:** `modelbridge rollback --backup <id>` restores the last known-good config with SHA-256 verification and a safety backup of the replaced state.
3. **Data rollback:** restore `models.json`/`profiles.json` from pre-upgrade backups taken in step 1 of upgrade.

No documented release rollback runbook exists yet — tracked as an open item below.

---

## 13. Open Items / Blockers for 1.0.0 Release

| # | Item | Owner | Required for |
|---|------|-------|--------------|
| 1 | Create automated release script (version bump → lint/type/test → audit → build wheel+sdist → tag → draft release) | — | Build Validation, Package Validation |
| 2 | Clear ruff findings in `ruff_errors.txt`; clean bandit run | — | Code Quality, Security Review |
| 3 | Run `pip-audit` on the locked dependency tree | — | Dependency Checks, Security Review |
| 4 | Investigate/fix `test_openai_compatible_live.py` live-server failure or mark it opt-only | — | Test Report |
| 5 | Build wheel + sdist and install from wheel into clean venv; run `modelbridge status` | — | Package Validation |
| 6 | Test Windows installer on a clean system; test upgrade + uninstall | — | Package Validation, Release Testing |
| 7 | Write standalone Release Notes and Upgrade Instructions | — | Release Notes, Upgrade Instructions |
| 8 | Document release-level rollback runbook | — | Rollback Instructions |
| 9 | Add customer-facing docs (FAQ, installation guide, website) | — | Documentation Review (commercial launch gate per 00-commercial-readiness-audit) |

---

## 14. Release Decision

**v0.6.0:** Released 2026-10-16. Artifacts: source tree at tag `v0.6.0` (if tagged), `pyproject.toml` version 0.6.0, CHANGELOG entry.

**1.0.0 release candidate:** Drafted in CHANGELOG. Not yet releasable — open items #1–9 above must be addressed before tagging `v1.0.0`.

**Recommendation:** Treat 0.6.0 as the last pre-commercial release; resolve the open items, then cut 1.0.0 as the first commercial release candidate aligned with the hybrid open-core monetization model (see `07_monetization_strategy.md`).

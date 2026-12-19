# Versioning Decision — ModelBridge Phase 3.1

**Date:** 2026-12-03
**Author:** Lead Release Engineer / Product Reliability Engineer
**Status:** Decided (no tags pushed, no release created)

## 1. Source of Truth

The authoritative version is declared in exactly two places, and they agree:

| File | Version | Location |
|------|---------|----------|
| `pyproject.toml` | `0.6.0` | `[project] version` |
| `src/modelbridge/__init__.py` | `0.6.0` | `__version__` |

**Decision: `0.6.0` is the current, correct version.**

The `v1.0.0` string used in marketing materials and the report titles (`MarketBridge v1.0.0 Pre-Launch Readiness Audit`) is not present in any repository metadata. It appears in no source file, no pyproject, no `__init__.py`, no CHANGELOG entry, and no git tag. It must not be treated as the release version.

## 2. What Was Inspected

| Artifact | Finding |
|----------|---------|
| `pyproject.toml` | `version = "0.6.0"` |
| `src/modelbridge/__init__.py` | `__version__ = "0.6.0"` |
| `CHANGELOG.md` | `[Unreleased]` section is empty; `[0.6.0] - 2026-10-16` is the latest dated entry |
| `git tag --list` | No tags exist — no release has ever been tagged |
| `README.md` | "Current state: all 20 phases plus MB-2, MB-3 (version 0.6.0)" — consistent with code |
| Report titles (phase-3/) | Use `v1.0.0` — this is a report-label convention, not a repository version |

## 3. Versioning Strategy

ModelBridge adopts **Semantic Versioning (SemVer 2.0.0)** with the following rules:

- **MAJOR** (X.y.z): Breaking changes to contracts, CLI, or configuration format.
- **MINOR** (x.Y.z): Backward-compatible new features (new providers, platforms, commands).
- **PATCH** (x.y.Z): Backward-compatible bug fixes, docs, internal refactors.

Given the codebase is pre-1.0 and no public release has been made, the project remains in the `0.y.z` range. `0.6.0` is the current version. The next public release, when explicitly approved, should be `0.7.0` (a minor feature release: persistence documentation, community docs, README corrections) unless breaking changes are introduced, in which case it would be `1.0.0`.

## 4. Changes Required to Align Metadata

No version number needs to change — `0.6.0` is already consistent across `pyproject.toml` and `__init__.py`. The alignment work is documentary:

1. **`CHANGELOG.md`**: The `[Unreleased]` section at the top is empty. Populate it with the Phase 3.1 remediation work (docs, metadata, no code changes) so the next release has a clear entry point. Do not fabricate a `v1.0.0` entry.
2. **`README.md`**: Already states `(version 0.6.0)` — keep as-is; remove any lingering `v1.0.0` references if present in other docs.
3. **Git tags**: Do not create or push any tag. The first tag (`v0.6.0` or `v0.7.0`) is created only at release time with explicit approval.

## 5. What Was NOT Done

- No version number was bumped.
- No git tag was created or pushed.
- `v1.0.0` was not adopted as the release version (unsupported by repository metadata).
- No public release was made.

## 6. Files Affected (metadata only)

- `CHANGELOG.md` — populate `[Unreleased]` section with Phase 3.1 remediation summary.
- `market-research/phase-3.1/versioning_decision.md` — this document.

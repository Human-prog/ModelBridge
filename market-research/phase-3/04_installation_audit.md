# 04 — Installation and Developer Experience Audit

ModelBridge v1.0.0 Pre-Launch Readiness Audit
Role: developer experience specialist
Status: verified findings unless marked assumption. Installation is NOT claimed to work unless verified.

## Summary

Installation instructions exist (pip install -e .[dev], Python 3.11+) but cannot be verified as working from a clean clone: no clean-install test was performed, and README advertises Docker/Ubuntu/Windows installer paths that do not exist. The version mismatch (0.6.0 tooling vs v1.0.0 marketing) adds confusion. Primary risks for a new developer: missing Dockerfile/installer despite README claims, no verification that `modelbridge serve` works from clean install, and no troubleshooting section for first-run failures.

## Installation requirements

- Python 3.11 or later (README-verified, not independently verified from clean clone)
- pip, venv
- Optional: Ollama (for ollama provider), OpenAI-compatible local server (LM Studio/llama.cpp/vLLM), OpenCode, OpenClaw (for platform adapters — all optional for core switching)
- No cloud account, API key, or GitHub login required for local workflows (README-verified)

## Supported operating systems

- Windows: primary development platform (verified — host is Windows 11, modelbridge.exe v0.6.0 in Python312 Scripts)
- Linux: CI runs tests on Python 3.11-3.13, but install-ubuntu.sh does NOT exist despite README claiming it. Linux install path is unverified.
- macOS: ApplePlatformAdapter unit-tested (honest not_installed on non-Darwin), but no macOS install instructions. Unverified for end-user install.

## Dependency setup

- `python -m venv .venv` then `pip install -e ".[dev]"` (README)
- Runtime deps: httpx, json5, keyring, pydantic, platformdirs, rich, typer
- Dev deps: pytest, ruff, mypy, pip-audit, bandit
- Optional marketplace extra: stripe, fastapi, uvicorn, pyjwt
- Cannot verify: dependency resolution from clean clone (no install test performed)

## Environment configuration

- .env.example present with placeholders; no .env required
- MODELBRIDGE_ALLOW_REMOTE=1 for non-loopback
- Config under AppData/Local/modelbridge on Windows
- Credential vault stores references only

## Initial startup

- `modelbridge serve` starts API (8765) + dashboard (8766)
- Cannot verify from clean clone — running instance (PID 19240) was not started via normal CLI (no server.pid)
- `modelbridge status`, `modelbridge --version` documented

## First context snapshot

- `modelbridge models refresh` (live-tested against Ollama)
- `modelbridge models stored` / `models show`
- Verified live against real Ollama /v1 layer

## First context transfer

- `modelbridge switch --provider ollama --model qwen2.5-coder:7b --platform opencode --dry-run` then apply
- Transactional: preview, approval, backup, verify, rollback
- Verified live against real installations

## Error handling

- --diag flag, /health endpoint (HTTP 200 verified)
- Dry-run preview before changes
- Backup + SHA-256 verification + rollback on failure
- Secret guard prevents storing raw secrets
- "Unknown and unsupported are different answers, reported honestly"

## Troubleshooting documentation

- DEPLOYMENT.md (v0.6.0 checklist, 92/92 tests, loopback-only default)
- DIAGNOSE_*.md files (diagnostic guides)
- docs/PHASE_STATUS.md (authoritative capability state)
- docs/TESTING.md (how to run tests)
- No dedicated troubleshooting section for first-run failures

## Steps that could prevent a new user from running ModelBridge

1. README directs to Docker/docker-compose that don't exist — user may waste time looking for them
2. README directs to install-ubuntu.sh / install.bat that don't exist
3. Version 0.6.0 in tooling vs v1.0.0 in marketing — confusion about which to install
4. No verification that clean-install `pip install -e .[dev]` works
5. No macOS install path despite Apple adapter existing
6. Ollama/OpenCode/OpenClaw required for full functionality but not bundled

## Severity summary

| Severity | Count | Items |
|----------|-------|-------|
| High | 1 | README deployment/installer claims are false (blocks successful install) |
| Medium | 1 | Cannot claim installation works from clean clone (unverified); Version mismatch confusion |
| Low | 2 | No macOS install instructions; No dedicated first-run troubleshooting |
| Informational | 1 | Python 3.11+ requirement; local-first no-account-needed design |

## Verified vs assumption

Verified: README install instructions, dependency list, Python version requirement, live-tested model refresh/switch against Ollama.
Assumption: Clean-install works (not tested); macOS/Linux install paths work (not tested).

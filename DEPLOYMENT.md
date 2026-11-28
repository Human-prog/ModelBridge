# Modelbridge Deployment Checklist

## Pre-Deployment Verification

### Package Integrity
- [x] `pyproject.toml` - version 0.6.0, all dependencies listed
- [x] `src/modelbridge/observability/debug_tracer.py` - new content-free debug tracer
- [x] `src/modelbridge/cli.py` - --version/--debug/--diag CLI flags
- [x] `src/modelbridge/api/server.py` - deep /health endpoint
- [x] `tests/unit/test_api.py` - updated health endpoint test

### CLI Flag Verification (all exit 0)
- [x] `--version` → `modelbridge 0.6.0`
- [x] `--debug` → sets `MODELBRIDGE_DEBUG_ACTIONS=1 MODELBRIDGE_DEBUG_PIPELINE=1`
- [x] `--diag` → content-free diagnostics JSON
- [x] `--debug status` → works with any command
- [x] `--diag --debug` → combined flags work

### Health Endpoint Verification
- [x] `/health` returns `{status, service, version, checks:[...]}`
- [x] 5 checks: registry, audit_log, backups, disk, config_dir
- [x] Each check: `{name, status, detail}` with status in `ok/warning/error`
- [x] Content-free: no prompts, completions, secrets, transcripts, frames

### Test Suite
- [x] 92/92 unit tests pass
- [x] pytest-cov configured for coverage reporting
- [x] ruff linting configured

### Security
- [x] No hardcoded secrets or API keys
- [x] Loopback-only by default (`DEFAULT_HOST = "127.0.0.1"`)
- [x] Non-loopback binding requires explicit `--allow-remote` opt-in
- [x] Credential vault stores references only, never secret values
- [x] Audit log is content-free (metadata only)

### Debug Tracing
- [x] Disabled by default
- [x] Enabled via `MODELBRIDGE_DEBUG_ACTIONS=1` / `MODELBRIDGE_DEBUG_PIPELINE=1`
- [x] JSON Lines output to stderr
- [x] Content-free by design (no frames/audio/transcripts/prompts/secrets)

## Deployment Steps

1. Install dependencies: `pip install -e ".[dev]"`
2. Verify: `modelbridge --version` → `modelbridge 0.6.0`
3. Verify diagnostics: `modelbridge --diag` → content-free JSON
4. Verify health: Start server, `GET /health` → deep checks JSON
5. Run tests: `pytest tests/unit/ --tb=short -q` → 92/92 pass
6. Run lint: `ruff check src/ tests/` → clean

## Rollback

- Uninstall: `pip uninstall modelbridge`
- Restore from git: `git checkout <previous-commit>`

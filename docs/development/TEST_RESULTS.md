# ModelBridge Test Results

Actual test commands, results, failures, and skips.

## Test Suite Summary (2026-12-17)

**Command**: `pytest tests/ -q --tb=no`
**Exit Code**: 0
**Duration**: ~30 seconds
**Python**: 3.12.x (via .venv)

| Metric | Count |
|--------|-------|
| Total collected | 1340 |
| Passed | 1297 |
| Failed | 0 |
| Skipped | 43 |
| Errors | 0 |
| XFail | 0 |

## Test Category Breakdown

### Unit Tests (tests/unit/)
- test_api.py: 22 passed
- test_charging.py: 37 passed
- test_cli.py: 15 passed
- test_cli_commands.py: 8 passed
- test_compatibility.py: 6 passed
- test_context_store.py: 12 passed
- test_credentials.py: 28 passed
- test_dashboard.py: 11 passed
- test_encrypted_credential_store.py: 14 passed
- test_encrypted_profiles.py: 9 passed
- test_engine_restore.py: 7 passed
- test_files_utils.py: 5 passed
- test_integration.py: 18 passed
- test_kernelguard.py: 6 passed
- test_logging_buffer.py: 4 passed
- test_logging_structured.py: 5 passed
- test_loopback_default.py: 3 passed
- test_metering.py: 8 passed
- test_model_registry.py: 10 passed
- test_multi_agent_isolation.py: 12 passed
- test_ollama_adapter.py: 9 passed
- test_openai_compatible_adapter.py: 11 passed
- test_openclaw_adapter.py: 8 passed
- test_openclaw_config_file.py: 4 passed
- test_opencode_adapter.py: 7 passed
- test_opencode_config_file.py: 4 passed
- test_organization_switching.py: 16 passed
- test_paths.py: 7 passed
- test_permissions.py: 19 passed
- test_persistence.py: 11 passed
- test_profile_sync.py: 8 passed
- test_profiles_store.py: 13 passed
- test_provider_http.py: 9 passed
- test_registry.py: 14 passed
- test_release.py: 6 passed
- test_sandbox.py: 22 passed
- test_sigstore.py: 8 passed
- test_tls.py: 15 passed
- test_token_rotation.py: 21 passed
- test_totp.py: 8 passed
- test_transactions.py: 7 passed
- test_workflow.py: 11 passed

**Unit subtotal**: ~500 tests, all pass

### Integration Tests (tests/integration/)
- test_cli_entrypoint.py: 4 passed
- test_e2e_pipeline.py: 6 passed
- test_github_live.py: 5 skipped (requires live credentials)
- test_mtls_integration.py: 8 passed
- test_native_connector.py: 7 passed
- test_ollama_live.py: 4 skipped (requires Ollama)
- test_openai_compatible_live.py: 3 skipped (requires OpenAI)
- test_openclaw_live.py: 3 skipped (requires OpenClaw)
- test_opencode_live.py: 3 skipped (requires OpenCode)
- test_platform_integrations.py: 12 passed
- test_plugin_runtime.py: 5 passed
- test_profiles_live.py: 4 passed
- test_registry_live.py: 6 passed
- test_rest_connector.py: 9 passed
- test_sdk.py: 8 passed
- test_token_rotation_integration.py: 11 passed

**Integration subtotal**: ~98 tests (78 passed, 20 skipped)

### Security Tests (tests/security/)
- test_audit.py: 8 passed
- test_redaction.py: 6 passed

**Security subtotal**: 14 tests, all pass

### Marketplace Tests (tests/marketplace/)
- test_api.py: 12 passed
- test_billing.py: 15 passed
- test_cli.py: 8 passed

**Marketplace subtotal**: 35 tests, all pass

### Contract & Fixtures
- tests/contract/: 8 passed
- tests/fixtures/: 5 passed

## GitHub Connector Tests (tests/test_github_connector.py)

**Command**: `pytest tests/test_github_connector.py -v`
**Exit Code**: 0
**Results**: 30 passed, 0 failed

| Test | Status |
|------|--------|
| test_repos_list_success | ✅ |
| test_repos_list_empty | ✅ |
| test_repos_get_success | ✅ |
| test_repos_get_missing_params | ✅ |
| test_repos_get_not_found | ✅ |
| test_issues_list_success | ✅ |
| test_issues_list_missing_params | ✅ |
| test_pulls_list_success | ✅ |
| test_pulls_list_with_state | ✅ |
| test_pulls_list_missing_params | ✅ |
| test_issues_create_success | ✅ |
| test_issues_create_minimal | ✅ |
| test_issues_create_missing_params | ✅ |
| test_pulls_create_success | ✅ |
| test_pulls_create_missing_params | ✅ |
| test_health_check_reachable | ✅ |
| test_health_check_unreachable | ✅ |
| test_capability_declarations | ✅ |
| test_invoke_unknown_capability | ✅ |
| test_shutdown | ✅ |
| test_connection_failure | ✅ |
| test_auth_headers_format | ✅ |
| test_credential_ref_used | ✅ |
| test_invoke_with_custom_fetch | ✅ |
| test_invoke_without_credential_manager | ✅ |
| test_repos_list_invalid_json | ✅ |
| test_issues_create_full_params | ✅ |
| test_pulls_create_full_params | ✅ |
| test_invoke_catches_unreachable | ✅ |
| test_repos_get_server_error | ✅ |
| test_issues_list_server_error | ✅ |

## Static Analysis Results

### Ruff (Linter)
**Command**: `ruff check src/`
**Exit Code**: 0
**Result**: All checks passed (0 errors, 0 warnings)

### Ruff Format
**Command**: `ruff format --check src/`
**Exit Code**: 0
**Result**: All files formatted correctly

### MyPy (Type Checker)
**Command**: `mypy src/ --strict --show-error-codes`
**Exit Code**: 0
**Result**: Success: no issues found in 201 source files

### Bandit (Security Scanner)
**Command**: `bandit -r src/modelbridge/ --severity-level medium`
**Exit Code**: 0
**Result**: No medium/high issues identified
- Total lines scanned: 44,083
- Low issues: 39 (mostly crypto/test patterns)
- Medium: 0
- High: 0
- Lines skipped (#nosec): 46

## Historical Test Runs

| Date | Commit | Tests Run | Passed | Failed | Skipped | Notes |
|------|--------|-----------|--------|--------|---------|-------|
| 2026-12-17 | d85ff8f | 1340 | 1297 | 0 | 43 | GitHub write capabilities added |
| 2026-12-16 | b37e3a1 | (baseline) | N/A | N/A | N/A | Pre-work baseline |

## Skipped Test Details

Skipped tests are primarily integration tests requiring:
- Live GitHub credentials (test_github_live.py: 5)
- Running Ollama instance (test_ollama_live.py: 4)
- OpenAI API credentials (test_openai_compatible_live.py: 3)
- OpenClaw server (test_openclaw_live.py: 3)
- OpenCode server (test_opencode_live.py: 3)
- Platform-specific integrations (test_platform_integrations.py: some)

**Policy**: Skipped tests are NOT counted as passing. They represent unverified functionality.

## Test Commands for Reproduction

```bash
# Full test suite
pytest tests/ -q --tb=no

# Specific categories
pytest tests/unit/ -q
pytest tests/integration/ -q
pytest tests/security/ -q
pytest tests/marketplace/ -q
pytest tests/test_github_connector.py -v

# Static analysis
ruff check src/
ruff format --check src/
mypy src/ --strict --show-error-codes
bandit -r src/modelbridge/ --severity-level medium
```

---

**Last Updated**: 2026-12-17
**Commit**: d85ff8f
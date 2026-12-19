ModelBridge — Stage A Baseline Audit
=====================================

Read-only repository baseline. No source files were modified, deleted, or
installed during this audit.

Repository: C:/Users/Arega/Desktop/Projects/01 - High Priority Projects/Modelbridge

1. GIT STATE
------------

Branch: main
Current commit: b37e3a1 Fix CI lint: add per-file-ignores for root-level scripts
Working tree: 3 tracked files modified, 0 staged

Modified tracked files:
- src/modelbridge/api/server.py          (3920 lines removed; now 29 lines — see finding A-1)
- src/modelbridge/dashboard/__init__.py  (+173 lines light-theme CSS; pre-existing modification)
- src/modelbridge/integrations/__init__.py (+3 GitHub capabilities + github:write permission; pre-existing modification)

Untracked files: 50+ artifacts at root (helper scripts, reports, docs, test harnesses, scans) — see section 8.

2. PROJECT METADATA (pyproject.toml)
-------------------------------------

Name: modelbridge
Version: 1.0.0
Requires-Python: >=3.11,<3.15
Build backend: setuptools
Package layout: src/

Core dependencies:
  bcrypt>=0.9, httpx>=0.27, json5>=0.9.14, keyring>=25.7, pydantic>=2.7,
  platformdirs>=4.2, qrcode>=7.4, rich>=13.7, typer>=0.12

Optional dependency groups:
  dev: bandit, mypy, pip-audit, pytest, pytest-cov, ruff
  crypto: cryptography, argon2-cffi
  marketplace: fastapi, uvicorn[standard], stripe, pyjwt[crypto]
  auth: authlib, webauthn, jwcrypto
  sigstore: sigstore (python_version < '3.14')

Entry point: modelbridge = modelbridge.cli:main

mypy overrides with ignore_missing_imports (undeclared / optional deps):
  aegisforge.*, psutil, bcrypt, cryptography.*, opentelemetry.*,
  authlib.jose, authlib.oauth2.rfc6749, qrcode, yaml, win32cred,
  sigstore.verify.*, modelbridge.providers.sandbox,
  modelbridge.providers.adapter_sandbox

Pytest config: testpaths=["tests"], pythonpath=["."],
addopts="-q --strict-markers --strict-config"

Coverage config: branch=true, source=["modelbridge"], show_missing=true,
skip_covered=true

3. SOURCE TREE OVERVIEW
------------------------

201 Python files under src/modelbridge/, 89 under tests/.

src/modelbridge/ subpackages (27):
agents, api, auth, billing, capability, cli, communication, config,
context, contracts, core, dashboard, events, execution, integration,
integrations, logging, monitoring, observability, orchestration,
permissions, persistence, platforms, plugins, providers, release, sdk,
security, skill, utils, workflow, workspaces

tests/ subpackages:
contract, fixtures, integration, marketplace, security, unit

Note: src/modelbridge/integration/ (singular, 10 files) is the connector
framework base layer (ConnectorAdapter protocol, ConnectorRegistry,
REST/GraphQL/OpenAPI/MCP/native/plugin connector bases).
src/modelbridge/integrations/ (plural, 40 files) holds 37 concrete
connector implementations plus registry.py.

4. KEY ARCHITECTURE COMPONENTS
------------------------------

4.1 Contracts (src/modelbridge/contracts/connector_v1.py)
   ConnectorDescriptor, ConnectorCapability, ConnectorHealth,
   ConnectorCallResult, ConnectorManifest, ConnectorType (REST/GRAPHQL/
   OPENAPI/MCP/NATIVE/PLUGIN), AuthScheme (NONE/API_KEY/OAUTH2/KEYRING/
   CREDENTIAL_REF), CapabilityState (SUPPORTED/PARTIAL/UNKNOWN/UNSUPPORTED).
   All are Pydantic BaseModels with extra="forbid".

4.2 Connector framework (src/modelbridge/integration/connectors.py)
   ConnectorAdapter (@runtime_checkable Protocol), ConnectorRegistry
   (register/get/descriptor/health/all/find_capability/refresh_health/
   shutdown_all), ConnectorError/ConnectorNotFoundError/
   DuplicateConnectorError/ConnectorUnreachableError.

4.3 Concrete connectors (src/modelbridge/integrations/)
   37 connector classes, each implementing ConnectorAdapter:
   discover() -> ConnectorDescriptor, health_check() -> ConnectorHealth,
   list_capabilities() -> list[ConnectorCapability],
   invoke(capability_id, params) -> ConnectorCallResult, shutdown().
   All use credential_ref-based auth (no raw credentials stored), injectable
   fetch callable for testability, and redaction of secrets in errors.

   Connectors imported eagerly in integrations/__init__.py (lines 10-51):
   anthropic, asana, aws, azure, bamboohr, bitbucket, canva, cloudflare,
   datadog, discord, dropbox, figma, gcp, github, gitlab, google_workspace,
   gusto, hubspot, jira, linear, mailchimp, mixpanel, newrelic, notion,
   ollama, openai, paypal, quickbooks, salesforce, sendgrid, shopify, slack,
   stripe, supabase, trello, vercel, zoom

   _CONNECTOR_CLASSES maps 38 integration IDs to classes (lines 232-270).
   build_tier1/2/3/4_registry() functions build tiered registries.

4.4 API authorization entry point (src/modelbridge/api/server.py)
   CRITICAL FINDING: This file was reduced from ~3,950 lines to 29 lines.
   It now contains only a module-level function `invoke_connector(self, ...)`
   with NO imports, NO class definition, and references to undefined names
   (Any, NotFoundError, Scope, ConnectorCallResult, self._connector_registry,
   self._request_context, self._check_connector_permission).
   Importing this module succeeds (def at module level is valid Python) but
   calling invoke_connector() raises NameError. This appears to be a
   broken/truncated file requiring investigation.

4.5 Capability execution gateway (src/modelbridge/execution/gateway.py)
   CapabilityExecutionService (475 lines):
   - Identity validation: actor required, never trusted from request body
   - Context validation: project/agent existence and permission via
     business.py functions (default deny)
   - Permission authorization: AuthorizationEngine.check_authorization()
     (ALLOW/ASK/DENY, fail closed)
   - Capability resolution: CapabilityCatalog.find()
   - Disabled integration guard: checks IntegrationRegistry.list_all()
   - Input validation: against capability.input_schema
   - Handler invocation: from self._handlers registry
   - Audit logging: append-only via services.audits.log, values redacted
   - Returns OperationResult for every outcome (never raises for expected
     failures; handler errors captured as FAILURE)

4.6 Authorization engine (src/modelbridge/permissions/__init__.py)
   Permission enum: ALLOW/ASK/DENY
   Scope enum: READ/WRITE/ADMIN/CREDENTIAL/NETWORK/EXECUTE
   AuthorizationRequest (action, scopes, caller, context)
   ApprovalRecord (request, decision, approved_by, approved_at, expires_at, revoked)
   AuthorizationEngine: register_policy(), check_authorization() (policy
     first, then default: ASK for CREDENTIAL/ADMIN/EXECUTE/WRITE, ALLOW for
     READ), authorize() (raises PermissionError for DENY/ASK),
   approve_request(), revoke_approval(), get_approvals()
   Also includes read-only posture diagnostics (filesystem, network, OS
   interface) — no kernel driver, no malware guarantee.

4.7 Capability catalog (src/modelbridge/capability/__init__.py)
   BuiltinCapability, CapabilityCatalog, singleton catalog instance.
   Built-ins: connector.list, connector.health, capability.search,
   permission.check. register_connector_capability() for external connectors.

4.8 Business/project context (src/modelbridge/business.py)
   Models: Account, Organization, Business, Project (dataclasses with UUID
   IDs, status, relationships). Business has projects dict; Organization has
   businesses dict; Account has organizations dict.
   Module-level state: current_business_id, current_project_id,
   current_organization_id, agent_business_permissions (default deny).
   Functions: switch_organization(), get_organization_context(),
   force_clear_context(), validate_business_access(), sanitize_business_id(),
   set_active_context(), clear_active_context(),
   is_agent_permitted_for_business(), is_agent_permitted_for_project(),
   set_organization_context(), clear_organization_context(),
   is_organization_permitted().
   STUB FUNCTIONS (return None, exported in __all__, zero callers):
   get_active_business(), get_active_project(), get_active_organization()

4.9 Credential management (src/modelbridge/security/)
   securecore.py (452 lines):
   - CredentialStore ABC (store/get/rotate/delete, vault_available property)
   - KeyringVault: keyring.get_keyring() backend; Windows Credential Locker,
     macOS Keychain, Linux Secret Service. service="modelbridge",
     username=reference ID. Raises VaultUnavailableError when FailKeyring.
   - FallbackCredentialStore: in-memory dict, secrets lost on process exit,
     get_credential() POPS (consumes) the secret after one read.
   - _keyring_backend_functional(): throwaway set/get/delete round-trip probe
     to detect non-functional keyring backends (Windows headless/VM).
   - get_securecore(): singleton, prefers keyring vault, falls back to
     in-memory if keyring unavailable or non-functional.
   - EncryptedCredentialStore: AEGISFORGE-X envelope encryption wrapper.
   - EncryptedCredentialStore: AEGISFORGE-X envelope encryption wrapper.

   credentials.py (386 lines):
   - CredentialManager: store/get/rotate/delete/revoke with audit logging,
     production_mode (refuses FallbackCredentialStore in production),
     AEGISFORGE-X encrypted wrapper option. Never logs raw secrets.

   credential_broker.py (557 lines):
   - CredentialBroker: policy-based access, TTL, one-time use, audit entries.
   - VaultBackend protocol with InMemoryVaultBackend, WindowsCredentialManagerBackend
     (win32cred.CredRead/CredWrite/CredDelete/CredEnumerate),
     LinuxKeyringBackend (NotImplementedError stub).

5. TEST INVENTORY
-----------------

tests/unit/ (39 files): test_api, test_charging (37 tests), test_cli*,
test_compatibility, test_context_store, test_credentials,
test_dashboard, test_encrypted_credential_store, test_encrypted_profiles,
test_engine_restore, test_files_utils, test_integration, test_kernelguard,
test_logging_*, test_loopback_default, test_metering,
test_model_registry, test_multi_agent_isolation, test_ollama_adapter,
test_openai_compatible_adapter, test_openclaw_adapter, test_openclaw_config_file,
test_opencode_adapter, test_opencode_config_file, test_organization_switching,
test_paths, test_permissions, test_persistence, test_profile_sync,
test_profiles_store, test_provider_http, test_registry, test_release,
test_sandbox, test_sigstore, test_sso_branding, test_tls,
test_token_rotation, test_totp, test_transactions, test_workflow

tests/integration/ (20 files): test_cli_entrypoint, test_e2e_pipeline,
test_github_live, test_mtls_integration, test_native_connector,
test_ollama_live, test_openai_compatible_live, test_openclaw_live,
test_opencode_live, test_platform_integrations, test_plugin_runtime,
test_profiles_live, test_registry_live, test_rest_connector, test_sdk,
test_token_rotation_integration

tests/security/ (2 files): test_audit, test_redaction
  — NO tests for: WebAuthn, OIDC, sandbox, credential_broker, sigstore,
    keyring, tls, token_rotation, permissions (test_permissions is in unit/)

tests/marketplace/ (3 files): test_api, test_billing, test_cli

tests/contract/ and tests/fixtures/ also present.

6. KNOWN GAPS AND ISSUES
-------------------------

A-1. api/server.py is broken/truncated (29 lines, no imports/class).
     This is the centralized connector authorization entry point per the
     directive. Cannot verify authorization without fixing or replacing it.

A-2. integrations/__init__.py eagerly imports all 37 connector classes at
     module load. Importing modelbridge.integrations.registry (done by
     gateway.py:52) transitively executes __init__.py, loading all connectors
     at startup. This is import-time/memory bloat for a local-first tool.

A-3. aegisforge is used by 6 files (encrypted_profiles.py, profile_sync.py,
     packages.py, aegisforge_adapter.py, securecore.py, security/__init__.py)
     but is NOT declared in pyproject.toml — only covered by mypy override.
     Clean install would fail on `import modelbridge.security`.

A-4. jwcrypto is declared in [project.optional-dependencies] auth but has
     zero usage in src/ (grep exit=1). Declared but unused.

A-5. psutil, opentelemetry, win32cred, yaml are all lazy/optional, undeclared
     in pyproject.toml, covered by mypy overrides. All have graceful
     degradation (try/except or platform guards).

A-6. stripe is declared in marketplace optional group. integrations/stripe.py
     and plugins/marketplace/api.py use it (conditional import in api.py).
     billing/charging.py references stripe_* field names but does NOT import
     stripe module.

A-7. Three stub functions in business.py return None, are exported in
     __all__, but have zero callers. get_active_business/get_active_project/
     get_active_organization.

A-8. tests/security/ has only 2 files (test_audit, test_redaction). Missing
     dedicated tests for WebAuthn, OIDC, sandbox, credential_broker, sigstore,
     keyring, tls, token_rotation.

A-9. Two parallel billing systems: src/modelbridge/billing/charging.py
     (Stripe-shaped field names, no stripe import, 37 test_charging tests)
     and src/modelbridge/plugins/marketplace/billing.py (file-based JSON store,
     plan catalog, FastAPI routes). Overlapping domain, no code sharing.

A-10. 12 root helper scripts (all untracked, hardcoded Windows paths, zero
      importers) plus security/sandbox.py.bak (untracked, 36KB, unreferenced).
      2 test harnesses (verify_connectors_e2e.py, verify_integrations_e2e.py)
      are untracked but have test value.

A-11. plugins/__init__.py does NOT exist — plugins is a namespace package.
      plugins/marketplace/__init__.py exists. Partial namespace package.

7. CONNECTOR READINESS (revalidated count)
------------------------------------------

37 connector classes imported in integrations/__init__.py.
38 entries in _CONNECTOR_CLASSES.

Connector capability declarations (from tier descriptors):
- Tier 1: github (now incl. writes: pulls.list, issues.create, pulls.create),
  google_workspace, notion, ollama, openai, slack, stripe, supabase, vercel
- Tier 2: asana, discord, + others

Each connector declares CapabilityState.UNKNOWN by default (per contracts).
No connector has verified_at timestamp set. None are marked SUPPORTED.

Status per directive definitions (Planned/In development/Implemented/Tested/
Verified/Available): All connectors are at most "Implemented" (code exists,
capabilities declared). None are "Tested" or "Verified" — no end-to-end
verification timestamps, no health check baselines.

8. UNTRACKED ARTIFACTS (root, 50+ items)
-----------------------------------------

Helper scripts (12, all untracked, zero importers, hardcoded Windows paths):
fix_switch.py, add_org_switching.py, fix_email.py, replace_org.py,
replace_org2.py, update_bs.py, modify_org.py, update_version.py,
add_authenticate.py, phase8_start.py, verify_connectors_e2e.py,
verify_integrations_e2e.py

Also untracked: test_import.py, test_import_fixed.py,
security/sandbox.py.bak (36,726 bytes, unreferenced), 20+ .md docs,
bandit-report*.json/txt, gitleaks-report*.json, mypy_out.txt, pytest_out.txt,
ruff_err*.txt through ruff_err6.txt, ruff_errors.txt, ruff_out.txt,
lint.log, mypy.log, mypy_ci.log, out.txt, test_output.txt, test_run.txt,
pip_list.txt, gl.txt, gl_output.txt, modelbridge.service, modelbridge.bat,
itzamna-bandit-report.json, logs_125771090575/, market-research/,
dashboard-redesign/node_modules/, frontend/, site/, build/, .mypy_cache/,
.pytest_cache/, .ruff_cache/, .venv/, .coverage

9. SECURITY POSTURE
-------------------

- Default-deny authorization: is_agent_permitted_for_business/project return
  False when no permissions set (empty sets = no access).
- AuthorizationEngine: DENY/ASK/ALLOW, ASK for CREDENTIAL/ADMIN/EXECUTE/WRITE
  scopes, ALLOW for READ only.
- Credentials: never stored as raw values; opaque reference IDs via keyring;
  production_mode refuses in-memory fallback; AEGISFORGE-X envelope option.
- Audit: CredentialManager audits all operations; gateway audits all
  capability executions with redaction; credential_broker audits all requests.
- Secrets in errors: connectors use contains_likely_secret() to redact
  exception messages; gateway _redact_value() sanitizes audit metadata.
- Business/isolation: current_* module-level state, switch_organization
  clears context before setting (no stale context), validate_business_access,
  agent_business_permissions default deny.
- No plaintext fallback storage in production (CredentialManager refuses
  FallbackCredentialStore when production_mode=True).

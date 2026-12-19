ModelBridge — Stage A Master Development Audit
==============================================

Consolidated read-only audit covering all 10 development objectives and
architecture audit items A-F. No source files were modified.

Repository: C:/Users/Arega/Desktop/Projects/01 - High Priority Projects/Modelbridge
Git branch: main
Git commit: b37e3a1 Fix CI lint: add per-file-ignores for root-level scripts

See docs/development/BASELINE_AUDIT.md for the raw baseline details.

----------------------------------------------------------------------
OBJECTIVE 1 — CENTRALIZED CONNECTOR AUTHORIZATION
----------------------------------------------------------------------

FINDING: The reported implementation in api/server.py does not exist in a
working state.

Evidence:
- src/modelbridge/api/server.py was reduced from ~3,950 lines (HEAD) to 29
  lines in the working tree.
- The remaining 29 lines contain only a module-level function
  `invoke_connector(self, connector_id, data)` with:
    * NO imports (Any, NotFoundError, Scope, ConnectorCallResult undefined)
    * NO class definition (self is unbound)
    * References to self._connector_registry, self._request_context,
      self._check_connector_permission — none defined in this file
- Importing the module succeeds, but calling invoke_connector() raises
  NameError at runtime.

Where connector authorization logic DOES exist:

1. src/modelbridge/execution/gateway.py — CapabilityExecutionService.execute_capability()
   Full end-to-end authorization path:
     a. Identity validation: actor required, rejected if blank
     b. Context validation: project/agent existence + permission via
        business.py (default deny: agent_business_permissions)
     c. Permission authorization: AuthorizationEngine.check_authorization()
        (ALLOW/ASK/DENY, fail closed; DENY → REFUSED result, ASK → REFUSED
         with user_action_required=True)
     d. Capability resolution: CapabilityCatalog.find() (must be SUPPORTED)
     e. Disabled integration guard: IntegrationRegistry.list_all()
     f. Input validation against capability.input_schema
     g. Handler invocation from self._handlers registry
     h. Audit logging via services.audits.log with redacted values
     i. Returns OperationResult for every outcome

2. src/modelbridge/permissions/__init__.py — AuthorizationEngine
   - Permission enum: ALLOW / ASK / DENY
   - Scope enum: READ / WRITE / ADMIN / CREDENTIAL / NETWORK / EXECUTE
   - Policy-first: registered action → (decision, required_scopes)
     If required_scopes not subset of request.scopes → DENY
   - Default: CREDENTIAL/ADMIN/EXECUTE/WRITE → ASK; READ → ALLOW
   - authorize() raises PermissionError for DENY/ASK; records decision

3. src/modelbridge/api/server.py — SUPPOSED to be the centralized connector
   authorization entry point but is currently broken (see finding above).
   The `invoke_connector` function body references:
   - self._connector_registry.get(connector_id) → NotFoundError if missing
   - Capability-based scope determination (hardcoded GitHub capabilities:
     github.repos.list/get/issues.list/pulls.list → Scope.READ;
     github.issues.create/pulls.create → Scope.WRITE)
   - self._request_context.principal → authenticated principal
   - self._check_connector_permission(adapter, capability, scopes, principal)
   - adapter.invoke(capability, input_data)

Gap: api/server.py must be restored or replaced before centralized connector
authorization can be verified. The gateway.py path provides a working
reference implementation but is not wired to the API server entry point.

Provider-specific hardcoding: gateway.py has no provider-specific hardcoding
(it uses catalog + registry). api/server.py's invoke_connector has hardcoded
GitHub capability→scope mappings (a violation of "no provider-specific
hardcoding").

RECOMMENDATION: Restore api/server.py as a thin API layer that delegates to
the existing CapabilityExecutionService + AuthorizationEngine, removing the
hardcoded GitHub scope mappings. Do not create a parallel authorization
system.

----------------------------------------------------------------------
OBJECTIVE 2 — REGRESSION TESTING BASELINE
----------------------------------------------------------------------

NOT YET EXECUTED. Test commands have not been run in this session.

Test inventory:
- tests/unit/ : 39 files (test_api, test_charging=37 tests, test_metering,
  test_organization_switching, test_permissions, test_credentials,
  test_sandbox, test_sigstore, test_tls, test_token_rotation, test_totp,
  test_dashboard, test_multi_agent_isolation, etc.)
- tests/integration/ : 20 files (test_github_live, test_platform_integrations,
  test_mtls_integration, test_rest_connector, test_native_connector,
  test_e2e_pipeline, etc.)
- tests/security/ : 2 files only (test_audit, test_redaction)
- tests/marketplace/ : 3 files (test_api, test_billing, test_cli)
- tests/contract/ and tests/fixtures/ also present

Pytest config: testpaths=["tests"], pythonpath=["."],
addopts="-q --strict-markers --strict-config"

Planned test run:
  pytest           (full suite)
  ruff check       (lint)
  mypy             (type check, files=["src"])

RECOMMENDATION: Run the full test suite, ruff, and mypy to establish the
baseline. Record exact exit codes, pass/fail/skip counts. Do not classify
skipped as passing.

----------------------------------------------------------------------
OBJECTIVE 3 — WINDOWS CREDENTIAL PERSISTENCE
----------------------------------------------------------------------

ARCHITECTURE (three layers):

Layer 1 — src/modelbridge/security/securecore.py:
- KeyringVault: keyring.get_keyring() → Windows Credential Locker (WinVault),
  macOS Keychain, Linux Secret Service. service="modelbridge",
  username=reference ID.
- _keyring_backend_functional(): throwaway set/get/delete round-trip probe.
  Detects non-functional keyring backends (Windows headless/VM).
- get_securecore(): singleton. Prefers keyring vault. Falls back to
  FallbackCredentialStore if keyring unavailable OR non-functional.
- FallbackCredentialStore: in-memory dict. get_credential() POPS (consumes)
  the secret after one read. Secrets lost on process exit.
- EncryptedCredentialStore: AEGISFORGE-X envelope encryption wrapper.

Layer 2 — src/modelbridge/security/credentials.py:
- CredentialManager: store/get/rotate/delete/revoke with audit logging.
- production_mode=True (default): refuses FallbackCredentialStore —
  production requires OS-native vault. No plaintext fallback.
- Never logs raw secrets. Audit events record purpose + reference only.

Layer 3 — src/modelbridge/security/credential_broker.py:
- CredentialBroker: policy-based access, TTL, one-time use, audit entries.
- WindowsCredentialManagerBackend: win32cred.CredRead/CredWrite/CredDelete/
  CredEnumerate with target prefix "ModelBridge/".
- LinuxKeyringBackend: NotImplementedError stub.
- InMemoryVaultBackend: for testing.

KNOWN ISSUE: "CredWrite — WinError 8" was reported in a previous runtime
investigation. WinError 8 = ERROR_NOT_ENOUGH_MEMORY. This can occur when
Windows Credential Locker is unavailable in headless/VM environments.
The code handles this: get_securecore() detects non-functional keyring via
the round-trip probe and falls back to in-memory. CredentialManager with
production_mode=True would refuse the fallback (raising VaultUnavailableError).

Persistence across restarts:
- KeyringVault: YES (OS-native vault persists across reboots)
- FallbackCredentialStore: NO (in-memory, lost on process exit)
- CredentialBroker with Windows backend: YES (win32cred persists)

Credential isolation: credential_broker.py policies use requester_id and
credential_id scoping. CredentialManager does NOT have business/agent
scoping — that would need to be added at the CredentialManager layer or via
the broker's policy system.

RECOMMENDATION: Document credential lifecycle (store → retrieve → restart →
retrieve → revoke → verify failure). Test with keyring available and
unavailable. Do not introduce plaintext fallback.

----------------------------------------------------------------------
OBJECTIVE 4 — STANDARDIZE THE CONNECTOR FRAMEWORK
----------------------------------------------------------------------

Two parallel connector systems exist:

System A — src/modelbridge/integration/ (singular, framework base):
- ConnectorAdapter (@runtime_checkable Protocol): connector_id, display_name,
  connector_type, discover(), health_check(), list_capabilities(), invoke(),
  shutdown()
- ConnectorRegistry: register/get/descriptor/health/all/find_capability/
  refresh_health/shutdown_all

System B — src/modelbridge/integrations/ (plural, 37 concrete connectors):
- Each implements ConnectorAdapter structurally (no inheritance from a base
  class — duck typing via Protocol)
- All use credential_ref auth, injectable fetch, secret redaction in errors
- All declare CapabilityState.UNKNOWN (none verified SUPPORTED)

Standard contract elements present in all 37 connectors:
- Identity: connector_id, display_name, connector_type, version="1.0.0"
- Authentication: AuthScheme.CREDENTIAL_REF, credential_ref parameter
- Capabilities: list_capabilities() returns ConnectorCapability list with
  name, interface, description, credential_ref, scopes, state, task_scope,
  input_schema, output_schema, metadata
- Lifecycle: discover(), health_check(), invoke(), shutdown()
- Governance: credential_ref (no raw secrets), health checks, shutdown

Missing from the standard contract:
- No explicit versioning beyond "1.0.0" hardcoded
- No enabled/disabled flag on connector itself (IntegrationDescriptor has
  enabled but ConnectorDescriptor does not)
- No business/project scoping on connectors (ConnectorManifest has
  project_access set)
- No capability input/output schema enforcement at connector level (schemas
  are declared but not validated by connectors)

RECOMMENDATION: Document the ConnectorAdapter protocol as the standard.
Future connectors should implement the protocol. The 37 existing connectors
already conform structurally.

----------------------------------------------------------------------
OBJECTIVE 5 — INTEGRATION CATALOG
----------------------------------------------------------------------

37 connector classes, 38 _CONNECTOR_CLASSES entries, tiered descriptors
(tier1/tier2/tier3/tier4 via build_tier*_registry()).

Tier 1 (from _tier1_descriptors()):
- github: capabilities incl. pulls.list, issues.create, pulls.create
  (write added via recent modification), permissions: integrations:read,
  github:read, github:write
- google_workspace: read only
- notion: read only (search, pages, databases)
- ollama: auth_scheme="none" (loopback)
- openai: read only
- slack: read + write
- stripe: read only (customers.list/get/create)
- supabase: read only
- vercel: read only

Tier 2+: asana, discord, + 30 more (aws, azure, bitbucket, canva, datadog,
figma, gcp, gitlab, gusto, hubspot, jira, linear, mailchimp, mixpanel,
newrelic, paypal, quickbooks, salesforce, sendgrid, shopify, trello, zoom)

Status per directive definitions:
- All 37: "Implemented" (code exists, capabilities declared)
- None: "Tested" (no verified_at, no health check baselines, no e2e tests
  per connector except test_github_live which uses mocked fetch)
- None: "Verified" or "Available"

Catalog metadata available per connector:
- Provider ID (connector_id), name (display_name), category
  (integration_type from descriptor), auth_scheme, capabilities,
  permissions, config_schema
- Missing: documentation location per connector, test coverage per connector,
  known limitations, health status

RECOMMENDATION: Build INTEGRATION_CATALOG.md from the actual tier descriptors
and _CONNECTOR_CLASSES. Mark all as "Implemented" — none qualify as Tested/
Verified/Available without evidence.

----------------------------------------------------------------------
OBJECTIVES 6-8 — CLOUDFLARE / NOTION / FIGMA CONNECTORS
----------------------------------------------------------------------

All three exist and are implemented following the same pattern:

Cloudflare (src/modelbridge/integrations/cloudflare.py, 266 lines):
- connector_id="cloudflare-rest", base_url="https://api.cloudflare.com/client/v4"
- Capabilities: cloudflare.zones.list, cloudflare.dns.list, cloudflare.dns.create
- Auth: credential_ref (Bearer token)
- All network via injectable fetch
- Secrets redacted in error messages
- Health check: GET /user

Notion (src/modelbridge/integrations/notion.py, 254 lines):
- connector_id="notion-rest", base_url="https://api.notion.com/v1"
- Capabilities: notion.search, notion.pages.get, notion.databases.list
- Auth: credential_ref (Bearer + Notion-Version: 2022-06-28)
- Health check: GET /users/me

Figma (src/modelbridge/integrations/figma.py, 255 lines):
- connector_id="figma-rest", base_url="https://api.figma.com/v1"
- Capabilities: figma.files.get, figma.files.nodes, figma.files.images
- Auth: credential_ref (X-Figma-Token header)
- Health check: GET /files/me

None are registered as Tested or Verified. None have business/project context
scoping at the connector level (scoping is enforced at the gateway layer via
business.py functions).

No duplication needed — all three exist. Work needed: tests, documentation,
business-context integration, verification.

----------------------------------------------------------------------
OBJECTIVE 9 — BUSINESS-AWARE INTEGRATION ISOLATION
----------------------------------------------------------------------

IMPLEMENTED in business.py and gateway.py:

business.py:
- Account → Organization → Business → Project hierarchy (dataclasses)
- Module-level state: current_business_id, current_project_id,
  current_organization_id, agent_business_permissions (default deny)
- switch_organization(): clears context first, then sets (no stale context)
- validate_business_access(): checks current business context
- is_agent_permitted_for_business(): default deny (empty set = no access)
- is_agent_permitted_for_project(): default deny
- STUBS: get_active_business(), get_active_project(), get_active_organization()
  all return None, exported in __all__, zero callers

gateway.py (_validate_context):
- Validates project exists via services.projects.get_project()
- Validates agent belongs to project
- Checks agent business permission against current_business_id (default deny)
- Checks agent project permission against current_project_id (default deny)

Isolation enforcement points:
1. Gateway context validation (server-side, before execution)
2. AuthorizationEngine (ALLOW/ASK/DENY, fail closed)
3. CredentialManager (no business scoping yet — gap)
4. Integration registry (disabled integration guard)

Gap: get_active_* stubs return None. Credentials lack business/agent scoping
at the CredentialManager layer.

RECOMMENDATION: Implement get_active_business/get_active_project/
get_active_organization to return the module-level state objects (or look up
from a store). Add business/agent scoping to credentials. Tests already exist
in test_organization_switching.py.

----------------------------------------------------------------------
OBJECTIVE 10 — FIRST COMPLETE AI WORKFLOW
----------------------------------------------------------------------

NOT IMPLEMENTED. No workflow definition exists in src/modelbridge/workflow/
beyond what's in the directory listing (workflow package exists but contents
not inspected in detail).

Available building blocks for a workflow:
- Business/project context (business.py)
- Agent permissions (is_agent_permitted_for_business/project)
- Connector authorization (gateway.py CapabilityExecutionService)
- Credential references (credentials.py CredentialManager)
- Audit logging (services.audits.log)
- Human approval (AuthorizationEngine ASK decision → approve_request())

Proposed read-only workflow using GitHub connector:
1. switch_organization(business_id, project_id)
2. Resolve capabilities via CapabilityCatalog / ConnectorRegistry
3. Agent requests github.repos.list via gateway.execute_capability()
4. Gateway authorizes (Scope.READ), validates context, invokes handler
5. Handler calls GitHubConnector.invoke("github.repos.list", params)
6. Result audited, returned as OperationResult

No parallel authorization system needed — use existing AuthorizationEngine.

----------------------------------------------------------------------
ARCHITECTURE AUDIT ITEM A — DEPENDENCY INTEGRITY
----------------------------------------------------------------------

A.1 aegisforge: USED but UNDECLARED
  Used by: encrypted_profiles.py:20, profile_sync.py:27/184,
           packages.py:29, aegisforge_adapter.py:32-48,
           securecore.py:39-41, security/__init__.py:27
  Declared: NOT in pyproject.toml (only mypy override ignore_missing_imports
  for aegisforge.*)
  Risk: Clean install fails on `import modelbridge.security`.
  Action: Verify actual distribution name on PyPI, then add to core deps.

A.2 jwcrypto: DECLARED but UNUSED
  Declared: [project.optional-dependencies] auth → "jwcrypto>=1.5"
  Usage: zero matches in src/ (grep exit=1)
  authlib used by auth/oidc.py; webauthn by auth/webauthn.py; jwcrypto by nothing.
  Action: Remove from auth group.

A.3 psutil: USED, optional, undeclared
  Used by: cli/shared.py:182-195, monitoring/__init__.py:17-21,
           platforms/apple/adapter.py:100-102 (all try/except)
  Declared: NOT in pyproject.toml (mypy override only)
  Action: Add to optional group (e.g. monitoring) or keep undeclared.

A.4 opentelemetry: USED, optional, undeclared
  Used by: context/otel.py:50-91 (try/except, no-op fallback)
  Declared: NOT in pyproject.toml (mypy override only)
  Action: Add to optional group (tracing/observability).

A.5 win32cred: USED, Windows-only, undeclared
  Used by: credential_broker.py:151-195 (platform-guarded)
  Declared: NOT in pyproject.toml (mypy override only)
  Action: Add to Windows optional group.

A.6 yaml: USED, optional, undeclared
  Used by: sandbox_policy.py:66-69,227-230 (lazy, inside functions)
  Declared: NOT in pyproject.toml (mypy override only)
  Action: Add to optional group.

A.7 stripe: DECLARED in marketplace group
  Used by: integrations/stripe.py, plugins/marketplace/api.py (conditional
  import). billing/charging.py references stripe_* fields but does NOT import
  stripe module.
  Action: Keep in marketplace group. No change needed.

----------------------------------------------------------------------
ARCHITECTURE AUDIT ITEM B — LAZY CONNECTOR LOADING
----------------------------------------------------------------------

integrations/__init__.py eagerly imports all 37 connector classes at lines 10-51.
Importing modelbridge.integrations.registry (gateway.py:52) transitively
executes __init__.py, loading all connectors at startup.

_gateway.py imports IntegrationRegistry from modelbridge.integrations.registry
(registry.py is standalone, 62 lines, no connector imports). But Python
executes the parent package __init__ when importing a submodule.

Benefit of lazy loading: faster startup, lower memory for local-first tool.
Risk: any code doing `from modelbridge.integrations import SomeConnector`
directly would break. Need to verify no production code does this (only
connector_for and registry builders are used in production).

RECOMMENDATION: Measure startup impact first. If significant, move
_CONNECTOR_CLASSES and connector_for() to a lazily-loaded module, keep
__init__.py exporting only registry functions. Preserve all public APIs.

----------------------------------------------------------------------
ARCHITECTURE AUDIT ITEM C — REPOSITORY CLEANUP
----------------------------------------------------------------------

Artifacts at root (50+ untracked):

Candidate for removal (untracked, zero importers, hardcoded paths):
- fix_switch.py, add_org_switching.py, fix_email.py, replace_org.py,
  replace_org2.py, update_bs.py, modify_org.py, update_version.py,
  add_authenticate.py, phase8_start.py (10 helper scripts)
- security/sandbox.py.bak (36,726 bytes, unreferenced backup)

Candidate for archival (test value, untracked):
- verify_connectors_e2e.py, verify_integrations_e2e.py (move to tests/)

Unknown / needs investigation:
- test_import.py, test_import_fixed.py (unclear purpose)
- 20+ .md docs, bandit/gitleaks/mypy/pytest/ruff reports, logs/, etc.

Directive constraint: Do not mass-delete. Classify each, propose removal or
archival, only act after explicit approval.

----------------------------------------------------------------------
ARCHITECTURE AUDIT ITEM D — BUSINESS-MODULE STUBS
----------------------------------------------------------------------

get_active_business() → returns None (business.py:305-311)
get_active_project() → returns None (business.py:314-320)
get_active_organization() → returns None (business.py:361-367)

All three: exported in __all__, zero callers in src/ or tests/.
Docstrings say "In a full implementation, this would look up the ... store."
Module-level state already exists: current_business_id, current_project_id,
current_organization_id.

Options:
1. Implement: return the module-level state (Business/Project/Organization
   objects would need a store lookup — state holds IDs, not objects)
2. Deprecate: add deprecation warning, keep returning None
3. Remove from __all__: since no callers, safe to remove exports

RECOMMENDATION: Implement by looking up from module state. Since state holds
IDs not full objects, either return ID-based lookups or document that callers
should use get_organization_context() + current_* IDs directly. Add tests.

----------------------------------------------------------------------
ARCHITECTURE AUDIT ITEM E — SECURITY TEST EXPANSION
----------------------------------------------------------------------

tests/security/ has only 2 files: test_audit.py, test_redaction.py.

Missing dedicated tests for:
- WebAuthn (auth/webauthn.py)
- OIDC (auth/oidc.py)
- Sandbox (security/sandbox.py, 44KB)
- Credential broker (security/credential_broker.py, Windows-only)
- Sigstore (security/sigstore.py)
- Keyring (security/securecore.py)
- TLS (security/tls.py — test exists in integration/: test_mtls_integration.py)
- Token rotation (security/token_rotation.py — test exists in unit/)

Existing security-adjacent tests (in tests/unit/):
- test_credentials.py, test_sandbox.py, test_sigstore.py, test_tls.py,
  test_token_rotation.py, test_totp.py

RECOMMENDATION: Prioritize credential_broker and sandbox tests (highest
security risk). Do not create superficial import-only tests.

----------------------------------------------------------------------
ARCHITECTURE AUDIT ITEM F — BILLING ARCHITECTURE
----------------------------------------------------------------------

Two parallel billing systems:

System A — src/modelbridge/billing/charging.py:
- ChargingSystem class with Stripe-shaped field names
  (stripe_customer_id, stripe_subscription_id, stripe_payment_intent_id)
- _DEFAULT_STRIPE_BASE_URL = "https://api.stripe.com/v1"
- _stripe_request() method
- Does NOT import stripe module (no live Stripe API calls)
- Tests: tests/unit/test_charging.py (37 tests, mocked fetch, no network)
- Depends on billing/metering.py (current_billing_period)

System B — src/modelbridge/plugins/marketplace/billing.py:
- JSON file store (accounts.json, subscriptions.json, invoices.json,
  receipts/, usage.json)
- PLANS catalog (free/pro/team/enterprise with price_cents)
- FastAPI router (prefix="/api/marketplace", tags=["billing"])
- Atomic writes via tmp + os.replace, _STORE_LOCK threading.RLock()
- Does NOT import stripe
- Tests: tests/marketplace/test_billing.py

System C — src/modelbridge/plugins/marketplace/api.py:
- FastAPI app for marketplace
- import stripe (conditional, inside try/except)
- STRIPE_SECRET_KEY/PUBLIC_KEY/WEBHOOK_SECRET from env
- Stripe checkout + webhook license delivery

Ownership questions (unresolved):
- Which system owns customer records? (Both have customer concepts)
- Which owns subscriptions? (Both)
- Which calculates usage? (metering.py for A; usage.json for B)
- Which controls entitlements? (unclear)
- Which handles invoices? (Both have invoice concepts)
- Which interacts with Stripe? (api.py conditionally; charging.py field names only)

RECOMMENDATION: Produce architecture recommendation. Do not merge or rewrite.
Keep live payment functionality disabled.

----------------------------------------------------------------------
RECOMMENDED IMPLEMENTATION SEQUENCE
----------------------------------------------------------------------

Stage B — Critical security corrections (approval needed):

1. Fix/restore api/server.py — centralized connector authorization entry point
   is currently broken (29 lines, no imports/class). This blocks Objective 1.
   Delegate to CapabilityExecutionService + AuthorizationEngine.
   Remove hardcoded GitHub scope mappings.

2. Add aegisforge to pyproject.toml core dependencies (verify package name first).

3. Run full regression baseline (pytest, ruff, mypy) to establish test health.

Stage C — Safe implementation:

4. Remove jwcrypto from auth optional group (unused).
5. Add psutil/opentelemetry/win32cred/yaml to appropriate optional groups.
6. Implement get_active_business/get_active_project/get_active_organization.
7. Add missing security tests (credential_broker, sandbox prioritized).
8. Implement Cloudflare/Notion/Figma connector tests + documentation.
9. Implement lazy connector loading (if startup impact measured as significant).
10. Build first end-to-end AI workflow (read-only, GitHub connector).

Stage D — Regression validation after each phase.
Stage E — Final implementation report.

No changes made during Stage A. Awaiting approval to proceed to Stage B.

# Security Status

## Scan Results (2024-12-18)

| Tool | Result | Details |
|------|--------|---------|
| bandit | Clean | 0 HIGH, 0 MEDIUM, 40 LOW |
| pip-audit | Clean | No known vulnerabilities |
| mypy strict | Clean | 201 source files, no issues |
| ruff | Clean | All checks passed |

## Security Findings

### Fixed

1. **Billing enforcement path bypass** (`src/modelbridge/api/server.py`)
   - Issue: Feature map only covered `/api/...` paths; `/v1/...` OpenAI-compatible endpoints bypassed billing
   - Fix: Added `/v1/...` equivalents for all 11 feature-map entries
   - Verified: 18 regression tests added and passing

### Documented (Not Fixed)

2. **Loopback tenant bypass** (`src/modelbridge/api/middleware/tenant.py`)
   - Issue: `validate_tenant_membership()` trusts `principal.source == "loopback"` fully, granting any loopback principal access to any tenant
   - Risk: Local development convenience; must not be exposed to remote networks
   - Mitigation: Loopback principal is only set when connection is verified loopback (no forwarding headers)

3. **Plan/feature inconsistencies**
   - Free plan has no `api_access` (blocks basic API endpoints for free tenants)
   - `entitlement_engine` granted to Pro/Team, not just Enterprise
   - `advanced_analytics` is Enterprise-only, not Team
   - Requires owner approval to change commercial entitlements

## Security Controls Verified

| Control | Status |
|---------|--------|
| Deny-by-default RBAC | Verified |
| Authorization before billing | Verified |
| Loopback bypass connection-verified (not header-based) | Verified |
| Keyring WinError 8 fallback (no plaintext exposure) | Verified |
| Webhook signature verification (GitHub/Stripe) | Implemented in worker |
| Rate limiting | Implemented in worker |
| Secure headers (CORS, CSP, etc.) | Implemented in worker |
| mTLS support | Implemented in API server |
| Nonce disk persistence with atomic save | Implemented |
| Keyring ERROR-level logging (no secret leakage) | Implemented |

## Recommendations

1. Fix plan/feature inconsistencies (owner approval required)
2. Add `do_PUT`/`do_PATCH` billing enforcement (methods not currently supported)
3. Consider adding billing enforcement tests for HTTP handler level (not just unit level)
4. Review bandit LOW findings for actionable items
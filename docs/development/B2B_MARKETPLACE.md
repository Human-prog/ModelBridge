# B2B Connectivity & Marketplace Revenue Sharing

## Overview

ModelBridge enables Business-to-Business (B2B) connectivity through a marketplace where organizations can publish, discover, and consume integrations, workflows, and AI agents. This document covers the architecture for B2B connectivity and the revenue sharing model for marketplace transactions.

## Implementation Status

| Component | Status | Notes |
|-----------|--------|-------|
| Multi-tenant isolation | Implemented | Tenant middleware with deny-by-default |
| Cross-tenant authorization | Implemented | `validate_tenant_membership` with loopback trust |
| Marketplace API router | Stubbed | `plugins/marketplace/api.py` — routes defined, no live billing |
| Marketplace billing engine | Stubbed | `plugins/marketplace/billing.py` — plan catalog, JSON store |
| Revenue sharing calculation | Documented only | No implementation yet |
| Stripe Connect payouts | Not implemented | No live payment processing activated |
| Billing enforcement gate | Implemented | `_check_billing_entitlement` in API server |

## B2B Connectivity Architecture

### Multi-Tenant Isolation

Each tenant has isolated credentials, workflows, and integrations. Cross-tenant access is denied by default and requires explicit subscription.

### Cross-Tenant Authorization

- **Default**: Deny all cross-tenant access
- **Explicit Allow**: Tenant A publishes integration → Tenant B subscribes → Access granted
- **Audit Trail**: All cross-tenant calls logged
- **Revocation**: Seller can revoke access at any time
- **Loopback trust**: Local development principals bypass membership checks (dev only)

## Marketplace Architecture

### Listing Types

| Type | Description | Revenue Model |
|------|-------------|---------------|
| Connector | Pre-built integration (e.g., Salesforce CRM) | Per-install or subscription |
| Workflow | Multi-step automation template | Per-execution or subscription |
| Agent | AI agent with specific capabilities | Per-conversation or subscription |
| Template | Project starter kit | One-time purchase |

### Fee Structure (Documented, Not Approved)

| Tier | Platform Fee | Seller Share | Notes |
|------|--------------|--------------|-------|
| Standard | 15% | 85% | Default |
| Verified Partner | 10% | 90% | Security audit + 100+ installs |
| Enterprise | 5% | 95% | Dedicated support + SLA |
| Open Source | 0% | 100% | MIT/Apache licensed |

**These revenue-sharing tiers are unapproved commercial assumptions.** Do not activate payment processing.

## Billing Enforcement Integration

Marketplace APIs (`/api/marketplace/*`) require the `entitlement_engine` feature, which is gated to paid plans via `_check_billing_entitlement`.

## Security Considerations

- No credential sharing between tenants
- Execution isolation per tenant
- Audit logging for all cross-tenant calls
- Marketplace operator sees anonymized metrics only

## Related Files

- `src/modelbridge/api/server.py` — Billing enforcement (`_check_billing_entitlement`)
- `src/modelbridge/plugins/marketplace/billing.py` — Plan catalog (stubbed)
- `src/modelbridge/plugins/marketplace/api.py` — Marketplace routes (stubbed)
- `src/modelbridge/api/middleware/tenant.py` — Tenant resolution middleware
# Billing and Entitlements Documentation

**Product**: ModelBridge — local-first LLM/agent infrastructure (API server on port 8765, loopback-only dashboard on 127.0.0.1:8766, CLI `serve`/`dashboard`/`kill`).
**Payment processor**: Stripe (test mode for development; live mode for production).
**Status**: Draft specification for commercial launch. These documents describe the intended billing/entitlement system; it is not yet implemented in code.

---

## 1. Billing System

### 1.1 Payment Processor
- All payment operations go through the Stripe API.
- **Development**: Stripe test-mode credentials (test publishable + secret keys).
- **Production**: Stripe live-mode credentials, injected via environment variables only.
- ModelBridge never receives, stores, or processes raw credit-card numbers; card data is handled entirely by Stripe.

### 1.2 Customer Management
- One Stripe `customer` object per ModelBridge account, created at first paid signup or first subscription.
- The local database stores the Stripe `customer_id` (a reference), never card details.
- Customer objects are created/updated server-side only.

### 1.3 Subscription Management
- One Stripe `subscription` object per customer, tied to a plan (Community / Pro / Team / Enterprise).
- Tracks: plan, status, current period start/end, `cancel_at_period_end`, quantity, and metadata.
- Subscription lifecycle events (create, update, cancel, renew) are consumed from Stripe webhooks and applied idempotently.

### 1.4 Invoice Generation
- Invoices are created automatically on subscription creation, renewal, and plan changes (with proration).
- Invoices are delivered by email via Stripe.
- Invoices are viewable and downloadable from the customer billing portal.

### 1.5 Payment Failure Handling
- Failed payments trigger automated retries (Stripe Smart Retries or equivalent server-side retry logic).
- Customers are notified of failed payments and upcoming retry attempts.
- Repeated failures move the subscription into a grace period, then to suspended if unresolved.

### 1.6 Billing Portal
- A customer-facing portal (Stripe Customer Portal or a custom equivalent) available to logged-in customers.
- See Section 5 for the full feature set.

### 1.7 Entitlement Synchronization
- Subscription status changes (from Stripe webhooks) are synchronized in near real time to the ModelBridge entitlement service.
- Feature access is recomputed whenever a subscription is created, updated, canceled, or renewed, so entitlement state stays consistent with Stripe.

---

## 2. Entitlement System Design

### 2.1 Centralized Entitlement Service
- A single service answers the question: "can this account access feature X?"
- Decisions are based on current plan, subscription status, account type, usage limits, and relevant permissions.
- All components (API server, dashboard, CLI) consult this service before granting access to paid features.

### 2.2 Plan Definitions
Features per tier (see also `04-pricing-model.md`):

| Tier | Price | Target |
|------|-------|--------|
| Community | $0/month | Individual developers, small projects |
| Pro | $20/month per user | Individual power users |
| Team | $149/month per team (up to 5 users) | Small teams |
| Enterprise | Custom | Large organizations |

Plan definitions live in a JSON file or database schema and define, per tier: users, projects, agents, context transfers, storage, API calls, support level, and which paid features are enabled.

### 2.3 Subscription Status
Tracks one of: `trial`, `active`, `grace_period`, `suspended`, `canceled`, `expired` (see Section 3).

### 2.4 Access Control
- Middleware (API/server layer) checks entitlements before granting feature access.
- Requests for features the account is not entitled to are denied with a clear error (e.g., HTTP 403 / subscription-required message).
- Enforcement applies uniformly to API endpoints, dashboard features, and CLI commands.

### 2.5 Feature Flags
- Code-level flags determine feature availability based on subscription (e.g., remote dashboard access, team collaboration, advanced context management).
- Flags are resolved server-side from the entitlement service; the frontend never decides whether a paid feature is available.

---

## 3. Subscription Lifecycle

| State | Meaning | Feature access |
|-------|---------|----------------|
| **Trial** | Free trial period (e.g. 14-day Pro trial, no credit card required) | Limited features |
| **Active** | Paid subscription in good standing | Full feature access for the plan |
| **Grace Period** | Post-payment-failure window before suspension | Access retained while retries run |
| **Suspended** | Access restricted due to unresolved payment or ToS violation | Access restricted, data retained |
| **Canceled** | Subscription terminated (at period end or immediately) | Access ends per policy, data may be archived |
| **Expired** | Subscription ended naturally | Data retention policies apply |

Transitions:
- `trial → active` when the trial converts to a paid subscription.
- `active → grace_period` on payment failure.
- `grace_period → active` on successful payment; `grace_period → suspended` if retries exhaust.
- `active → canceled` on cancellation (access continues through the paid period unless immediate).
- `canceled → expired` at the end of the paid period.
- `suspended → active` when the underlying issue (payment, ToS) is resolved.

---

## 4. Payment Processing Requirements

- **Stripe Integration**: Use the Stripe API for all payment operations (customers, subscriptions, invoices, payment methods, webhooks).
- **Test Mode**: Use Stripe test credentials in development; never mix test and live objects.
- **Webhook Verification**: Verify every Stripe webhook signature (via the Stripe signature header and endpoint secret) before processing. Reject unverified events.
- **Idempotent Operations**: Use idempotency keys for charge/subscription creation and deduplicate webhook events so repeated delivery never causes double charges or duplicate subscriptions.
- **Subscription Events**: Handle `create`, `update`, `cancel`, and `renew` events from Stripe webhooks.
- **Payment Failures**: Automated retries with customer notification (Section 1.5).
- **Billing Cycle**: Monthly or annual billing, with proration for mid-cycle upgrades/downgrades. Annual billing discounted 10%.
- **Server-side Pricing**: Pricing always comes from server-side plan definitions. Never trust client-provided pricing information.

---

## 5. Customer Billing Portal

**Access**: Available to logged-in customers only.

**Features**:
- View billing history
- Update payment method
- Cancel subscription
- Upgrade/downgrade plan
- View usage statistics (relative to plan limits)
- Download invoices
- Manage subscription settings (e.g., cancel at period end)

The portal must not expose Stripe secret keys or payment secrets to the frontend.

---

## 6. Security Requirements

- **Never expose secret keys to frontend**: Stripe secret key is server-side only; the frontend may use only the Stripe publishable key.
- **Verify webhook signatures**: All Stripe webhooks are signature-verified before processing.
- **Handle duplicate webhook events safely**: Idempotency keys and event deduplication ensure repeated webhook delivery has no adverse effect.
- **Do not trust client-provided pricing**: Pricing and plan entitlements are always resolved server-side from plan definitions.
- **Log billing events without exposing payment secrets**: Billing logs record event type, customer reference, and outcome — never card numbers, secret keys, or tokens.
- **Maintain consistent billing records**: The local system of record stays reconciled with Stripe; entitlement state is derived from subscription status, not cached client state.

---

## 7. Implementation Notes / Open Questions

- Confirm grace-period length (suggested 7 days) and retry schedule with the product team.
- Decide entitlement caching strategy and cache-invalidation trigger on webhook delivery.
- Choose between Stripe Customer Portal (hosted) and a custom in-app billing portal.
- Confirm annual-discount and tax (VAT/GST/sales tax) handling before accepting paid signups.
- All pricing, legal, and refund terms are drafted in `04-pricing-model.md` and `07-privacy-and-legal-readiness.md`; these billing/entitlements docs are the operational counterpart.

---

**Related documents**:
- `04-pricing-model.md` — pricing tiers, feature limits, billing cycles, trial support, subscription/entitlement management (high level).
- `05-open-core-and-licensing.md` — open-source vs. paid component split.
- `07-privacy-and-legal-readiness.md` — privacy policy, terms of service, payment terms, data retention.
- `00-commercial-readiness-audit.md` — commercial readiness audit and implementation sequence.

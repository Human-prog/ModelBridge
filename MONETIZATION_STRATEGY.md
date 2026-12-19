# ModelBridge Monetization Strategy

## Current State (Implemented)
- ✅ Marketplace plugin with Stripe integration
- ✅ License management (trial, subscription, perpetual)
- ✅ Encrypted premium plugin distribution (AEGISFORGE-X)
- ✅ Premium plugins: `premium-filters`, `admin-dashboard`
- ✅ Free plugins: `plumbing-basic`, `plumbing-pro`
- ✅ CLI: `marketplace list/purchase/license/buy`

## Recommended: Hybrid Tiered Model

### Pricing Tiers

| Tier | Price | Core Features | Marketplace | Support |
|------|-------|---------------|-------------|---------|
| **Free** | $0 | Local API, mTLS, OIDC, WebAuthn, token rotation, basic dashboard | Free plugins only | Community |
| **Pro** | $29/mo | + Team workspaces, audit logs, custom domains, priority API | 20% off premium plugins, trial auto-convert | Email (24h) |
| **Team** | $99/mo | + SSO (SAML/OIDC), RBAC, usage analytics, API keys | Unlimited premium plugins, private marketplace | Priority email (4h) |
| **Enterprise** | Custom | + On-prem, air-gap, custom SLA, dedicated support, source escrow | Custom plugins, revenue share | Dedicated Slack + phone |

### Revenue Streams

1. **Subscription tiers** (recurring MRR)
2. **Marketplace take-rate**: 15% on premium plugin sales (creator gets 85%)
3. **Plugin subscriptions**: Recurring revenue share on subscription plugins
4. **Enterprise licenses**: Annual contracts, custom terms

### Quotas & Limits

| Resource | Free | Pro | Team | Enterprise |
|----------|------|-----|------|------------|
| API requests/mo | 100k | 1M | 10M | Unlimited |
| Concurrent connections | 10 | 100 | 1000 | Custom |
| Workspaces | 1 | 5 | 25 | Unlimited |
| Team members | 1 | 5 | 20 | Unlimited |
| Custom models | 3 | 10 | 50 | Unlimited |
| Audit log retention | 7 days | 90 days | 1 year | Custom |
| Premium plugins | Trial only | 20% off | Unlimited | Unlimited |

### Implementation Roadmap

#### Phase 1: Core Billing (Week 1-2)
- [ ] Stripe Customer Portal integration
- [ ] Subscription management API (`/api/billing/*`)
- [ ] Tier enforcement middleware (quotas, features)
- [ ] Usage tracking & metering
- [ ] Webhook handling for Stripe events

#### Phase 2: Marketplace Economics (Week 2-3)
- [ ] Creator dashboard (plugin publishing, analytics, payouts)
- [ ] 15% take-rate enforcement
- [ ] Subscription plugin support (recurring)
- [ ] Private marketplace for Team/Enterprise
- [ ] Plugin review/approval workflow

#### Phase 3: Enterprise Features (Week 3-4)
- [ ] SSO/SAML integration
- [ ] RBAC with custom roles
- [ ] Audit log export (SIEM)
- [ ] Air-gap deployment package
- [ ] Source escrow agreement template

#### Phase 4: Growth (Ongoing)
- [ ] Affiliate/referral program
- [ ] Usage-based overage billing
- [ ] Annual discount (20%)
- [ ] Non-profit/education discounts

## Technical Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    ModelBridge Core                         │
│  ┌─────────────┐ ┌─────────────┐ ┌─────────────────────┐   │
│  │  API Server │ │  Auth (mTLS,│ │  Marketplace API    │   │
│  │  (FastAPI)  │ │  OIDC, WA)  │ │  (plugins, licenses)│   │
│  └──────┬──────┘ └──────┬──────┘ └──────────┬──────────┘   │
│         │               │                    │              │
│         └───────────────┼────────────────────┘              │
│                         ▼                                   │
│  ┌─────────────────────────────────────────────────────┐   │
│  │              Billing & Entitlements Layer            │   │
│  │  ┌────────────┐ ┌────────────┐ ┌────────────────┐   │   │
│  │  │  Stripe    │ │  Quota     │ │  Feature Flags │   │   │
│  │  │  Sync      │ │  Enforcer  │ │  (per tier)    │   │   │
│  │  └────────────┘ └────────────┘ └────────────────┘   │   │
│  └─────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
```

### Database Schema Additions

```sql
-- Subscriptions
CREATE TABLE subscriptions (
    id UUID PRIMARY KEY,
    workspace_id UUID REFERENCES workspaces(id),
    stripe_customer_id TEXT UNIQUE,
    stripe_subscription_id TEXT UNIQUE,
    tier TEXT NOT NULL CHECK (tier IN ('free', 'pro', 'team', 'enterprise')),
    status TEXT NOT NULL CHECK (status IN ('active', 'past_due', 'canceled', 'trialing')),
    current_period_start TIMESTAMP,
    current_period_end TIMESTAMP,
    cancel_at_period_end BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Usage metering
CREATE TABLE usage_events (
    id UUID PRIMARY KEY,
    workspace_id UUID REFERENCES workspaces(id),
    event_type TEXT NOT NULL, -- 'api_request', 'model_inference', 'plugin_install'
    count INTEGER DEFAULT 1,
    metadata JSONB,
    timestamp TIMESTAMP DEFAULT NOW()
);

-- Plugin purchases
CREATE TABLE plugin_purchases (
    id UUID PRIMARY KEY,
    workspace_id UUID REFERENCES workspaces(id),
    plugin_name TEXT NOT NULL,
    license_key TEXT UNIQUE,
    price_cents INTEGER,
    creator_payout_cents INTEGER,
    status TEXT CHECK (status IN ('pending', 'completed', 'refunded', 'trial')),
    stripe_payment_intent_id TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);
```

## Next Steps

1. **Confirm pricing** - Adjust tiers/pricing based on feedback
2. **Implement Phase 1** - Core billing + Stripe sync
3. **Design Figma mockups** - Dashboard, billing portal, marketplace
4. **Build component library** - Reusable UI components for redesign
5. **Migrate dashboard** - From embedded HTML to React/Vue + component library
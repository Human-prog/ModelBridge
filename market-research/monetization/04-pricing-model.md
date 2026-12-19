# Pricing Model Documentation

## Pricing Architecture
ModelBridge will use an open-core pricing model with four tiers:

### Community (Free)
- **Price**: $0/month
- **Features**:
  - Local ModelBridge usage
  - Core infrastructure
  - Basic agent functionality
  - Basic context transfer
  - Local project management
  - Community documentation
  - Limited to 1 user

### Pro (Initial Hypothesis: $20/month)
- **Price**: $20/month per user
- **Features**:
  - Advanced context management
  - Expanded transfer history
  - Additional project capabilities
  - Enhanced observability
  - Advanced integrations where appropriate
  - Additional usage limits
  - Priority support

### Team (Initial Hypothesis: $149/month)
- **Price**: $149/month per team (up to 5 users)
- **Features**:
  - Multiple users
  - Shared projects
  - Team permissions
  - Collaboration features
  - Team-level management
  - Shared observability
  - Administrative controls

### Enterprise (Custom)
- **Price**: Custom pricing based on requirements
- **Features**:
  - Organization-level controls
  - Advanced governance
  - Enterprise deployment options
  - Custom support arrangements
  - Contract-based requirements
  - Dedicated account management

## Plan Definitions
- **Community**: Free tier for individual developers and small projects
- **Pro**: Individual-focused paid tier with advanced features
- **Team**: Team-focused tier with shared resources and permissions
- **Enterprise**: Custom solutions for large organizations

## Feature Limits by Tier
| Feature | Community | Pro | Team | Enterprise |
|---------|-----------|-----|------|------------|
| Users | 1 | 1 | Up to 5 | Unlimited |
| Projects | 1 | 5 | 10 | Unlimited |
| Agents | 1 | 3 | 5 | Unlimited |
| Context Transfers | 100/month | 1000/month | 5000/month | Unlimited |
| Storage | 1GB | 10GB | 50GB | 1TB+ |
| API Calls | 1000/month | 10000/month | 50000/month | Custom |
| Support | Community forum | Email support | Priority email | Dedicated support |

## Billing Cycle Options
- Monthly billing (standard)
- Annual billing (10% discount)
- Custom enterprise contracts

## Trial Support
- 14-day free trial for Pro tier
- Limited features during trial
- No credit card required
- Automatic upgrade or cancellation at trial end

## Subscription Management
- Plan definitions in database
- Subscription status tracking
- Billing cycle management
- Upgrade/downgrade flows
- Cancellation handling
- Renewal management
- Prorated charges for mid-cycle changes

## Entitlement Management
- Centralized entitlement system
- Determines access based on:
  - Current plan
  - Subscription status
  - Account type
  - Usage limits
  - Relevant permissions
- Entitlement changes propagate to all system components
- Feature gating based on subscription tier

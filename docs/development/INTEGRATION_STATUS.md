# ModelBridge Integration Status

Connector implementation and verification status.

## Integration Catalog Overview

| Connector ID | Display Name | Tier | Type | Auth Scheme | Capabilities | Status | Verified |
|--------------|--------------|------|------|-------------|--------------|--------|----------|
| github-rest | GitHub | 1 | REST | CREDENTIAL_REF | 6 (3R/3W) | Implemented + Unit Tested | No |
| google-workspace-rest | Google Workspace | 1 | REST | CREDENTIAL_REF | 5 (5R) | Implemented | No |
| notion-rest | Notion | 1 | REST | CREDENTIAL_REF | 3 (3R) | Implemented | No |
| ollama-rest | Ollama | 1 | REST | NONE (loopback) | 2 (2R) | Implemented | No |
| openai-rest | OpenAI | 1 | REST | CREDENTIAL_REF | 3 (3R) | Implemented | No |
| slack-rest | Slack | 1 | REST | CREDENTIAL_REF | 4 (2R/2W) | Implemented | No |
| stripe-rest | Stripe | 1 | REST | CREDENTIAL_REF | 3 (3R) | Implemented | No |
| supabase-rest | Supabase | 1 | REST | CREDENTIAL_REF | 3 (3R) | Implemented | No |
| vercel-rest | Vercel | 1 | REST | CREDENTIAL_REF | 3 (3R) | Implemented | No |
| cloudflare-rest | Cloudflare | 1 | REST | CREDENTIAL_REF | 3 (2R/1W) | Implemented | No |
| figma-rest | Figma | 1 | REST | CREDENTIAL_REF | 3 (3R) | Implemented | No |
| asana-rest | Asana | 2 | REST | CREDENTIAL_REF | 3 (3R) | Implemented | No |
| discord-rest | Discord | 2 | REST | CREDENTIAL_REF | 3 (2R/1W) | Implemented | No |
| aws-rest | AWS | 2 | REST | CREDENTIAL_REF | 4 (4R) | Implemented | No |
| azure-rest | Azure | 2 | REST | CREDENTIAL_REF | 3 (3R) | Implemented | No |
| bitbucket-rest | Bitbucket | 2 | REST | CREDENTIAL_REF | 3 (3R) | Implemented | No |
| canva-rest | Canva | 2 | REST | CREDENTIAL_REF | 2 (2R) | Implemented | No |
| datadog-rest | Datadog | 2 | REST | CREDENTIAL_REF | 2 (2R) | Implemented | No |
| gcp-rest | Google Cloud | 2 | REST | CREDENTIAL_REF | 3 (3R) | Implemented | No |
| gitlab-rest | GitLab | 2 | REST | CREDENTIAL_REF | 4 (2R/2W) | Implemented | No |
| gusto-rest | Gusto | 2 | REST | CREDENTIAL_REF | 2 (2R) | Implemented | No |
| hubspot-rest | HubSpot | 2 | REST | CREDENTIAL_REF | 3 (3R) | Implemented | No |
| jira-rest | Jira | 2 | REST | CREDENTIAL_REF | 4 (2R/2W) | Implemented | No |
| linear-rest | Linear | 2 | REST | CREDENTIAL_REF | 3 (3R) | Implemented | No |
| mailchimp-rest | Mailchimp | 2 | REST | CREDENTIAL_REF | 3 (3R) | Implemented | No |
| mixpanel-rest | Mixpanel | 2 | REST | CREDENTIAL_REF | 2 (2R) | Implemented | No |
| newrelic-rest | New Relic | 2 | REST | CREDENTIAL_REF | 2 (2R) | Implemented | No |
| paypal-rest | PayPal | 2 | REST | CREDENTIAL_REF | 3 (3R) | Implemented | No |
| quickbooks-rest | QuickBooks | 2 | REST | CREDENTIAL_REF | 2 (2R) | Implemented | No |
| salesforce-rest | Salesforce | 2 | REST | CREDENTIAL_REF | 4 (2R/2W) | Implemented | No |
| sendgrid-rest | SendGrid | 2 | REST | CREDENTIAL_REF | 3 (3R) | Implemented | No |
| shopify-rest | Shopify | 2 | REST | CREDENTIAL_REF | 3 (3R) | Implemented | No |
| trello-rest | Trello | 2 | REST | CREDENTIAL_REF | 3 (3R) | Implemented | No |
| zoom-rest | Zoom | 2 | REST | CREDENTIAL_REF | 3 (3R) | Implemented | No |
| anthropic-rest | Anthropic | 3 | REST | CREDENTIAL_REF | 2 (2R) | Implemented | No |
| bamboohr-rest | BambooHR | 3 | REST | CREDENTIAL_REF | 2 (2R) | Implemented | No |
| dropbox-rest | Dropbox | 3 | REST | CREDENTIAL_REF | 2 (2R) | Implemented | No |

**Totals**: 37 connectors, 108 capabilities declared

## Status Definitions

Per directive definitions:

- **Planned**: Design complete, no code
- **In Development**: Code being written
- **Implemented**: Code exists, capabilities declared, unit tests may exist
- **Tested**: Unit tests pass, integration tests exist (mocked or live)
- **Verified**: End-to-end live verification with evidence (verified_at timestamp)
- **Available**: Production-ready, documented, supported

## Current Status: All connectors are "Implemented"

No connectors qualify as "Tested", "Verified", or "Available" because:
- No connector has `verified_at` timestamp set
- No connector has `CapabilityState.SUPPORTED` (all are `UNKNOWN`)
- No end-to-end live verification evidence recorded
- Health check baselines not established
- Integration test coverage is minimal (only GitHub has dedicated test file)

## GitHub Connector Detail (Latest Work)

### Capabilities Implemented

| Capability ID | Interface | Description | Scopes | State | Tested |
|---------------|-----------|-------------|--------|-------|--------|
| github.repos.list | REST | List repositories for authenticated user | [READ] | UNKNOWN | Unit (mocked) |
| github.repos.get | REST | Get repository details | [READ] | UNKNOWN | Unit (mocked) |
| github.issues.list | REST | List issues for a repository | [READ] | UNKNOWN | Unit (mocked) |
| github.pulls.list | REST | List pull requests for a repository | [READ] | UNKNOWN | Unit (mocked) |
| github.issues.create | REST | Create a new issue | [WRITE] | UNKNOWN | Unit (mocked) |
| github.pulls.create | REST | Create a new pull request | [WRITE] | UNKNOWN | Unit (mocked) |

### Permission Scopes
- `integrations:read` — Required for all GitHub capabilities
- `github:read` — Required for read operations (list/get)
- `github:write` — Required for write operations (create) — **NEW**

### Test Coverage
- **Unit tests**: 30 tests, all pass (mocked fetch)
- **Integration tests**: None (test_github_live.py exists but skipped without credentials)
- **Live verification**: None

### Implementation Quality
- ✅ Follows ConnectorAdapter protocol
- ✅ Credential reference authentication (no raw tokens)
- ✅ Injectable fetch for testability
- ✅ Secret redaction in error messages
- ✅ Health check endpoint (/rate_limit)
- ✅ Proper HTTP method/body handling for POST
- ✅ Input validation with clear error messages
- ✅ ConnectorUnreachableError handling
- ❌ No rate limit handling (429 retry)
- ❌ No pagination support for list operations
- ❌ No live integration test evidence

## Tier 1 Connector Details

### Cloudflare (cloudflare-rest)
- **Base URL**: https://api.cloudflare.com/client/v4
- **Capabilities**: zones.list, dns.list, dns.create
- **Auth**: Bearer token via credential_ref
- **Health check**: GET /user
- **Write capability**: cloudflare.dns.create (Scope.WRITE)
- **Tests**: Unit only (mocked)

### Notion (notion-rest)
- **Base URL**: https://api.notion.com/v1
- **Capabilities**: search, pages.get, databases.list
- **Auth**: Bearer + Notion-Version: 2022-06-28
- **Health check**: GET /users/me
- **All read**: Scope.READ
- **Tests**: Unit only (mocked)

### Figma (figma-rest)
- **Base URL**: https://api.figma.com/v1
- **Capabilities**: files.get, files.nodes, files.images
- **Auth**: X-Figma-Token header
- **Health check**: GET /files/me
- **All read**: Scope.READ
- **Tests**: Unit only (mocked)

## Verification Requirements

To advance a connector from "Implemented" → "Tested":

1. [ ] Unit tests for all capabilities (mocked)
2. [ ] Integration tests with mocked external API
3. [ ] Live integration test with real credentials (optional but recommended)
4. [ ] Health check baseline recorded
5. [ ] Rate limit handling implemented
6. [ ] Pagination support for list operations
7. [ ] Documentation with examples

To advance "Tested" → "Verified":

1. [ ] Live verification with real credentials
2. [ ] `verified_at` timestamp set in capability manifest
8. [ ] `CapabilityState` updated to `SUPPORTED`
9. [ ] Known limitations documented
10. [ ] Performance baseline recorded

## Priority Connectors for Verification

Per roadmap priority order:
1. **GitHub** — Core development workflow, 6 capabilities including writes
2. **Cloudflare** — Infrastructure/DNS management, 1 write capability
3. **OpenAI** — Primary LLM provider, read-only
4. **Anthropic** — Secondary LLM provider, read-only
5. **Ollama** — Local LLM, loopback auth
6. **Figma** — Design integration, read-only
7. **Supabase** — Backend/database, read-only
8. **Vercel** — Deployment, read-only
9. **Notion** — Documentation, read-only
10. **Slack** — Notifications, read + write

---

**Last Updated**: 2026-12-17
**Commit**: d85ff8f (GitHub write capabilities added)
**Next Action**: Begin verification for GitHub connector (Phase 7)
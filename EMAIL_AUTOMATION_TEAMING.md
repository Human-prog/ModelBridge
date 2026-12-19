# Email Automation — Teaming Items

**Source:** User request (triggering message id: `1583889774245191733`)
**Goal:** Build out the Hermes find → build → send email automation workflow for the new business (ModelBridge)

## Architecture: D1-based (Cloudflare D1 database)

The automation works with the Cloudflare D1 `waitlist_emails` table, not IMAP.
- **Find**: Query D1 for `verified = 1 AND consent = 1` emails (GDPR explicit consent)
- **Build**: Compose legally-compliant drafts (CAN-SPAM: address, unsubscribe, ad ID)
- **Send**: Require explicit user approval before any dispatch

## Phase 1: Core Modules (implemented)

| Module | File | Purpose | Status |
|--------|------|---------|--------|
| D1 Client | `src/modelbridge/communication/d1_client.py` | Find: query D1 for consented emails via `wrangler d1 execute` | Done |
| Draft Builder | `src/modelbridge/communication/draft_builder.py` | Build: compose drafts with legal elements injected | Done |
| Send Gate | `src/modelbridge/communication/send_gate.py` | Send: approval gate + dispatch via himalaya/SMTP | Done |
| Pipeline Orchestrator | `src/modelbridge/communication/pipeline.py` | Ties find → build → send together | Done |

## Phase 2: Testing & Verification

| Item | Description | Owner | Status |
|------|-------------|-------|--------|
| Dry-run test | Verify pipeline runs end-to-end without D1/send | Hermes | Done |
| D1 query test | Verify `wrangler d1 execute` returns consented emails | Hermes | Pending — needs `EMAIL_AUTOMATION_D1_DATABASE` configured |
| Approval gate test | Verify non-interactive mode blocks auto-send | Hermes | Done |
| Legal compliance test | Verify drafts include address, unsubscribe, ad ID | Hermes | Done |
| End-to-end test | Full D1 → draft → send cycle with test email | Hermes + User | Pending |

## Phase 3: Configuration Required

| Item | Environment Variable | Example | Status |
|------|---------------------|---------|--------|
| D1 database name | `EMAIL_AUTOMATION_D1_DATABASE` | `modelbridge_prod` | Pending |
| Physical mailing address | `EMAIL_AUTOMATION_PHYSICAL_ADDRESS` | `123 Main St, City, ST ZIP` | Pending — currently `[REDACTED]` |
| Unsubscribe URL | `EMAIL_AUTOMATION_UNSUBSCRIBE_URL` | `https://.../unsubscribe` | Done (default set) |
| From address | `EMAIL_AUTOMATION_FROM_ADDRESS` | `no-reply@modelbridge.local` | Done (default set) |
| Business name | `EMAIL_AUTOMATION_BUSINESS_NAME` | `ModelBridge` | Done (default set) |
| Send method | `EMAIL_AUTOMATION_SEND_METHOD` | `himalaya` \| `smtp` \| `dry-run` | Done (default: dry-run) |
| Require approval | `EMAIL_AUTOMATION_REQUIRE_APPROVAL` | `1` | Done (default: 1) |

## D1 Migration Required

Before the Find step can query real data, the `consent` column must exist in D1:

```bash
wrangler d1 execute MODELBRIDGE_DB --command="
ALTER TABLE waitlist_emails ADD COLUMN consent INTEGER DEFAULT 0;
"
```

If the table doesn't exist yet:

```bash
wrangler d1 execute MODELBRIDGE_DB --command="
CREATE TABLE IF NOT EXISTS waitlist_emails (
  id TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
  email TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  verification_token TEXT,
  token_expires_at TEXT,
  verified INTEGER NOT NULL DEFAULT 0,
  consent INTEGER NOT NULL DEFAULT 0
);
"
```

## Legal Compliance Gates (must pass before any send)

| Gate | Requirement |
|------|-------------|
| Consent check | Recipient must have `consent = 1` in D1 waitlist_emails |
| Verified check | Recipient must have `verified = 1` in D1 waitlist_emails |
| Unsubscribe check | Recipient must not have been deleted via POST /unsubscribe |
| CAN-SPAM | Accurate headers, non-deceptive subject, physical address, ad identification |
| GDPR | Explicit consent on record, right to erasure honored |
| User approval | Explicit user approval before dispatch (Send Gate) |

## Definition of Done

- D1 find client queries consented emails from Cloudflare D1
- Draft builder composes legally-compliant drafts with all CAN-SPAM/GDPR elements
- Send gate requires explicit user approval before any dispatch (blocks auto-send)
- Pipeline orchestrator ties find → build → send together
- Dry-run mode verified working
- All changes committed and pushed as checkpoint

## Usage

```bash
# Dry-run (no send, no D1 needed)
EMAIL_AUTOMATION_DRY_RUN=1 python -m modelbridge.communication.pipeline

# With D1 and dry-run (queries real D1, doesn't send)
EMAIL_AUTOMATION_D1_DATABASE=modelbridge_prod EMAIL_AUTOMATION_DRY_RUN=1 \
  python -m modelbridge.communication.pipeline

# With approval and send (requests user approval before dispatch)
EMAIL_AUTOMATION_D1_DATABASE=modelbridge_prod \
  python -m modelbridge.communication.pipeline --send

# Single recipient test
EMAIL_AUTOMATION_DRY_RUN=1 python -c "
from modelbridge.communication.pipeline import EmailAutomationPipeline
p = EmailAutomationPipeline()
r = p.process_one('test@example.com', 'Hello', 'Test body', consent_verified=True)
print(r)
"
```

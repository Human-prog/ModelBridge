# Email Automation — Teaming Items

**Source:** User request (triggering message id: `1583889774245191733`)
**Goal:** Build out the Hermes find → build → send email automation workflow for the new business (ModelBridge)

## Phase 1: Skill Reload (pruned content must be restored)

| Item | Skill | Status |
|------|-------|--------|
| Reload himalaya skill | `himalaya` | Pending — needed for IMAP read/list/search |
| Reload email-inbox-triage skill | `email-inbox-triage` | Pending — needed for thread prioritization + draft composition |
| Reload google-workspace skill | `google-workspace` | Pending — needed for Gmail API send/receive |

## Phase 2: Email Find Automation (IMAP inbox retrieval)

| Item | Description | Owner | Status |
|------|-------------|-------|--------|
| IMAP connection config | Configure himalaya to connect to user's mailbox (read-only) | Hermes | Pending |
| Inbox retrieval | Fetch unread/important threads from inbox | Hermes | Pending |
| Thread parsing | Extract sender, subject, date, snippet from each thread | Hermes | Pending |
| Deduplication | Skip threads already processed | Hermes | Pending |
| Audit log | Log all find operations (which mailbox, how many threads, timestamps) | Hermes | Pending |

## Phase 3: Email Build Automation (draft composition)

| Item | Description | Owner | Status |
|------|-------------|-------|--------|
| Thread prioritization | Score threads by relevance/urgency using email-inbox-triage | Hermes | Pending |
| Draft composition | Generate reply drafts with accurate headers/subjects | Hermes | Pending |
| Legal element injection | Insert physical address, unsubscribe link, ad identification into every draft | Hermes | Pending |
| Consent verification | Check waitlist_emails D1 table for recipient consent before drafting | Hermes | Pending |
| Unsubscribe handling | Skip drafting for recipients who have unsubscribed | Hermes | Pending |
| Draft review queue | Surface drafts for user review before any send | Hermes | Pending |

## Phase 4: Email Send Automation (dispatch with approval)

| Item | Description | Owner | Status |
|------|-------------|-------|--------|
| User approval gate | Require explicit user approval before any email is sent | Hermes | Enforced (no auto-send) |
| Draft presentation | Show draft content, recipients, subject to user for review | Hermes | Pending |
| Send execution | Dispatch approved draft via Gmail API (google-workspace) | Hermes | Pending |
| Send confirmation | Report success/failure to user after dispatch | Hermes | Pending |
| Audit log | Log all send operations (who approved, which draft, timestamp) | Hermes | Pending |

## Phase 5: Testing & Verification

| Item | Description | Owner | Status |
|------|-------------|-------|--------|
| Find step test | Verify IMAP connection + thread retrieval works | Hermes | Pending |
| Build step test | Verify draft composition includes all legal elements | Hermes | Pending |
| Send step test | Verify approval gate blocks auto-send; dispatch works on approval | Hermes | Pending |
| End-to-end test | Full find → build → send cycle with test email | Hermes + User | Pending |

## Legal Compliance Gates (must pass before any send)

| Gate | Requirement |
|------|-------------|
| Consent check | Recipient must have consented (waitlist_emails.consent = 1) |
| Unsubscribe check | Recipient must not have unsubscribed (deleted via POST /unsubscribe) |
| CAN-SPAM | Accurate headers, non-deceptive subject, physical address, ad identification |
| GDPR | Explicit consent on record, right to erasure honored |
| User approval | Explicit user approval before dispatch |

## Definition of Done

- All three skills reloaded and verified working
- Find automation retrieves threads from IMAP inbox
- Build automation composes legally-compliant drafts
- Send automation requires explicit user approval before any dispatch
- Audit logging covers find/build/send operations
- All changes committed and pushed as checkpoint

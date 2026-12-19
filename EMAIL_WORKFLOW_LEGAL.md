# Email Workflow — Legal Requirements & Implementation

## Legal Compliance Requirements

Any commercial email workflow (find → build → send) must satisfy the following regulations before a single email is sent.

### CAN-SPAM Act (United States) — Applies to all commercial email sent to US recipients

| Requirement | What the workflow must do |
|---|---|
| Accurate header information | From, To, Reply-To, and routing info must accurately identify the sender |
| No deceptive subject lines | Subject must reflect the actual content of the message |
| Clear opt-out mechanism | Every email must include a working unsubscribe link that honors requests within 10 business days |
| Physical postal address | Every commercial email must include a valid physical mailing address |
| Identification as an ad | Email must clearly and conspicuously identify itself as an advertisement or solicitation |

### GDPR (European Union) — Applies when processing EU residents' personal data

| Requirement | What the workflow must do |
|---|---|
| Lawful basis (Article 6) | Explicit, affirmative consent (opt-in) — pre-checked boxes do not count |
| Records of consent (Article 7) | Store who consented, when, and how; the `consent` column in `waitlist_emails` satisfies this |
| Right to withdraw (Article 7(3)) | One-click unsubscribe that actually deletes the record (implemented via POST /unsubscribe) |
| Right to erasure (Article 17) | DELETE on unsubscribe removes email and all associated data |
| Data minimization (Article 5) | Collect only email + consent; nothing else |
| Privacy notice | Inform subscribers what data is collected, why, and how long it is retained |

### CASL (Canada) — Applies when sending to Canadian recipients

- Express or implied consent required
- Unsubscribe mechanism must work for at least 60 days after sending
- Physical mailing address required

## Email Workflow: Find → Build → Send

### Step 1 — Find (inbox retrieval)
Hermes uses **himalaya** (IMAP client) to connect to the user's mailbox and retrieve inbound messages. This is read-only; Hermes does not modify mailbox state without explicit user action.

### Step 2 — Build (draft composition)
Hermes uses the **email-inbox-triage** skill to:
- Prioritize threads by relevance/urgency
- Draft replies with accurate headers and subject lines
- Insert the required physical address, unsubscribe link, and advertising identification into every outbound draft

### Step 3 — Send (with user approval)
Hermes **requires explicit user approval before sending any email**. No email is sent automatically. The user reviews each draft and authorizes dispatch.

## Hermes Email Tools

| Tool | Role | Status |
|---|---|---|
| himalaya | IMAP read/list/search mailbox | Available (skill content pruned — reload with `skill_view(name='himalaya')`) |
| email-inbox-triage | Prioritize threads, draft replies safely | Available (skill content pruned — reload with `skill_view(name='email-inbox-triage')`) |
| google-workspace | Gmail API send/receive | Available (skill content pruned — reload with `skill_view(name='google-workspace')`) |

Hermes requires user approval before sending emails — no automatic dispatch.

## Database Migration Required

Add the `consent` column to the D1 `waitlist_emails` table before deploying:

```bash
wrangler d1 execute MODELBRIDGE_DB --command="
ALTER TABLE waitlist_emails ADD COLUMN consent INTEGER DEFAULT 0;
"
```

If the table doesn't exist yet, create it first:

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

## Landing Page Changes Made (minor, no major redesign)

1. **waitlist.html** — Added required consent checkbox ("I agree to receive ModelBridge product updates and early-access invitations") before form submission; added "You can unsubscribe at any time" language.
2. **site.js** — Waitlist POST now includes `consent` field; client-side validation rejects unsubmitted consent; added unsubscribe form handler POSTing to `/unsubscribe`.
3. **index.html / waitlist.html** — Footer now includes physical mailing address placeholder (`[REDACTED physical mailing address]`) and unsubscribe link for CAN-SPAM compliance.
4. **unsubscribe.html** — New page with email-only unsubscribe form.
5. **src/workers/index.ts** — POST /waitlist now validates `consent === true` before storing; stores `consent` flag in D1; added POST /unsubscribe endpoint that deletes the email record on opt-out (right to erasure).

## Checkpoint

All changes are uncommitted. Commit and push from this point to create a back-pedal capability. Note: GitHub protected `main` requires verified commit signatures; no SSH/GPG keys are currently configured — commit will be unsigned and will fail branch protection unless an exception is made or signing keys are added.

# Privacy, Terms, and Commercial Readiness

**Product**: ModelBridge — local-first LLM/agent infrastructure (API server on port 8765, loopback-only dashboard on 127.0.0.1:8766, CLI `serve`/`dashboard`/`kill`).
**License**: Apache-2.0 open core with proprietary paid extensions (Community / Pro / Team / Enterprise tiers).
**Status**: Draft framework for commercial launch. These documents are templates, not legal advice. All policies marked **[DRAFT]** must be reviewed by qualified legal counsel before publication.

---

## 1. Privacy Policy

### Data Collection
ModelBridge is designed to run locally. The following categories of data may be collected:

- **Local operational data**: models used, context transfers, projects, agents, API calls, storage usage — stored locally on the user's machine; not transmitted to ModelBridge unless the user opts into telemetry.
- **Telemetry (opt-in only)**: anonymous usage metrics (feature usage, error rates, performance) sent to ModelBridge to improve the product. No prompts, model inputs, or model outputs are included in telemetry.
- **Account data (future)**: email address and hashed password if a user registers for Pro/Team/Enterprise services; no account system exists today.
- **Payment data**: handled entirely by Stripe; ModelBridge does not receive, store, or process credit card numbers.
- **Support data**: email, issue descriptions, and logs a user voluntarily shares when filing a support ticket.
- **Logs**: server access and error logs retained locally, including IP addresses (127.0.0.1 for local use) and timestamps.

### Data Usage
- Delivering and operating the ModelBridge API, dashboard, and CLI.
- Authenticating users and enforcing subscription entitlements for paid tiers.
- Diagnosing errors, security incidents, and performance problems.
- Anonymous product improvement (opt-in telemetry only).
- Communicating about billing, service changes, and security incidents.
- Never: selling user data, using prompts or model outputs to train models, or sharing data with third parties for marketing.

### Data Sharing
- **Stripe**: payment processing only (subscription billing for paid tiers).
- **Vendors/subprocessors**: hosting, error tracking, or customer-support tooling only under written data-processing agreements; listed in the Third-Party Services section.
- **Legal requirements**: only when required by law, a valid subpoena, or to protect safety.
- ModelBridge does not share user prompts, model inputs/outputs, or local project data with any third party.

### User Rights
Users may:
- Access a copy of their personal data on request.
- Request correction of inaccurate personal data.
- Request deletion of their personal data ("right to erasure") per the Data Deletion Policy.
- Object to or withdraw consent for telemetry at any time (local toggle; no service degradation).
- Export their data in a portable format (JSON).
- Lodge a complaint with a supervisory authority where applicable.

### Data Retention
| Data type | Retention | Notes |
|---|---|---|
| Local usage data (on user's device) | Indefinite, user-controlled | Stored locally; user may delete at any time |
| Opt-in telemetry | 18 months | Aggregated/anonymized after 90 days |
| Server access/error logs | 90 days | IP addresses truncated after 30 days |
| Account data | Until account deletion | Paid-tier data retained per tax law minimums |
| Payment records | Per tax law (typically 7 years) | Stripe retains per its own policy; ModelBridge retains only invoices |
| Support tickets | 2 years | User may request earlier deletion |

### Data Deletion
Users can request deletion of their personal data by emailing privacy@modelbridge.example or via the account dashboard (once accounts exist). Process:
1. Verify identity (email confirmation for registered users).
2. Delete personal data from ModelBridge systems within 30 days.
3. Confirm deletion in writing; note any data lawfully retained (tax, fraud prevention, security).
Deleting an account cancels any active subscription at the end of the current billing period per the Refund and Cancellation Policy.

### Third-Party Services
| Service | Purpose | Data shared |
|---|---|---|
| Stripe | Payment processing, subscription billing | Email, payment token (Stripe-side only) |
| Error tracking (TBD) | Crash and error reporting | Error logs, no personal data unless included in stack trace |
| Support desk (TBD) | Customer support ticketing | User-provided email and issue details |
| Hosting (TBD) | API/dashboard hosting for remote access | Not applicable — local-only today |

Each third party is bound by a written agreement restricting use of ModelBridge user data to the stated purpose.

### Security Measures
- **In transit**: TLS 1.2+ for all API/dashboard communications; dashboard is loopback-only by default (127.0.0.1), rejecting non-loopback hosts.
- **At rest**: user data stored on the local device; database files and logs are not encrypted by ModelBridge itself — device-level encryption (BitLocker/FileVault/LUKS) is the customer's responsibility; enterprise tier will offer optional at-rest encryption.
- **Access controls**: no user accounts today; all local users share the same access. Role-based access (admin/member/viewer) planned for Team/Enterprise.
- **Audit logs**: admin actions and data-access events logged locally; log integrity and retention per Data Protection Measures below.
- **Security testing**: regular dependency scanning (gitleaks, cargo audit), code review, and annual third-party penetration test before commercial release.
- **Incident response**: see Security Disclosure Policy; affected users notified within 72 hours of confirmed breach where legally required.

---

## 2. Terms of Service

### Service Usage
- ModelBridge is provided for local, lawful use by individuals and organizations.
- Acceptable use prohibits: illegal activity, malware generation, abuse/harassment, bypassing access controls, reverse-engineering proprietary components, or excessive automated load that impairs service.
- ModelBridge may suspend or terminate access for violations after notice (except where immediate action is required for safety or law).
- Users are responsible for keeping account credentials secure and for all activity under their account.

### Payment Terms
- **Billing cycles**: monthly or annual; annual billing discounted 10%.
- **Payment methods**: credit/debit card via Stripe; enterprise contracts invoiced annually.
- **Renewal**: subscriptions auto-renew unless cancelled at least 24 hours before the end of the billing period.
- **Refund policy**: Pro tier — 14-day money-back guarantee on first payment; no refunds for partial months after trial. Team/Enterprise — per signed contract. See Refund and Cancellation Policy.
- **Taxes**: applicable taxes (VAT/GST/sales tax) added where required by law.
- **Price changes**: ModelBridge may change pricing with 30 days' notice; changes apply at the next renewal cycle.

### Intellectual Property
- **ModelBridge software**: open-source components licensed under Apache-2.0; proprietary paid extensions licensed under separate commercial agreements. See 05-open-core-and-licensing.md.
- **User content**: users retain all rights to prompts, model inputs/outputs, projects, and data they create. ModelBridge claims no ownership.
- **Feedback**: feedback voluntarily provided to ModelBridge may be used to improve the product without obligation.
- **Trademarks**: "ModelBridge" and related branding are trademarks; use requires permission.

### Limitation of Liability
- ModelBridge is provided "as is" without warranties (see Warranty Disclaimer).
- To the maximum extent permitted by law, ModelBridge's liability is capped at the amount paid by the customer in the 12 months preceding the claim.
- ModelBridge is not liable for indirect, incidental, consequential, or punitive damages (lost profits, data loss, downtime).
- Limitations do not apply to gross negligence, willful misconduct, or where prohibited by law.

### Termination Rights
- Users may cancel their subscription at any time; access continues through the end of the paid period.
- ModelBridge may terminate or suspend accounts for ToS violations, non-payment, or legal requirements, with notice where practicable.
- Upon termination, user data is retained per Data Retention then deleted per Data Deletion Policy.

### Warranty Disclaimer
- ModelBridge and its services are provided "as is" and "as available," without warranties of any kind, express or implied, including merchantability, fitness for a particular purpose, or non-infringement.
- ModelBridge does not guarantee uninterrupted or error-free service, accuracy of model outputs, or security against all threats.

### Governing Law
- These terms are governed by the laws of **[JURISDICTION — TBD, e.g. State of Delaware, USA]**, without regard to conflict-of-law principles.
- Disputes are resolved in the state/federal courts of **[JURISDICTION — TBD]**, or by binding arbitration per **[DISPUTE RESOLUTION — TBD]**.
- EU/UK users: [additional consumer-protection clauses to be added by counsel].

---

## 3. Required Legal Documents

| # | Document | Status | Owner | Notes |
|---|---|---|---|---|
| 1 | Privacy Policy | **[DRAFT]** | Founder + legal counsel | This document (Section 1) |
| 2 | Terms of Service | **[DRAFT]** | Founder + legal counsel | This document (Section 2) |
| 3 | Acceptable Use Policy | **[PENDING]** | Founder + legal counsel | Standalone page; referenced from ToS |
| 4 | Data Retention Policy | **[PENDING]** | Engineering | Formalizes retention table in Section 1 |
| 5 | Data Deletion Policy | **[PENDING]** | Engineering + support | Formalizes deletion workflow in Section 1 |
| 6 | Security Disclosure Policy | **[PENDING]** | Security lead | Breach reporting, researcher contact, timeline |
| 7 | Cookie Policy | **[PENDING]** | — | Required only once a public website sets cookies |
| 8 | Refund and Cancellation Policy | **[PENDING]** | Founder + legal counsel | Standalone page; referenced from ToS payment terms |

---

## 4. Legal Review Requirements

- **Legal Counsel**: All eight documents above must be reviewed by a qualified legal professional before commercial launch; this draft is not legal advice.
- **Jurisdiction**: Governing law and jurisdiction TBD in ToS; recommended primary jurisdiction is where the entity is incorporated (counsel to confirm).
- **Compliance**: Map obligations against GDPR (EU/UK users), CCPA/CPRA (California residents), and other applicable laws; confirm whether ModelBridge is a controller or processor.
- **Contracts**: Review third-party agreements (Stripe, hosting, error tracking, support desk) for data-processing terms and liability allocation.
- **Insurance**: Obtain quotes for cyber liability insurance before handling paid-customer data; consider E&O insurance for paid tiers.

---

## 5. Data Protection Measures

- **Encryption**: TLS 1.2+ in transit; dashboard loopback-only by default. At-rest encryption left to device-level encryption today; optional encrypted local storage planned for Enterprise.
- **Access Controls**: no account system today (single local user). Planned: role-based access (admin/member/viewer) for Team/Enterprise, least-privilege API tokens.
- **Audit Logs**: log authentication events, subscription changes, data exports/deletions, and admin actions locally; retain 90 days; tamper-evident storage design for Enterprise.
- **Security Testing**: dependency scanning (gitleaks, cargo audit) in CI; code review on all changes; third-party penetration test before commercial release; annual retest thereafter.
- **Incident Response**: written plan covering detection, containment, investigation, user notification (within 72 hours where legally required), regulator notification, and post-incident remediation. Security researcher contact: security@modelbridge.example.

---

## 6. Commercial Launch Readiness

| Area | Criterion | Status |
|---|---|---|
| Product Maturity | Core features complete; billing/entitlement not yet implemented | Partial |
| Documentation | All 8 legal documents drafted | Draft (this doc) |
| Testing | Critical functionality tested; security test pending | Partial |
| Support | Support channel (email/ticket desk) not yet live | Pending |
| Marketing | Public website and marketing pages not yet built | Pending |
| Sales | Sales process (self-serve Stripe + enterprise contact) not defined | Pending |
| Customer Support | Support channels and SLA definitions not established | Pending |
| Legal Compliance | Legal review pending; no compliance documentation published | Pending |

---

## 7. Open Questions / Next Steps

1. Confirm legal entity and primary jurisdiction (governing law in ToS).
2. Engage qualified legal counsel to review all eight documents.
3. Choose and contract subprocessors (Stripe confirmed for payments; hosting/error-tracking/support TBD).
4. Publish privacy policy, ToS, and refund policy on the public website before accepting paid signups.
5. Implement account system, entitlement checks, and data-export/deletion endpoints to operationalize the policies above.
6. Complete penetration test and obtain cyber liability insurance before Enterprise launch.
7. Re-review this document quarterly and after any material change to data practices.

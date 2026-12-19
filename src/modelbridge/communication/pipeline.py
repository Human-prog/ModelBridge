"""Email automation pipeline orchestrator (find → build → send).

Ties together:
1. **Find** — D1Client queries Cloudflare D1 for consented, verified emails
2. **Build** — DraftBuilder composes legally-compliant drafts
3. **Send** — SendGate requires user approval before any dispatch

All steps enforce legal compliance gates (CAN-SPAM, GDPR, CASL).
No email is sent without explicit user approval.

Environment variables:
    EMAIL_AUTOMATION_D1_DATABASE   D1 database name (required for find)
    EMAIL_AUTOMATION_DRY_RUN       When "1", runs end-to-end without D1/send
    EMAIL_AUTOMATION_SEND_METHOD   "himalaya" | "smtp" | "dry-run"
    EMAIL_AUTOMATION_REQUIRE_APPROVAL  "1" = require approval (default "1")
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from .d1_client import D1Client
from .draft_builder import Draft, DraftBuilder
from .send_gate import SendGate


@dataclass
class PipelineResult:
    """Outcome of a full find → build → send run."""

    found_count: int
    built_count: int
    sent_count: int
    skipped_count: int
    results: list[dict[str, Any]] = field(default_factory=list)
    dry_run: bool = False


class EmailAutomationPipeline:
    """Orchestrates the find → build → send email workflow."""

    def __init__(
        self,
        d1_client: D1Client | None = None,
        draft_builder: DraftBuilder | None = None,
        send_gate: SendGate | None = None,
        dry_run: bool | None = None,
    ) -> None:
        self.dry_run = (
            dry_run
            if dry_run is not None
            else os.environ.get("EMAIL_AUTOMATION_DRY_RUN", "0") == "1"
        )
        self.d1 = d1_client or D1Client(dry_run=self.dry_run)
        self.builder = draft_builder or DraftBuilder()
        self.gate = send_gate or SendGate()

    # ------------------------------------------------------------------
    # Full pipeline: find → build → send
    # ------------------------------------------------------------------

    def run(
        self,
        subject_template: str = "Update from {business_name}",
        body_template: str = "Hello,\n\nThank you for joining the {business_name} early-access list.\n\nWe'll be in touch soon.\n\nBest,\n{business_name} Team",
        limit: int = 100,
        send_approved: bool = False,
    ) -> PipelineResult:
        """Execute the full pipeline.

        1. Find: query D1 for consented, verified emails
        2. Build: compose a draft for each recipient
        3. Send: request user approval, then dispatch approved drafts

        Args:
            subject_template: Template with {business_name} placeholder
            body_template: Template with {business_name} placeholder
            limit: Max emails to process from D1
            send_approved: If True, dispatch after approval; if False, only build

        Returns:
            PipelineResult with counts and per-recipient outcomes
        """
        # ---- Find ----------------------------------------------------
        consented = self.d1.list_consented_emails(limit=limit)

        # ---- Build ---------------------------------------------------
        drafts: list[Draft] = []
        for email in consented:
            draft = self.builder.compose(
                thread_id=email.id,
                to=email.email,
                subject=subject_template.format(business_name=self.builder.business_name),
                body=body_template.format(business_name=self.builder.business_name),
                consent_required=True,
                consent_verified=email.consent,
            )
            drafts.append(draft)

        # ---- Send ----------------------------------------------------
        results: list[dict[str, Any]] = []
        sent_count = 0
        skipped_count = 0

        for draft in drafts:
            entry: dict[str, Any] = {
                "to": draft.to,
                "subject": draft.subject,
                "thread_id": draft.thread_id,
                "legal_checks": draft.legal_checks,
                "consent_required": draft.consent_required,
                "consent_verified": draft.consent_verified,
            }

            # Legal gate: skip if consent not verified
            if not draft.consent_verified:
                entry["status"] = "skipped"
                entry["reason"] = "consent not verified"
                skipped_count += 1
                results.append(entry)
                continue

            # Legal gate: skip if any legal check failed
            failed_checks = [k for k, v in draft.legal_checks.items() if not v]
            if failed_checks:
                entry["status"] = "skipped"
                entry["reason"] = f"legal checks failed: {failed_checks}"
                skipped_count += 1
                results.append(entry)
                continue

            # Send gate (requires user approval unless dry-run)
            if send_approved and not self.dry_run:
                send_result = self.gate.send(draft)
                entry["status"] = "sent" if send_result.sent else "send_failed"
                entry["error"] = send_result.error
                entry["approved"] = send_result.approved
                if send_result.sent:
                    sent_count += 1
                else:
                    skipped_count += 1
            else:
                entry["status"] = "pending_approval"
                entry["error"] = None
                entry["approved"] = None
                skipped_count += 1  # not actually sent, awaiting approval

            results.append(entry)

        return PipelineResult(
            found_count=len(consented),
            built_count=len(drafts),
            sent_count=sent_count,
            skipped_count=skipped_count,
            results=results,
            dry_run=self.dry_run,
        )

    # ------------------------------------------------------------------
    # Single-recipient pipeline (for testing / manual use)
    # ------------------------------------------------------------------

    def process_one(
        self, email: str, subject: str, body: str, consent_verified: bool = True
    ) -> PipelineResult:
        """Build and (optionally) send a single email.

        Useful for manual testing or one-off sends with user approval.
        """
        draft = self.builder.compose(
            thread_id="manual",
            to=email,
            subject=subject,
            body=body,
            consent_required=True,
            consent_verified=consent_verified,
        )

        result: dict[str, Any] = {
            "to": draft.to,
            "subject": draft.subject,
            "legal_checks": draft.legal_checks,
            "consent_required": draft.consent_required,
            "consent_verified": draft.consent_verified,
        }

        if not draft.consent_verified:
            result["status"] = "skipped"
            result["reason"] = "consent not verified"
            return PipelineResult(
                found_count=1,
                built_count=1,
                sent_count=0,
                skipped_count=1,
                results=[result],
                dry_run=self.dry_run,
            )

        if self.dry_run:
            result["status"] = "dry_run"
            result["error"] = None
            return PipelineResult(
                found_count=1,
                built_count=1,
                sent_count=0,
                skipped_count=1,
                results=[result],
                dry_run=True,
            )

        send_result = self.gate.send(draft)
        result["status"] = "sent" if send_result.sent else "send_failed"
        result["error"] = send_result.error
        result["approved"] = send_result.approved

        return PipelineResult(
            found_count=1,
            built_count=1,
            sent_count=1 if send_result.sent else 0,
            skipped_count=0 if send_result.sent else 1,
            results=[result],
            dry_run=self.dry_run,
        )


def run_pipeline(
    subject_template: str = "Update from {business_name}",
    body_template: str = "Hello,\n\nThank you for joining the {business_name} early-access list.\n\nWe'll be in touch soon.\n\nBest,\n{business_name} Team",
    limit: int = 100,
    send_approved: bool = False,
) -> PipelineResult:
    """Convenience entry point for the full pipeline."""
    pipeline = EmailAutomationPipeline()
    return pipeline.run(
        subject_template=subject_template,
        body_template=body_template,
        limit=limit,
        send_approved=send_approved,
    )


if __name__ == "__main__":
    import sys

    send_approved = "--send" in sys.argv
    result = run_pipeline(send_approved=send_approved)

    print("\n" + "=" * 60)
    print("EMAIL AUTOMATION PIPELINE RESULTS")
    print("=" * 60)
    print(f"Found (consented + verified): {result.found_count}")
    print(f"Built (drafts composed):        {result.built_count}")
    print(f"Sent:                           {result.sent_count}")
    print(f"Skipped / pending:              {result.skipped_count}")
    print(f"Dry run:                        {result.dry_run}")
    print("=" * 60)

    for entry in result.results:
        status = entry["status"]
        reason = entry.get("reason", "")
        print(f"  [{status:16s}] {entry['to']:<35s} {entry['subject']} {reason}")

    if not send_approved and result.built_count > 0:
        print("\nNo emails were sent. Re-run with --send to request approval and dispatch.")
    print("=" * 60 + "\n")

"""Email dispatch with user approval (the Send step of find → build → send).

No email is ever sent without explicit user approval. Provides a dry-run
mode and an approval gate that requires the user to confirm before dispatch.

Environment variables:
    EMAIL_AUTOMATION_SEND_METHOD   "himalaya" | "smtp" | "dry-run" (default dry-run)
    EMAIL_AUTOMATION_REQUIRE_APPROVAL  "1" = require approval (default "1")
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from typing import Any


@dataclass
class SendResult:
    """Result of a send attempt."""

    approved: bool
    sent: bool
    message_id: str | None
    error: str | None
    dry_run: bool


class SendGate:
    """Controls email dispatch: approval gate + delivery."""

    def __init__(self) -> None:
        self.send_method = os.environ.get("EMAIL_AUTOMATION_SEND_METHOD", "dry-run")
        self.require_approval = os.environ.get("EMAIL_AUTOMATION_REQUIRE_APPROVAL", "1") == "1"

    # ------------------------------------------------------------------
    # Send step: approval gate
    # ------------------------------------------------------------------

    def request_approval(self, draft: Any) -> bool:
        """Present the draft to the user and request explicit approval.

        Returns True only if the user explicitly confirms. In non-interactive
        contexts (Discord, CLI without TTY), returns False and logs the
        draft for manual review.
        """
        if not self.require_approval:
            return True

        self._present_draft(draft)

        if not sys.stdin.isatty():
            # Non-interactive: cannot get user approval, log for manual review
            print(
                "\n[AUTOMATION] Non-interactive mode: draft logged for manual review. "
                "No email will be sent without explicit user approval.",
                file=sys.stderr,
            )
            return False

        try:
            response = input("\nSend this email? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return False

        return response in ("y", "yes")

    def _present_draft(self, draft: Any) -> None:
        """Print a human-readable summary of the draft for user review."""
        print("\n" + "=" * 60)
        print("EMAIL DRAFT FOR REVIEW")
        print("=" * 60)
        print(f"Thread ID:   {draft.thread_id}")
        print(f"To:          {draft.to}")
        print(f"Subject:     {draft.subject}")
        print(f"From:        {draft.in_reply_to or '(new message)'}")
        print(f"Consent required: {draft.consent_required}")
        print(f"Consent verified: {draft.consent_verified}")
        print("-" * 60)
        print("Legal compliance checks:")
        for check, passed in draft.legal_checks.items():
            status = "PASS" if passed else "FAIL"
            print(f"  [{status}] {check}")
        print("-" * 60)
        print("Body:")
        print(draft.body)
        print("=" * 60)

    # ------------------------------------------------------------------
    # Send step: dispatch
    # ------------------------------------------------------------------

    def send(self, draft: Any, dry_run: bool | None = None) -> SendResult:
        """Send a draft after approval. Returns a SendResult."""
        is_dry_run = dry_run if dry_run is not None else (self.send_method == "dry-run")

        # Approval gate
        if not self.request_approval(draft):
            return SendResult(
                approved=False,
                sent=False,
                message_id=None,
                error="User did not approve dispatch",
                dry_run=is_dry_run,
            )

        if is_dry_run:
            print(f"\n[AUTOMATION] Dry-run: would send to {draft.to} subject '{draft.subject}'")
            return SendResult(
                approved=True,
                sent=False,
                message_id=None,
                error=None,
                dry_run=True,
            )

        if self.send_method == "himalaya":
            return self._send_via_himalaya(draft)
        if self.send_method == "smtp":
            return self._send_via_smtp(draft)

        return SendResult(
            approved=True,
            sent=False,
            message_id=None,
            error=f"Unknown send method: {self.send_method}",
            dry_run=False,
        )

    def _send_via_himalaya(self, draft: Any) -> SendResult:
        """Send via himalaya SMTP (piped message input)."""
        msg = self._build_rfc822(draft)
        try:
            result = subprocess.run(  # noqa: S603
                ["himalaya", "send"],  # noqa: S607 — trusted himalaya CLI
                input=msg,
                capture_output=True,
                text=True,
                timeout=60,
                env=os.environ.copy(),
            )
            if result.returncode != 0:
                return SendResult(
                    approved=True,
                    sent=False,
                    message_id=None,
                    error=f"himalaya send failed: {result.stderr.strip()}",
                    dry_run=False,
                )
            return SendResult(
                approved=True,
                sent=True,
                message_id=None,
                error=None,
                dry_run=False,
            )
        except FileNotFoundError:
            return SendResult(
                approved=True,
                sent=False,
                message_id=None,
                error="himalaya not installed. Run: cargo install himalaya",
                dry_run=False,
            )

    def _send_via_smtp(self, draft: Any) -> SendResult:
        """Placeholder for SMTP dispatch via existing email.py."""
        # Delegate to ModelBridge's existing SMTP transport
        from modelbridge.communication.email import send_email  # type: ignore

        try:
            send_email(
                email=draft.to,
                subject=draft.subject,
                body=draft.body,
                from_address=draft.in_reply_to,
            )
            return SendResult(
                approved=True,
                sent=True,
                message_id=None,
                error=None,
                dry_run=False,
            )
        except Exception as exc:
            return SendResult(
                approved=True,
                sent=False,
                message_id=None,
                error=str(exc),
                dry_run=False,
            )

    @staticmethod
    def _build_rfc822(draft: Any) -> str:
        """Build an RFC 822 message string for himalaya send."""
        lines = [
            f"To: {draft.to}",
            f"Subject: {draft.subject}",
            "",
            draft.body,
        ]
        return "\n".join(lines)

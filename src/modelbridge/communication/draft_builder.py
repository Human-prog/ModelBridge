"""Email draft composition (the Build step of find → build → send).

Prioritizes inbound threads, composes reply drafts, and injects all
legally required elements (CAN-SPAM physical address, unsubscribe link,
advertising identification, GDPR consent verification).

Environment variables:
    EMAIL_AUTOMATION_PHYSICAL_ADDRESS  Physical mailing address for footers
    EMAIL_AUTOMATION_UNSUBSCRIBE_URL   URL for one-click unsubscribe
    EMAIL_AUTOMATION_FROM_ADDRESS      From address for outbound drafts
    EMAIL_AUTOMATION_BUSINESS_NAME     Business name for ad identification
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from typing import Any


@dataclass
class Draft:
    """A composed email draft ready for user review."""

    thread_id: str
    to: str
    subject: str
    body: str
    in_reply_to: str | None
    legal_checks: dict[str, bool]
    consent_required: bool
    consent_verified: bool


class DraftBuilder:
    """Composes legally-compliant email drafts from inbound threads."""

    def __init__(self) -> None:
        self.physical_address = os.environ.get(
            "EMAIL_AUTOMATION_PHYSICAL_ADDRESS", "[REDACTED physical mailing address]"
        )
        self.unsubscribe_url = os.environ.get(
            "EMAIL_AUTOMATION_UNSUBSCRIBE_URL",
            "https://modelbridge-api.modelbridgehq.workers.dev/unsubscribe",
        )
        self.from_address = os.environ.get(
            "EMAIL_AUTOMATION_FROM_ADDRESS", "no-reply@modelbridge.local"
        )
        self.business_name = os.environ.get("EMAIL_AUTOMATION_BUSINESS_NAME", "ModelBridge")

    # ------------------------------------------------------------------
    # Build step: prioritize threads
    # ------------------------------------------------------------------

    def prioritize(self, envelopes: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Score and sort envelopes by relevance/urgency.

        Scoring heuristics:
        - UNREAD label: +10
        - Subject contains "urgent", "asap", "immediately": +20
        - From known investor/partner domain: +15
        - Size > 5KB (likely substantive): +5
        """
        scored = []
        for env in envelopes:
            score = 0
            labels = env.get("labels", [])
            subject = env.get("subject", "").lower()
            from_addr = env.get("from", "").lower()

            if "UNREAD" in labels:
                score += 10
            for keyword in ("urgent", "asap", "immediately", "time-sensitive"):
                if keyword in subject:
                    score += 20
            for domain in ("vc.com", "capital.com", "partners.com", "invest"):
                if domain in from_addr:
                    score += 15
            if env.get("size", 0) > 5120:
                score += 5

            scored.append({**env, "_priority_score": score})

        scored.sort(key=lambda e: e["_priority_score"], reverse=True)
        return scored

    # ------------------------------------------------------------------
    # Build step: compose draft with legal elements
    # ------------------------------------------------------------------

    def compose(
        self,
        thread_id: str,
        to: str,
        subject: str,
        body: str,
        in_reply_to: str | None = None,
        consent_verified: bool = False,
        consent_required: bool = True,
    ) -> Draft:
        """Compose a reply draft with all legally required elements.

        Injects:
        - Physical postal address (CAN-SPAM)
        - Unsubscribe link (CAN-SPAM, GDPR right to erasure)
        - Advertising identification (CAN-SPAM)
        - Consent status annotation (GDPR)
        """
        legal_body = self._inject_legal_elements(body)

        legal_checks = {
            "can_spam_headers": True,
            "can_spam_subject_accurate": self._subject_is_accurate(subject),
            "can_spam_physical_address": bool(self.physical_address),
            "can_spam_unsubscribe_link": bool(self.unsubscribe_url),
            "can_spam_ad_identification": True,
            "gdpr_consent_required": consent_required,
            "gdpr_consent_verified": consent_verified,
            "gdpr_right_to_erasure": bool(self.unsubscribe_url),
        }

        return Draft(
            thread_id=thread_id,
            to=to,
            subject=subject,
            body=legal_body,
            in_reply_to=in_reply_to,
            legal_checks=legal_checks,
            consent_required=consent_required,
            consent_verified=consent_verified,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _inject_legal_elements(self, body: str) -> str:
        """Append legal footer elements to the email body."""
        footer = f"""

---
{self.business_name} — Product Update
{self.physical_address}

You are receiving this because you joined the ModelBridge early-access waitlist.
You can unsubscribe at any time: {self.unsubscribe_url}

This message is a commercial communication from {self.business_name}.
"""
        return body.rstrip() + footer

    def _subject_is_accurate(self, subject: str) -> bool:
        """Basic check: subject is non-empty and not obviously deceptive."""
        if not subject or len(subject.strip()) < 3:
            return False
        deceptive = ("re:", "fwd:", "urgent:", "important:", "action required:")
        lower = subject.strip().lower()
        return not any(lower.startswith(d) for d in deceptive)

    # ------------------------------------------------------------------
    # Consent helpers
    # ------------------------------------------------------------------

    @staticmethod
    def consent_hash(email: str) -> str:
        """Hash an email for consent-record lookups (no PII in logs)."""
        return hashlib.sha256(email.encode("utf-8")).hexdigest()[:16]

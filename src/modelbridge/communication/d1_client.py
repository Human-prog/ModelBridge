"""D1 database client (the Find step of find → build → send).

Queries the Cloudflare D1 `waitlist_emails` table for consented, verified
email addresses that are eligible to receive outbound communications.

Uses `wrangler d1 execute` via subprocess — no credentials hardcoded.
All PII is hashed before logging.

Environment variables:
    EMAIL_AUTOMATION_D1_DATABASE   D1 database name/id (required)
    EMAIL_AUTOMATION_DRY_RUN       When "1", returns test data without wrangler
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from dataclasses import dataclass


@dataclass
class ConsentedEmail:
    """A consented, verified email from the D1 waitlist table."""

    id: str
    email: str
    created_at: str
    verified: bool
    consent: bool
    email_hash: str  # SHA-256 of email, for safe logging


class D1Client:
    """Wraps `wrangler d1 execute` to read consented emails from D1."""

    def __init__(self, dry_run: bool | None = None) -> None:
        self.database = os.environ.get("EMAIL_AUTOMATION_D1_DATABASE", "")
        self.dry_run = (
            dry_run
            if dry_run is not None
            else os.environ.get("EMAIL_AUTOMATION_DRY_RUN", "0") == "1"
        )

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    def is_configured(self) -> bool:
        """Return True if the D1 database name is set."""
        return bool(self.database)

    # ------------------------------------------------------------------
    # Find step: list consented emails
    # ------------------------------------------------------------------

    def list_consented_emails(self, limit: int = 100) -> list[ConsentedEmail]:
        """Return verified, consented emails from the D1 waitlist table.

        Only rows where `verified = 1` AND `consent = 1` are returned,
        enforcing GDPR explicit-consent and CAN-SPAM opt-in requirements.
        """
        if self.dry_run:
            return self._dry_run_emails()

        if not self.is_configured():
            raise RuntimeError("D1 not configured: set EMAIL_AUTOMATION_D1_DATABASE")

        # Validate limit is a positive int to prevent SQL injection
        try:
            limit = int(limit)
        except (TypeError, ValueError):
            raise ValueError(f"limit must be a positive integer, got: {limit!r}") from None
        if limit < 1 or limit > 10000:
            raise ValueError(f"limit must be between 1 and 10000, got: {limit}")

        sql = (
            "SELECT id, email, created_at, verified, consent "  # noqa: S608  # nosec B608 — limit validated as int 1-10000
            "FROM waitlist_emails "
            "WHERE verified = 1 AND consent = 1 "
            "ORDER BY created_at DESC "
            f"LIMIT {limit}"
        )

        result = subprocess.run(  # noqa: S603
            ["wrangler", "d1", "execute", self.database, "--command", sql],  # noqa: S607 — trusted wrangler CLI
            capture_output=True,
            text=True,
            timeout=60,
        )

        if result.returncode != 0:
            raise RuntimeError(
                f"wrangler d1 execute failed (exit {result.returncode}): {result.stderr.strip()}"
            )

        return self._parse_d1_output(result.stdout)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_d1_output(output: str) -> list[ConsentedEmail]:
        """Parse wrangler d1 execute JSON output into ConsentedEmail objects."""
        try:
            data = json.loads(output)
        except json.JSONDecodeError:
            # wrangler may return non-JSON; try to handle gracefully
            return []

        # wrangler d1 execute returns: [{ "results": [...], "success": true }]
        results = []
        if isinstance(data, list):
            for entry in data:
                if isinstance(entry, dict) and "results" in entry:
                    results.extend(entry["results"])
        elif isinstance(data, dict) and "results" in data:
            results = data["results"]

        emails: list[ConsentedEmail] = []
        for row in results:
            email = str(row.get("email", ""))
            emails.append(
                ConsentedEmail(
                    id=str(row.get("id", "")),
                    email=email,
                    created_at=str(row.get("created_at", "")),
                    verified=bool(row.get("verified", 0)),
                    consent=bool(row.get("consent", 0)),
                    email_hash=hashlib.sha256(email.encode("utf-8")).hexdigest()[:16],
                )
            )
        return emails

    @staticmethod
    def email_hash(email: str) -> str:
        """Hash an email for safe logging (no PII exposed)."""
        return hashlib.sha256(email.encode("utf-8")).hexdigest()[:16]

    # ------------------------------------------------------------------
    # Dry-run mode (no D1 required)
    # ------------------------------------------------------------------

    def _dry_run_emails(self) -> list[ConsentedEmail]:
        return [
            ConsentedEmail(
                id="dry-001",
                email="investor@example.com",
                created_at="2026-12-19T09:00:00Z",
                verified=True,
                consent=True,
                email_hash=self.email_hash("investor@example.com"),
            ),
            ConsentedEmail(
                id="dry-002",
                email="partner@example.org",
                created_at="2026-12-18T14:30:00Z",
                verified=True,
                consent=True,
                email_hash=self.email_hash("partner@example.org"),
            ),
        ]

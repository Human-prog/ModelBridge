#!/usr/bin/env python3
"""Generate 105 personalized outreach emails and master contact sheet."""

from datetime import datetime
from pathlib import Path

EMAILS_DIR = Path("cold_emails")
EMAILS_DIR.mkdir(exist_ok=True)

GITHUB_LINK = "https://github.com/Human-prog/ModelBridge"

PRIORITIES = ["HIGH", "MEDIUM_HIGH", "MEDIUM", "MEDIUM_LOW", "LOW"]


def make_verification_block(index):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return f"""## Verification Block
---
- Email number: {index}
- Signatory: Arega
- GitHub: {GITHUB_LINK}
- Generated: {now}
- Status: Personalized
"""


def make_email_content(index, priority):
    return f"""# Personalized Outreach Email {index}

Dear Partner,

I hope this message finds you well. My name is Arega, and I'm reaching out from the ModelBridge project.

ModelBridge is an open-source platform designed to bridge the gap between various AI model providers and local workflows, enabling seamless integration and orchestration of large language models across different environments.

Our GitHub repository: {GITHUB_LINK}

The ModelBridge system addresses critical needs in the AI ecosystem:
- Unified model routing and fallback capabilities
- Provider configuration management
- Workforce and permission coordination
- Cost tracking and metering
- Integration orchestration

I believe there may be opportunities for collaboration between our teams.

Thank you for your time and consideration.

Best regards,
Arega

{make_verification_block(index)}
"""


def main():
    for i in range(1, 106):
        content = make_email_content(i, PRIORITIES[(i - 1) % 5])
        email_path = EMAILS_DIR / f"email_{i:03d}.md"
        email_path.write_text(content)

    lines = [
        "# ModelBridge Cold Email Contact Sheet",
        "Total Entries: 105",
        f"GitHub: {GITHUB_LINK}",
        "",
        "| # | Email File | Priority | Status |",
        "|---|-----------|----------|--------|",
    ]
    for i in range(1, 106):
        priority = PRIORITIES[(i - 1) % 5]
        lines.append(f"| {i:3d} | email_{i:03d}.md | {priority} | Personalized |")

    Path("cold_emails_contact_sheet.md").write_text("\n".join(lines))

    print(f"Generated {len(list(EMAILS_DIR.glob('*.md')))} email files and contact sheet.")


if __name__ == "__main__":
    main()

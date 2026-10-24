"""GitHub issue and PR automation helpers.

Phase 19: Optional GitHub and Workflow automation.

Provides helpers for automating GitHub issue and pull request interactions.
All functions return structured data - they do not make network calls directly.
Callers integrate with the GitHub API using their own credential management
(SecureCore credentials never logged or serialized).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass
class IssueComment:
    """A comment on a GitHub issue or pull request."""

    body: str
    issue_number: int
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    author: str = "modelbridge-bot"

    def to_dict(self) -> dict[str, Any]:
        return {
            "body": self.body,
            "issue_number": self.issue_number,
            "created_at": self.created_at,
            "author": self.author,
        }


@dataclass
class IssueLabel:
    """A GitHub issue label."""

    name: str
    color: str = "ffffff"
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "color": self.color,
            "description": self.description,
        }


@dataclass
class IssueAction:
    """A planned action on a GitHub issue - never executed automatically."""

    action: str  # comment, label, close, reopen, assign
    issue_number: int
    body: str | None = None
    labels: list[str] | None = None
    assignees: list[str] | None = None
    reason: str = ""
    requires_approval: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "issue_number": self.issue_number,
            "body": self.body,
            "labels": self.labels,
            "assignees": self.assignees,
            "reason": self.reason,
            "requires_approval": self.requires_approval,
        }


class IssueAutomationPlanner:
    """Plans GitHub issue automation actions without executing them.

    All actions require explicit approval before execution. This class
    only generates plans - it does not make any API calls.
    """

    def __init__(self, repo: str) -> None:
        self.repo = repo

    def plan_label_issue(
        self,
        issue_number: int,
        labels: list[str],
        reason: str = "Auto-label based on content",
    ) -> IssueAction:
        """Plan to add labels to an issue.

        Args:
            issue_number: The issue number.
            labels: List of label names to add.
            reason: Human-readable reason for the action.

        Returns:
            An IssueAction that requires approval before execution.
        """
        return IssueAction(
            action="label",
            issue_number=issue_number,
            labels=labels,
            reason=reason,
        )

    def plan_comment_issue(
        self,
        issue_number: int,
        body: str,
        reason: str = "Auto-comment based on template",
    ) -> IssueAction:
        """Plan to comment on an issue.

        Args:
            issue_number: The issue number.
            body: The comment body text.
            reason: Human-readable reason for the action.

        Returns:
            An IssueAction that requires approval before execution.
        """
        return IssueAction(
            action="comment",
            issue_number=issue_number,
            body=body,
            reason=reason,
        )

    def plan_close_issue(
        self,
        issue_number: int,
        reason: str = "Auto-close based on criteria",
    ) -> IssueAction:
        """Plan to close an issue.

        Args:
            issue_number: The issue number.
            reason: Human-readable reason for the action.

        Returns:
            An IssueAction that requires approval before execution.
        """
        return IssueAction(
            action="close",
            issue_number=issue_number,
            reason=reason,
        )

    def plan_reopen_issue(
        self,
        issue_number: int,
        reason: str = "Auto-reopen based on criteria",
    ) -> IssueAction:
        """Plan to reopen an issue.

        Args:
            issue_number: The issue number.
            reason: Human-readable reason for the action.

        Returns:
            An IssueAction that requires approval before execution.
        """
        return IssueAction(
            action="reopen",
            issue_number=issue_number,
            reason=reason,
        )

    def plan_assign_issue(
        self,
        issue_number: int,
        assignees: list[str],
        reason: str = "Auto-assign based on criteria",
    ) -> IssueAction:
        """Plan to assign an issue to users.

        Args:
            issue_number: The issue number.
            assignees: List of GitHub usernames to assign.
            reason: Human-readable reason for the action.

        Returns:
            An IssueAction that requires approval before execution.
        """
        return IssueAction(
            action="assign",
            issue_number=issue_number,
            assignees=assignees,
            reason=reason,
        )


class IssueTemplatePlanner:
    """Generates issue templates for common ModelBridge workflows."""

    @staticmethod
    def bug_report_template() -> dict[str, Any]:
        """Return a bug report issue template."""
        return {
            "name": "Bug Report",
            "about": "Create a report to help us improve ModelBridge",
            "title": "[Bug] ",
            "labels": ["bug"],
            "body": {
                "type": "markdown",
                "attributes": {
                    "value": """### Describe the bug
A clear and concise description of what the bug is.

### To Reproduce
Steps to reproduce the behavior:
1. Go to '...'
2. Click on '....'
3. Scroll down to '....'
4. See error

### Expected behavior
A clear and concise description of what you expected to happen.

### Screenshots
If applicable, add screenshots to help explain your problem.

### Environment
- OS: [e.g. macOS 14.5, Windows 11, Ubuntu 22.04]
- ModelBridge version: [e.g. 0.6.0]
- Provider: [e.g. ollama, openai-compatible]
- Platform: [e.g. opencode, cursor, openclaw]

### Additional context
Add any other context about the problem here.
""",
                },
            },
        }

    @staticmethod
    def feature_request_template() -> dict[str, Any]:
        """Return a feature request issue template."""
        return {
            "name": "Feature Request",
            "about": "Suggest an idea for ModelBridge",
            "title": "[Feature] ",
            "labels": ["enhancement"],
            "body": {
                "type": "markdown",
                "attributes": {
                    "value": """### Is your feature request related to a problem? Please describe.
A clear and concise description of what the problem is. Ex. I'm always frustrated when [...]

### Describe the solution you'd like
A clear and concise description of what you want to happen.

### Describe alternatives you've considered
A clear and concise description of any alternative solutions or features you've considered.

### Additional context
Add any other context or screenshots about the feature request here.
""",
                },
            },
        }

    @staticmethod
    def provider_request_template() -> dict[str, Any]:
        """Return a new provider request issue template."""
        return {
            "name": "New Provider Request",
            "about": "Request support for a new model provider",
            "title": "[Provider] ",
            "labels": ["enhancement", "new-provider"],
            "body": {
                "type": "markdown",
                "attributes": {
                    "value": """### Provider Name
What is the name of the provider?

### Provider Website
What is the URL of the provider's website or documentation?

### API Type
What type of API does the provider use?
- [ ] OpenAI-compatible
- [ ] Ollama
- [ ] Anthropic
- [ ] Other (please specify)

### Authentication
How does the provider authenticate requests?
- [ ] API key
- [ ] OAuth
- [ ] No authentication
- [ ] Other (please specify)

### Models
What models does the provider offer?

### Additional Context
Add any other context about the provider request here.
""",
                },
            },
        }


class PRAutomationPlanner:
    """Plans GitHub pull request automation actions without executing them."""

    def __init__(self, repo: str) -> None:
        self.repo = repo

    def plan_label_pr(
        self,
        pr_number: int,
        labels: list[str],
        reason: str = "Auto-label based on content",
    ) -> IssueAction:
        """Plan to add labels to a pull request."""
        return IssueAction(
            action="label",
            issue_number=pr_number,
            labels=labels,
            reason=reason,
        )

    def plan_comment_pr(
        self,
        pr_number: int,
        body: str,
        reason: str = "Auto-comment based on template",
    ) -> IssueAction:
        """Plan to comment on a pull request."""
        return IssueAction(
            action="comment",
            issue_number=pr_number,
            body=body,
            reason=reason,
        )

    def plan_assign_pr(
        self,
        pr_number: int,
        assignees: list[str],
        reason: str = "Auto-assign based on criteria",
    ) -> IssueAction:
        """Plan to assign a pull request to users."""
        return IssueAction(
            action="assign",
            issue_number=pr_number,
            assignees=assignees,
            reason=reason,
        )


def create_issue_planner(repo: str) -> IssueAutomationPlanner:
    """Create an issue automation planner for a repository.

    Args:
        repo: The repository in "owner/name" format.

    Returns:
        An IssueAutomationPlanner instance.
    """
    return IssueAutomationPlanner(repo)


def create_pr_planner(repo: str) -> PRAutomationPlanner:
    """Create a PR automation planner for a repository.

    Args:
        repo: The repository in "owner/name" format.

    Returns:
        A PRAutomationPlanner instance.
    """
    return PRAutomationPlanner(repo)

"""ModelBridge optional GitHub and Workflow automation.

Phase 19: optional developer automation that is off by default.

Deliverables:
  - GitHub integration (repository/CI visibility helpers) gated behind
    explicit configuration and SecureCore credentials
  - Minimal documented scopes
  - Separate workflow repository interop remains a future hook, not a dependency

Acceptance criteria:
  - Disabled by default; enabling requires explicit configuration and a
    stored credential; all use is audited
  - Scopes are minimal and documented; tokens are never logged or serialized
  - The entire local workflow (discover/switch/route) works with this phase
    disabled (tests)
  - No run-time hard dependency on GitHub or Workflow
"""

from __future__ import annotations

from modelbridge.workflow.github_actions import (
    GitHubActionsGenerator,
    WorkflowConfig,
    WorkflowJob,
    WorkflowStep,
    create_modelbridge_ci_workflow,
    write_workflow_file,
)
from modelbridge.workflow.issue_automation import (
    IssueAction,
    IssueAutomationPlanner,
    IssueComment,
    IssueLabel,
    IssueTemplatePlanner,
    PRAutomationPlanner,
    create_issue_planner,
    create_pr_planner,
)
from modelbridge.workflow.webhook import (
    WebhookEvent,
    WebhookHandler,
    create_webhook_handler,
)
from modelbridge.workflow.workflow_manager import (
    GitHubCredentialRef,
    ResourcePolicy,
    WorkflowManager,
    WorkflowPhase,
    create_workflow_manager,
)

__all__ = [
    "GitHubActionsGenerator",
    "GitHubCredentialRef",
    "IssueAction",
    "IssueAutomationPlanner",
    "IssueComment",
    "IssueLabel",
    "IssueTemplatePlanner",
    "PRAutomationPlanner",
    "ResourcePolicy",
    "WebhookEvent",
    "WebhookHandler",
    "WorkflowConfig",
    "WorkflowJob",
    "WorkflowManager",
    "WorkflowPhase",
    "WorkflowStep",
    "create_issue_planner",
    "create_modelbridge_ci_workflow",
    "create_pr_planner",
    "create_webhook_handler",
    "create_workflow_manager",
    "write_workflow_file",
]

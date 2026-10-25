"""Unit tests for workflow module (Phase 19)."""

from __future__ import annotations

from pathlib import Path

import pytest

from modelbridge.workflow import (
    GitHubActionsGenerator,
    IssueAutomationPlanner,
    IssueTemplatePlanner,
    PRAutomationPlanner,
    WebhookEvent,
    WebhookHandler,
    WorkflowConfig,
    WorkflowJob,
    WorkflowManager,
    WorkflowPhase,
    WorkflowStep,
    create_issue_planner,
    create_modelbridge_ci_workflow,
    create_pr_planner,
    create_webhook_handler,
    create_workflow_manager,
    write_workflow_file,
)


class TestWorkflowManager:
    def test_default_disabled(self) -> None:
        manager = WorkflowManager()
        assert manager.phase == WorkflowPhase.DISABLED
        assert manager.is_enabled is False
        assert manager.get_credential_ref() is None

    def test_enable_with_credential(self) -> None:
        manager = WorkflowManager()
        manager.enable("secore:abc123")
        assert manager.phase == WorkflowPhase.ENABLED
        assert manager.is_enabled is True
        assert manager.get_credential_ref() == "secore:abc123"
        assert manager.get_scopes() == ("repo", "read:user")

    def test_enable_with_custom_scopes(self) -> None:
        manager = WorkflowManager()
        manager.enable("secore:abc123", scopes=("repo",))
        assert manager.get_scopes() == ("repo",)

    def test_enable_rejects_blank_ref(self) -> None:
        manager = WorkflowManager()
        with pytest.raises(ValueError, match="blank"):
            manager.enable("")

    def test_enable_rejects_empty_scopes(self) -> None:
        manager = WorkflowManager()
        with pytest.raises(ValueError, match="scope"):
            manager.enable("secore:abc123", scopes=())

    def test_disable_clears_credential(self) -> None:
        manager = WorkflowManager()
        manager.enable("secore:abc123")
        assert manager.is_enabled is True
        manager.disable()
        assert manager.phase == WorkflowPhase.DISABLED
        assert manager.get_credential_ref() is None

    def test_check_dependency_no_hard_dependency(self) -> None:
        manager = WorkflowManager()
        result = manager.check_dependency()
        assert result["hard_dependency"] is False
        assert result["local_workflow_works_disabled"] is True
        assert result["phase"] == "disabled"
        assert result["credential_configured"] is False

    def test_audit_github_api_call_respects_audit_flag(self) -> None:
        manager = WorkflowManager()
        # Should not raise even with audit_all_use=False
        manager.config.audit_all_use = False
        manager.audit_github_api_call("/repos", "GET", "success")

    def test_create_workflow_manager_factory(self) -> None:
        manager = create_workflow_manager(enabled=True, github_credential_ref="secore:xyz")
        assert manager.is_enabled is True
        assert manager.get_credential_ref() == "secore:xyz"


class TestGitHubActionsGenerator:
    def test_generate_basic_workflow(self) -> None:
        config = WorkflowConfig(
            name="Test CI",
            on_push=["main"],
            jobs=[
                WorkflowJob(
                    job_id="test",
                    name="Test",
                    steps=[
                        WorkflowStep(name="Checkout", uses="actions/checkout@v4"),
                        WorkflowStep(name="Run tests", run="pytest"),
                    ],
                ),
            ],
        )
        gen = GitHubActionsGenerator(config)
        yaml = gen.generate()
        assert "name: Test CI" in yaml
        assert "jobs:" in yaml
        assert "test:" in yaml

    def test_create_modelbridge_ci_workflow(self) -> None:
        config = create_modelbridge_ci_workflow()
        assert config.name == "ModelBridge CI"
        assert len(config.jobs) >= 4
        gen = GitHubActionsGenerator(config)
        yaml = gen.generate()
        assert "lint" in yaml
        assert "test" in yaml
        assert "security" in yaml

    def test_write_workflow_file(self, tmp_path: Path) -> None:
        config = create_modelbridge_ci_workflow()
        output = tmp_path / "ci.yml"
        result = write_workflow_file(config, output)
        assert result == output
        assert output.exists()
        content = output.read_text()
        assert "ModelBridge CI" in content


class TestWebhookHandler:
    def test_handle_event_without_secret(self) -> None:
        handler = WebhookHandler()
        event = handler.handle_event(
            "push",
            {"repository": {"full_name": "owner/repo"}, "sender": {"login": "user"}},
        )
        assert event.event_type == "push"
        assert event.repository == "owner/repo"
        assert event.sender == "user"
        assert event.verified is False

    def test_verify_signature_with_secret(self) -> None:
        handler = WebhookHandler(webhook_secret="mysecret")  # noqa: S106
        import hashlib
        import hmac

        body = b'{"test": true}'
        sig = "sha256=" + hmac.new(b"mysecret", body, hashlib.sha256).hexdigest()
        assert handler.verify_signature(body, sig) is True
        assert handler.verify_signature(body, "sha256=wrong") is False
        assert handler.verify_signature(body, None) is False

    def test_register_and_dispatch_handler(self) -> None:
        handler = WebhookHandler()
        called = []

        def my_handler(event: WebhookEvent) -> None:
            called.append(event.event_type)

        handler.register_handler("push", my_handler)
        handler.handle_event(
            "push", {"repository": {"full_name": "owner/repo"}, "sender": {"login": "user"}}
        )
        assert "push" in called

    def test_get_events_filter(self) -> None:
        handler = WebhookHandler()
        handler.handle_event(
            "push", {"repository": {"full_name": "owner/repo"}, "sender": {"login": "user"}}
        )
        handler.handle_event(
            "issues", {"repository": {"full_name": "owner/repo"}, "sender": {"login": "user"}}
        )
        assert len(handler.get_events("push")) == 1
        assert len(handler.get_events("issues")) == 1
        assert len(handler.get_events()) == 2

    def test_create_webhook_handler(self) -> None:
        handler = create_webhook_handler(webhook_secret="secret")  # noqa: S106
        assert handler.webhook_secret == "secret"  # noqa: S105


class TestIssueAutomation:
    def test_plan_label_issue(self) -> None:
        planner = IssueAutomationPlanner("owner/repo")
        action = planner.plan_label_issue(42, ["bug", "priority"])
        assert action.action == "label"
        assert action.issue_number == 42
        assert action.labels == ["bug", "priority"]
        assert action.requires_approval is True

    def test_plan_comment_issue(self) -> None:
        planner = IssueAutomationPlanner("owner/repo")
        action = planner.plan_comment_issue(42, "Please fix this")
        assert action.action == "comment"
        assert action.body == "Please fix this"

    def test_plan_close_issue(self) -> None:
        planner = IssueAutomationPlanner("owner/repo")
        action = planner.plan_close_issue(42, reason="Duplicate")
        assert action.action == "close"
        assert action.reason == "Duplicate"

    def test_plan_assign_issue(self) -> None:
        planner = IssueAutomationPlanner("owner/repo")
        action = planner.plan_assign_issue(42, ["alice", "bob"])
        assert action.action == "assign"
        assert action.assignees == ["alice", "bob"]

    def test_issue_template_planner(self) -> None:
        template = IssueTemplatePlanner.bug_report_template()
        assert template["name"] == "Bug Report"
        assert "bug" in template["labels"]

    def test_pr_automation_planner(self) -> None:
        planner = PRAutomationPlanner("owner/repo")
        action = planner.plan_label_pr(10, ["enhancement"])
        assert action.action == "label"
        assert action.issue_number == 10

    def test_create_issue_planner(self) -> None:
        planner = create_issue_planner("owner/repo")
        assert planner.repo == "owner/repo"

    def test_create_pr_planner(self) -> None:
        planner = create_pr_planner("owner/repo")
        assert planner.repo == "owner/repo"

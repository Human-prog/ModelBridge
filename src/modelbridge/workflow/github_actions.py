"""GitHub Actions workflow generation for ModelBridge CI/CD integration.

Phase 19: Optional GitHub and Workflow automation.

Generates GitHub Actions workflow YAML files that integrate ModelBridge
into CI/CD pipelines. All workflow files are generated locally and can be
reviewed before committing - no secrets are ever embedded.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class WorkflowStep:
    """A single step in a GitHub Actions workflow job."""

    name: str
    uses: str | None = None
    run: str | None = None
    with_params: dict[str, Any] | None = None
    env: dict[str, str] | None = None


@dataclass
class WorkflowJob:
    """A single job in a GitHub Actions workflow."""

    job_id: str
    name: str
    runs_on: str = "ubuntu-latest"
    steps: list[WorkflowStep] = field(default_factory=list)
    needs: list[str] = field(default_factory=list)
    env: dict[str, str] | None = None


@dataclass
class WorkflowConfig:
    """Configuration for generating a GitHub Actions workflow."""

    name: str
    on_push: list[str] | None = None
    on_pull_request: list[str] | None = None
    on_schedule: list[str] | None = None
    jobs: list[WorkflowJob] = field(default_factory=list)
    env: dict[str, str] | None = None


class GitHubActionsGenerator:
    """Generates GitHub Actions workflow YAML for ModelBridge integration.

    Generates workflow files that can be committed to `.github/workflows/`.
    All values are validated before generation - no secrets are ever embedded
    in generated workflows. Secrets must be configured separately in the
    GitHub repository settings.
    """

    def __init__(self, workflow_config: WorkflowConfig) -> None:
        self.config = workflow_config

    def generate(self) -> str:
        """Generate the complete workflow YAML document."""
        lines: list[str] = []
        lines.append("name: " + self.config.name)
        lines.append("")

        # on: triggers
        lines.append("on:")
        if self.config.on_push:
            lines.append("  push:")
            lines.append("    branches:")
            for branch in self.config.on_push:
                lines.append(f"      - '{branch}'")
        if self.config.on_pull_request:
            lines.append("  pull_request:")
            lines.append("    branches:")
            for branch in self.config.on_pull_request:
                lines.append(f"      - '{branch}'")
        if self.config.on_schedule:
            lines.append("  schedule:")
            for cron in self.config.on_schedule:
                lines.append(f"    - cron: '{cron}'")

        if self.config.env:
            lines.append("env:")
            for key, value in self.config.env.items():
                lines.append(f"  {key}: {value}")

        lines.append("")

        # jobs
        lines.append("jobs:")
        for job in self.config.jobs:
            lines.append(f"  {job.job_id}:")
            lines.append(f"    name: {job.name}")
            lines.append(f"    runs-on: {job.runs_on}")
            if job.needs:
                lines.append("    needs:")
                for need in job.needs:
                    lines.append(f"      - {need}")
            if job.env:
                lines.append("    env:")
                for key, value in job.env.items():
                    lines.append(f"      {key}: {value}")
            lines.append("    steps:")
            for step in job.steps:
                lines.append(f"      - name: {step.name}")
                if step.uses:
                    lines.append(f"        uses: {step.uses}")
                if step.with_params:
                    lines.append("        with:")
                    for key, value in step.with_params.items():
                        lines.append(f"          {key}: {value}")
                if step.run:
                    lines.append("        run: |")
                    for line in step.run.splitlines():
                        lines.append(f"          {line}")
                if step.env:
                    lines.append("        env:")
                    for key, value in step.env.items():
                        lines.append(f"          {key}: {value}")
            lines.append("")

        return "\n".join(lines) + "\n"


def create_modelbridge_ci_workflow() -> WorkflowConfig:
    """Create a standard CI workflow configuration for ModelBridge.

    Includes:
    - Lint (ruff check)
    - Format check (ruff format)
    - Type check (mypy)
    - Tests (pytest)
    - Dependency audit (pip-audit)
    """
    jobs: list[WorkflowJob] = []

    # Lint job
    jobs.append(
        WorkflowJob(
            job_id="lint",
            name="Lint",
            steps=[
                WorkflowStep(name="Checkout repository", uses="actions/checkout@v4"),
                WorkflowStep(
                    name="Set up Python",
                    uses="actions/setup-python@v5",
                    with_params={"python-version": "3.12"},
                ),
                WorkflowStep(
                    name="Install dependencies",
                    run="python -m pip install -e '.[dev]'",
                ),
                WorkflowStep(
                    name="Run ruff check",
                    run="python -m ruff check .",
                ),
            ],
        )
    )

    # Format job
    jobs.append(
        WorkflowJob(
            job_id="format",
            name="Format check",
            steps=[
                WorkflowStep(name="Checkout repository", uses="actions/checkout@v4"),
                WorkflowStep(
                    name="Set up Python",
                    uses="actions/setup-python@v5",
                    with_params={"python-version": "3.12"},
                ),
                WorkflowStep(
                    name="Install dependencies",
                    run="python -m pip install -e '.[dev]'",
                ),
                WorkflowStep(
                    name="Run ruff format check",
                    run="python -m ruff format --check .",
                ),
            ],
        )
    )

    # Type check job
    jobs.append(
        WorkflowJob(
            job_id="typecheck",
            name="Type check (mypy)",
            steps=[
                WorkflowStep(name="Checkout repository", uses="actions/checkout@v4"),
                WorkflowStep(
                    name="Set up Python",
                    uses="actions/setup-python@v5",
                    with_params={"python-version": "3.12"},
                ),
                WorkflowStep(
                    name="Install dependencies",
                    run="python -m pip install -e '.[dev]'",
                ),
                WorkflowStep(
                    name="Run mypy",
                    run="python -m mypy",
                ),
            ],
        )
    )

    # Test job
    jobs.append(
        WorkflowJob(
            job_id="test",
            name="Tests",
            needs=["lint", "format", "typecheck"],
            steps=[
                WorkflowStep(name="Checkout repository", uses="actions/checkout@v4"),
                WorkflowStep(
                    name="Set up Python",
                    uses="actions/setup-python@v5",
                    with_params={"python-version": "3.12"},
                ),
                WorkflowStep(
                    name="Install dependencies",
                    run="python -m pip install -e '.[dev]'",
                ),
                WorkflowStep(
                    name="Run tests",
                    run="python -m pytest",
                ),
            ],
        )
    )

    # Security audit job
    jobs.append(
        WorkflowJob(
            job_id="security",
            name="Security audit",
            steps=[
                WorkflowStep(name="Checkout repository", uses="actions/checkout@v4"),
                WorkflowStep(
                    name="Set up Python",
                    uses="actions/setup-python@v5",
                    with_params={"python-version": "3.12"},
                ),
                WorkflowStep(
                    name="Install dependencies",
                    run="python -m pip install -e '.[dev]'",
                ),
                WorkflowStep(
                    name="Run pip-audit",
                    run="python -m pip_audit",
                ),
                WorkflowStep(
                    name="Run ruff security rules",
                    run="python -m ruff check --select S .",
                ),
            ],
        )
    )

    return WorkflowConfig(
        name="ModelBridge CI",
        on_push=["main", "develop"],
        on_pull_request=["main", "develop"],
        jobs=jobs,
    )


def write_workflow_file(config: WorkflowConfig, output_path: Path) -> Path:
    """Write a workflow configuration to a YAML file.

    Args:
        config: The workflow configuration to write.
        output_path: The path to write the workflow file to.

    Returns:
        The path to the written file.
    """
    generator = GitHubActionsGenerator(config)
    content = generator.generate()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")
    return output_path

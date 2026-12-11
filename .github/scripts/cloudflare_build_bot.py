#!/usr/bin/env python3
"""
Cloudflare Workers Build Auto-Fix Bot.

Checks Cloudflare Workers Builds status for the `modelbridge` service
after every commit. On failure, fetches build logs, analyzes errors,
applies common fixes, commits, and opens a PR — like Dependabot for
Cloudflare Workers.

Environment variables required:
  CLOUDFLARE_API_TOKEN  - Cloudflare API token with Workers:Read + Workers:Edit
  CLOUDFLARE_ACCOUNT_ID - Your Cloudflare account ID
  WORKER_SERVICE_NAME   - The Workers service name (default: modelbridge)
  GITHUB_TOKEN          - GitHub token with repo scope (auto-provided by Actions)
  GITHUB_REPOSITORY     - owner/repo (auto-provided by Actions)
  GITHUB_EVENT_PATH     - Path to the GitHub event JSON (auto-provided)
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [cloudflare-build-bot] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__).info

ACCOUNT_ID = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
API_TOKEN = os.environ.get("CLOUDFLARE_API_TOKEN", "")
SERVICE_NAME = os.environ.get("WORKER_SERVICE_NAME", "modelbridge")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
GITHUB_REPOSITORY = os.environ.get("GITHUB_REPOSITORY", "")
GITHUB_EVENT_PATH = os.environ.get("GITHUB_EVENT_PATH", "")
REPO_ROOT = Path(__file__).resolve().parents[1]


def api_request(
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Make a Cloudflare API request."""
    url = f"https://api.cloudflare.com/client/v4{path}"
    headers = {
        "Authorization": f"Bearer {API_TOKEN}",
        "Content-Type": "application/json",
    }
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body_text = exc.read().decode("utf-8", errors="replace")
        log(f"API error {exc.code} for {method} {path}: {body_text[:500]}")
        return None
    except Exception as exc:
        log(f"Request failed {method} {path}: {exc}")
        return None


def get_latest_build() -> dict[str, Any] | None:
    """Fetch the most recent build for the worker service."""
    result = api_request(
        "GET",
        f"/accounts/{ACCOUNT_ID}/workers/services/{SERVICE_NAME}/builds",
    )
    if not result or not result.get("success"):
        log("Failed to fetch builds list")
        return None
    builds = result.get("result", [])
    if not builds:
        log("No builds found")
        return None
    return builds[0]


def get_build_logs(build_id: str) -> str | None:
    """Fetch build logs for a given build ID."""
    result = api_request(
        "GET",
        f"/accounts/{ACCOUNT_ID}/workers/services/{SERVICE_NAME}/builds/{build_id}/logs",
    )
    if not result or not result.get("success"):
        log("Failed to fetch build logs")
        return None
    return result.get("result", "")


def analyze_build_failure(logs: str) -> list[str]:
    """Analyze build logs and return a list of detected issues."""
    issues: list[str] = []

    if "wrangler.toml" in logs and ("not found" in logs or "missing" in logs):
        issues.append("missing_wrangler_toml")
    if "compatibility_date" in logs and "invalid" in logs:
        issues.append("invalid_compatibility_date")
    if "Entry point" in logs and ("not found" in logs or "missing" in logs):
        issues.append("missing_entry_point")
    if "build command" in logs and "failed" in logs:
        issues.append("build_command_failed")
    if "Pages" in logs and ("auto-detect" in logs or "detected" in logs):
        issues.append("pages_auto_detection")
    if "module not found" in logs.lower() or "cannot find module" in logs.lower():
        issues.append("missing_module")
    if "syntax error" in logs.lower():
        issues.append("syntax_error")

    return issues


def fix_missing_wrangler_toml() -> bool:
    """Ensure wrangler.toml exists with valid defaults."""
    wrangler_path = REPO_ROOT / "wrangler.toml"
    if wrangler_path.exists():
        return False
    wrangler_path.write_text(
        'name = "modelbridge"\nmain = "src/worker.js"\ncompatibility_date = "2026-12-11"\n'
    )
    log("Created missing wrangler.toml")
    return True


def fix_missing_entry_point() -> bool:
    """Ensure the worker entry point exists."""
    worker_path = REPO_ROOT / "src" / "worker.js"
    if worker_path.exists():
        return False
    worker_path.parent.mkdir(parents=True, exist_ok=True)
    worker_path.write_text(
        "export default {\n"
        "  async fetch(request) {\n"
        "    return new Response('ModelBridge Cloudflare Worker');\n"
        "  },\n"
        "};\n"
    )
    log("Created missing worker entry point src/worker.js")
    return True


def fix_pages_auto_detection() -> bool:
    """Remove any root package.json that could trigger Pages auto-detection."""
    pkg_path = REPO_ROOT / "package.json"
    if not pkg_path.exists():
        return False
    pkg_path.unlink()
    log("Removed root package.json to prevent Cloudflare Pages auto-detection")
    return True


def fix_invalid_compatibility_date() -> bool:
    """Update compatibility_date to a supported value."""
    wrangler_path = REPO_ROOT / "wrangler.toml"
    if not wrangler_path.exists():
        return False
    content = wrangler_path.read_text()
    updated = re.sub(
        r'compatibility_date = ".*"',
        'compatibility_date = "2026-12-11"',
        content,
    )
    if updated != content:
        wrangler_path.write_text(updated)
        log("Updated compatibility_date to 2026-12-11")
        return True
    return False


APPLY_FIXES = [
    fix_pages_auto_detection,
    fix_missing_wrangler_toml,
    fix_missing_entry_point,
    fix_invalid_compatibility_date,
]


def apply_fixes(issues: list[str]) -> list[str]:
    """Apply fixes for detected issues. Returns list of changed files."""
    changed: list[str] = []
    for fix_fn in APPLY_FIXES:
        try:
            if fix_fn():
                changed.append(fix_fn.__name__)
        except Exception as exc:
            log(f"Fix {fix_fn.__name__} failed: {exc}")
    return changed


def git_run(args: list[str]) -> subprocess.CompletedProcess:
    git_path = shutil.which("git") or "git"
    return subprocess.run(  # noqa: S603
        [git_path, *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )


def get_current_branch() -> str:
    result = git_run(["branch", "--show-current"])
    return result.stdout.strip()


def create_fix_branch(issues: list[str]) -> str:
    """Create a new branch for the fix."""
    branch_name = f"cloudflare-build-fix/{'-'.join(issues)}-{int(time.time())}"
    git_run(["checkout", "-b", branch_name])
    log(f"Created branch: {branch_name}")
    return branch_name


def commit_changes(issues: list[str]) -> None:
    """Stage and commit all changes."""
    result = git_run(["add", "-A"])
    if result.returncode != 0:
        log(f"git add failed: {result.stderr}")
        return
    result = git_run(
        ["commit", "-m", f"fix(cloudflare-build): auto-fix {', '.join(issues)}"],
    )
    if result.returncode != 0:
        log(f"git commit failed: {result.stderr}")
        return
    log("Committed fixes")


def push_branch(branch_name: str) -> bool:
    """Push the branch to origin."""
    result = git_run(["push", "origin", branch_name])
    if result.returncode != 0:
        log(f"git push failed: {result.stderr}")
        return False
    log(f"Pushed branch {branch_name}")
    return True


def open_pr(branch_name: str, issues: list[str]) -> str | None:
    """Open a PR using gh CLI."""
    title = f"fix(cloudflare-build): auto-fix {', '.join(issues)}"
    body = (
        "Auto-generated by Cloudflare Workers Build Bot.\n\n"
        f"Detected issues: {', '.join(issues)}\n\n"
        "This PR automatically applies common fixes for Cloudflare Workers Builds failures.\n"
        "Please review and merge if the build passes.\n"
    )
    gh_path = shutil.which("gh") or "gh"
    result = subprocess.run(  # noqa: S603
        [
            gh_path,
            "pr",
            "create",
            "--base",
            "main",
            "--head",
            branch_name,
            "--title",
            title,
            "--body",
            body,
            "--repo",
            GITHUB_REPOSITORY,
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        log(f"gh pr create failed: {result.stderr}")
        return None
    pr_url = result.stdout.strip()
    log(f"Opened PR: {pr_url}")
    return pr_url


def main() -> int:
    log("Starting Cloudflare Workers Build Bot")

    if not API_TOKEN or not ACCOUNT_ID:
        log("Missing CLOUDFLARE_API_TOKEN or CLOUDFLARE_ACCOUNT_ID")
        return 1

    build = get_latest_build()
    if not build:
        log("No build to check")
        return 0

    build_id = build.get("id", "unknown")
    status = build.get("status", "unknown")
    log(f"Build {build_id} status: {status}")

    if status in ("success", "ok", "completed"):
        log("Build succeeded — no action needed")
        return 0

    if status not in ("failed", "error", "failure"):
        log(f"Build still in progress ({status}) — waiting")
        return 0

    logs = get_build_logs(build_id) or ""
    issues = analyze_build_failure(logs)
    log(f"Detected issues: {issues}")

    if not issues:
        log("No recognized issues in build logs — cannot auto-fix")
        return 0

    changed = apply_fixes(issues)
    if not changed:
        log("No fixes applied")
        return 0

    branch = create_fix_branch(issues)
    commit_changes(issues)
    if push_branch(branch):
        open_pr(branch, issues)

    return 0


if __name__ == "__main__":
    sys.exit(main())

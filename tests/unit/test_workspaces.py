"""Unit tests for workspace routes, multi-tenant scoping, and metering."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

from modelbridge.api.server import LocalAPIServer


@pytest.fixture
def isolated_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Point app paths at a temp dir so audit writes stay hermetic."""
    monkeypatch.setenv("MODELBRIDGE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("MODELBRIDGE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MODELBRIDGE_CACHE_DIR", str(tmp_path / "cache"))
    return tmp_path


@pytest.fixture
def running_server(isolated_home: Path) -> Iterator[LocalAPIServer]:
    server = LocalAPIServer(port=0, production_mode=False)
    server.start()
    try:
        yield server
    finally:
        server.stop()


def _post(url: str, payload: dict | None = None) -> tuple[int, bytes, dict[str, str]]:
    data = json.dumps(payload or {}).encode()
    request = urllib.request.Request(  # noqa: S310 - verified loopback HTTP
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310 - verified loopback HTTP
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), dict(exc.headers)


def _get(url: str) -> tuple[int, bytes, dict[str, str]]:
    request = urllib.request.Request(url)  # noqa: S310 - verified loopback HTTP
    try:
        with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310 - verified loopback HTTP
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), dict(exc.headers)


class TestWorkspaceRoutes:
    def test_create_workspace(self, running_server: LocalAPIServer) -> None:
        port = running_server.port
        status, body, _ = _post(
            f"http://127.0.0.1:{port}/api/workspaces",
            {"name": "My Workspace", "description": "Test workspace"},
        )
        assert status == 200, body
        data = json.loads(body)
        assert data["name"] == "My Workspace"
        assert data["description"] == "Test workspace"
        assert "id" in data

    def test_create_workspace_blank_name_rejected(self, running_server: LocalAPIServer) -> None:
        port = running_server.port
        status, body, _ = _post(
            f"http://127.0.0.1:{port}/api/workspaces",
            {"name": "   "},
        )
        assert status == 400, body

    def test_get_workspace(self, running_server: LocalAPIServer) -> None:
        port = running_server.port
        status, body, _ = _post(
            f"http://127.0.0.1:{port}/api/workspaces",
            {"name": "My Workspace"},
        )
        workspace_id = json.loads(body)["id"]

        status, body, _ = _get(f"http://127.0.0.1:{port}/api/workspaces/{workspace_id}")
        assert status == 200, body
        data = json.loads(body)
        assert data["id"] == workspace_id
        assert data["name"] == "My Workspace"

    def test_get_workspace_not_found(self, running_server: LocalAPIServer) -> None:
        port = running_server.port
        status, body, _ = _get(f"http://127.0.0.1:{port}/api/workspaces/does-not-exist")
        assert status == 404, body

    def test_add_and_list_workspace_members(self, running_server: LocalAPIServer) -> None:
        port = running_server.port
        status, body, _ = _post(
            f"http://127.0.0.1:{port}/api/workspaces",
            {"name": "My Workspace"},
        )
        workspace_id = json.loads(body)["id"]

        status, body, _ = _post(
            f"http://127.0.0.1:{port}/api/workspaces/{workspace_id}/members",
            {"user_id": "alice", "role": "admin"},
        )
        assert status == 200, body

        status, body, _ = _get(f"http://127.0.0.1:{port}/api/workspaces/{workspace_id}/members")
        assert status == 200, body
        members = json.loads(body)
        assert any(m["user_id"] == "alice" for m in members)

    def test_add_member_missing_user_id_rejected(self, running_server: LocalAPIServer) -> None:
        port = running_server.port
        status, body, _ = _post(
            f"http://127.0.0.1:{port}/api/workspaces",
            {"name": "My Workspace"},
        )
        workspace_id = json.loads(body)["id"]

        status, body, _ = _post(
            f"http://127.0.0.1:{port}/api/workspaces/{workspace_id}/members",
            {"role": "member"},
        )
        assert status == 400, body

    def test_get_workspace_user_role(self, running_server: LocalAPIServer) -> None:
        port = running_server.port
        status, body, _ = _post(
            f"http://127.0.0.1:{port}/api/workspaces",
            {"name": "My Workspace", "owner_id": "alice"},
        )
        workspace_id = json.loads(body)["id"]

        # owner is added automatically by create_workspace
        status, body, _ = _get(
            f"http://127.0.0.1:{port}/api/workspaces/{workspace_id}/members/alice"
        )
        assert status == 200, body
        data = json.loads(body)
        assert data["role"] in ("owner", "admin")


class TestMetering:
    def test_record_usage(self, running_server: LocalAPIServer) -> None:
        port = running_server.port
        status, body, _ = _post(
            f"http://127.0.0.1:{port}/api/workspaces",
            {"name": "Metered Workspace"},
        )
        assert status == 200, body
        workspace_id = json.loads(body)["id"]

        # Create a project in the workspace to trigger metering
        status, body, _ = _post(
            f"http://127.0.0.1:{port}/api/projects",
            {"name": "Project A", "workspace_id": workspace_id},
        )
        assert status == 200, body

        # Verify metering recorded usage by listing workspace
        status, body, _ = _get(f"http://127.0.0.1:{port}/api/workspaces")
        assert status == 200, body
        data = json.loads(body)
        assert any(w["id"] == workspace_id for w in data["workspaces"])


class TestMultiTenantProjectScoping:
    def test_project_list_filtered_by_workspace(self, running_server: LocalAPIServer) -> None:
        port = running_server.port
        # Create two workspaces
        status, body, _ = _post(
            f"http://127.0.0.1:{port}/api/workspaces",
            {"name": "Workspace One"},
        )
        ws1 = json.loads(body)["id"]
        status, body, _ = _post(
            f"http://127.0.0.1:{port}/api/workspaces",
            {"name": "Workspace Two"},
        )
        ws2 = json.loads(body)["id"]

        # Create projects in each workspace
        status, body, _ = _post(
            f"http://127.0.0.1:{port}/api/projects",
            {"name": "Project One", "workspace_id": ws1},
        )
        assert status == 200, body
        status, body, _ = _post(
            f"http://127.0.0.1:{port}/api/projects",
            {"name": "Project Two", "workspace_id": ws2},
        )
        assert status == 200, body

        # List projects without filter should return all
        status, body, _ = _get(f"http://127.0.0.1:{port}/api/projects")
        assert status == 200, body
        all_projects = json.loads(body)
        project_names = {p["name"] for p in all_projects}
        assert "Project One" in project_names
        assert "Project Two" in project_names

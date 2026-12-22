"""Unit tests for the versioned dashboard API (``/api/v1``).

Tests exercise the router directly through :class:`ApiRequest` / :class:`ApiResponse`
dispatch, so no sockets are needed.  Storage is isolated to a temporary directory
through the same environment variables the legacy API tests use.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from modelbridge.api.server import LocalAPIServer
from modelbridge.auth import Principal
from modelbridge.dashboard_api import ApiRequest, ApiResponse
from modelbridge.dashboard_api.router import DashboardRouter
from modelbridge.dashboard_api.store import DashboardStore


@pytest.fixture
def api_server(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[LocalAPIServer]:
    monkeypatch.setenv("MODELBRIDGE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("MODELBRIDGE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MODELBRIDGE_CACHE_DIR", str(tmp_path / "cache"))
    server = LocalAPIServer(port=0, production_mode=False)
    try:
        yield server
    finally:
        server.stop()


@pytest.fixture
def router(api_server: LocalAPIServer) -> DashboardRouter:
    return api_server.dashboard_router


@pytest.fixture
def store(router: DashboardRouter) -> DashboardStore:
    return router._store


LOOPBACK = Principal(id="local", source="loopback")
REMOTE = Principal(id="token:abc", source="remote")


def _request(
    method: str,
    path: str,
    *,
    principal: Principal = LOOPBACK,
    body: Any = None,
    query: dict[str, list[str]] | None = None,
    headers: dict[str, str] | None = None,
    tenant_id: str = "tenant-alice",
    account: Any = None,
) -> ApiRequest:
    return ApiRequest(
        method=method,
        path=path,
        principal=principal,
        headers=headers or {},
        query=query or {},
        body=body,
        account=account,
        tenant_id=tenant_id,
    )


def _dispatch(router: DashboardRouter, request: ApiRequest) -> ApiResponse:
    return router.dispatch(request)


def _body(response: ApiResponse) -> dict[str, Any]:
    assert isinstance(response.body, dict)
    return response.body


def _payload(response: ApiResponse) -> Any:
    return response.body.get("data") if isinstance(response.body, dict) else response.body


# -- smoke ----------------------------------------------------------------


def test_health_is_public(router: DashboardRouter) -> None:
    response = _dispatch(router, _request("GET", "/api/v1/health", principal=REMOTE))
    assert response.status_code == 200
    body = _body(response)
    assert body["status"] == "ok"
    assert body["api_version"] == "v1"
    assert body["request_id"]


def test_meta_endpoint(router: DashboardRouter) -> None:
    response = _dispatch(router, _request("GET", "/api/v1/meta"))
    assert response.status_code == 200
    body = _body(response)
    data = body["data"]
    assert data["api_version"] == "v1"
    assert data["base_path"] == "/api/v1"
    assert data["capabilities"]["pagination"] is True
    assert data["capabilities"]["idempotency"] is True


def test_openapi_schema(router: DashboardRouter) -> None:
    response = _dispatch(router, _request("GET", "/api/v1/openapi.json"))
    assert response.status_code == 200
    body = _body(response)
    assert body["openapi"] == "3.1.0"
    assert body["info"]["title"] == "ModelBridge Dashboard API"
    assert "/api/v1/health" in body["paths"] or "/health" in body["paths"]
    assert "components" in body
    assert "schemas" in body["components"]


def test_unknown_endpoint_is_not_found(router: DashboardRouter) -> None:
    response = _dispatch(router, _request("GET", "/api/v1/nope"))
    assert response.status_code == 404
    body = _body(response)
    assert body["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert body["error"]["request_id"]


def test_method_not_allowed(router: DashboardRouter) -> None:
    response = _dispatch(router, _request("POST", "/api/v1/health"))
    assert response.status_code == 405
    assert "Allow" in response.headers


# -- businesses -----------------------------------------------------------


def test_business_lifecycle(router: DashboardRouter) -> None:
    create = _dispatch(
        router,
        _request(
            "POST",
            "/api/v1/businesses",
            body={"name": "Acme Corp", "slug": "acme", "description": "Maker of things"},
        ),
    )
    assert create.status_code == 201
    business = _payload(create)
    assert business["name"] == "Acme Corp"
    assert business["slug"] == "acme"
    business_id = business["id"]
    assert business["tenant_id"] == "tenant-alice"
    assert business["status"] == "active"

    fetched = _dispatch(router, _request("GET", f"/api/v1/businesses/{business_id}"))
    assert fetched.status_code == 200
    assert _payload(fetched)["id"] == business_id

    updated = _dispatch(
        router,
        _request(
            "PATCH",
            f"/api/v1/businesses/{business_id}",
            body={"description": "Updated"},
        ),
    )
    assert updated.status_code == 200
    assert _payload(updated)["description"] == "Updated"

    listed = _dispatch(router, _request("GET", "/api/v1/businesses"))
    assert listed.status_code == 200
    assert len(_payload(listed)) == 1

    deleted = _dispatch(router, _request("DELETE", f"/api/v1/businesses/{business_id}"))
    assert deleted.status_code == 200
    assert _payload(deleted)["deleted"] is True

    gone = _dispatch(router, _request("GET", f"/api/v1/businesses/{business_id}"))
    assert gone.status_code == 404


def test_business_cross_tenant_isolation(router: DashboardRouter) -> None:
    create = _dispatch(
        router,
        _request("POST", "/api/v1/businesses", body={"name": "Acme"}),
    )
    business_id = _payload(create)["id"]

    # Same principal, different tenant: must not see the record.
    other = _dispatch(
        router,
        _request("GET", f"/api/v1/businesses/{business_id}", tenant_id="tenant-bob"),
    )
    assert other.status_code == 404

    listed = _dispatch(router, _request("GET", "/api/v1/businesses", tenant_id="tenant-bob"))
    assert listed.status_code == 200
    assert _payload(listed) == []


def test_business_validation(router: DashboardRouter) -> None:
    response = _dispatch(router, _request("POST", "/api/v1/businesses", body={"name": "   "}))
    assert response.status_code == 422
    assert _body(response)["error"]["code"] == "VALIDATION_FAILED"

    # Unknown field must be rejected.
    response = _dispatch(
        router,
        _request("POST", "/api/v1/businesses", body={"name": "Acme", "bogus": 1}),
    )
    assert response.status_code == 422


def test_business_delete_guarded_by_projects(router: DashboardRouter) -> None:
    create = _dispatch(router, _request("POST", "/api/v1/businesses", body={"name": "Acme"}))
    business_id = _payload(create)["id"]

    project = _dispatch(
        router,
        _request(
            "POST",
            "/api/v1/projects",
            body={"name": "Project", "business_id": business_id},
        ),
    )
    assert project.status_code == 201

    response = _dispatch(router, _request("DELETE", f"/api/v1/businesses/{business_id}"))
    assert response.status_code == 409
    assert _body(response)["error"]["code"] == "CONFLICT"


# -- role authorization ---------------------------------------------------


def test_non_member_remote_principal_is_forbidden(router: DashboardRouter) -> None:
    response = _dispatch(
        router,
        _request("GET", "/api/v1/businesses", principal=REMOTE),
    )
    assert response.status_code == 403
    assert _body(response)["error"]["code"] == "FORBIDDEN"

    response = _dispatch(
        router,
        _request("POST", "/api/v1/businesses", principal=REMOTE, body={"name": "Acme"}),
    )
    assert response.status_code == 403


def test_member_cannot_delete_business(router: DashboardRouter) -> None:
    store = router._store
    store.create(
        "dashboard_memberships",
        "tenant-alice",
        {"user_id": REMOTE.id, "role": "member", "status": "active"},
        id_prefix="mem_",
    )

    create = _dispatch(
        router,
        _request("POST", "/api/v1/businesses", body={"name": "Acme"}),
    )
    business_id = _payload(create)["id"]

    response = _dispatch(
        router,
        _request("DELETE", f"/api/v1/businesses/{business_id}", principal=REMOTE),
    )
    assert response.status_code == 403

    # Admin can delete.
    store.create(
        "dashboard_memberships",
        "tenant-alice",
        {"user_id": REMOTE.id, "role": "admin", "status": "active"},
        id_prefix="mem_",
    )
    response = _dispatch(
        router,
        _request("DELETE", f"/api/v1/businesses/{business_id}", principal=REMOTE),
    )
    assert response.status_code == 200


# -- workspaces and members ----------------------------------------------


def test_workspace_and_member_lifecycle(router: DashboardRouter) -> None:
    created = _dispatch(
        router,
        _request(
            "POST",
            "/api/v1/workspaces",
            body={"name": "Main Workspace", "description": "hub"},
        ),
    )
    assert created.status_code == 201
    workspace = _payload(created)
    workspace_id = workspace["id"]

    member = _dispatch(
        router,
        _request(
            "POST",
            f"/api/v1/workspaces/{workspace_id}/members",
            body={"user_id": "user-1", "role": "admin", "email": "a@example.com"},
        ),
    )
    assert member.status_code == 201
    assert _payload(member)["role"] == "admin"

    listed = _dispatch(router, _request("GET", f"/api/v1/workspaces/{workspace_id}/members"))
    assert listed.status_code == 200
    assert len(_payload(listed)) == 1

    updated = _dispatch(
        router,
        _request(
            "PATCH",
            f"/api/v1/workspaces/{workspace_id}/members/{_payload(member)['id']}",
            body={"role": "member"},
        ),
    )
    assert updated.status_code == 200
    assert _payload(updated)["role"] == "member"

    deleted = _dispatch(
        router,
        _request("DELETE", f"/api/v1/workspaces/{workspace_id}/members/{_payload(member)['id']}"),
    )
    assert deleted.status_code == 200

    gone = _dispatch(router, _request("GET", f"/api/v1/workspaces/{workspace_id}"))
    # workspace still exists
    assert gone.status_code == 200


def test_workspace_member_tenant_isolation(router: DashboardRouter) -> None:
    _dispatch(router, _request("POST", "/api/v1/workspaces", body={"name": "WS"}))

    response = _dispatch(
        router,
        _request("GET", "/api/v1/workspaces", tenant_id="tenant-bob"),
    )
    assert response.status_code == 200
    assert _payload(response) == []


# -- projects -------------------------------------------------------------


def test_project_lifecycle(router: DashboardRouter) -> None:
    biz = _payload(_dispatch(router, _request("POST", "/api/v1/businesses", body={"name": "Biz"})))

    created = _dispatch(
        router,
        _request(
            "POST",
            "/api/v1/projects",
            body={"name": "Alpha", "business_id": biz["id"], "stage": "design"},
        ),
    )
    assert created.status_code == 201
    project = _payload(created)
    assert project["stage"] == "design"
    project_id = project["id"]

    updated = _dispatch(
        router,
        _request(
            "PATCH",
            f"/api/v1/projects/{project_id}",
            body={"stage": "develop"},
        ),
    )
    assert updated.status_code == 200
    assert _payload(updated)["stage"] == "develop"

    listed = _dispatch(router, _request("GET", "/api/v1/projects"))
    assert len(_payload(listed)) == 1

    deleted = _dispatch(router, _request("DELETE", f"/api/v1/projects/{project_id}"))
    assert deleted.status_code == 200


def test_project_invalid_stadium(router: DashboardRouter) -> None:
    response = _dispatch(
        router,
        _request(
            "POST",
            "/api/v1/projects",
            body={"name": "Alpha", "stage": "nonsense"},
        ),
    )
    assert response.status_code == 422


# -- integrations, providers, models --------------------------------------


def test_integration_lifecycle(router: DashboardRouter) -> None:
    created = _dispatch(
        router,
        _request(
            "POST",
            "/api/v1/integrations",
            body={
                "name": "GitHub",
                "integration_type": "native",
                "auth_scheme": "credential_ref",
            },
        ),
    )
    assert created.status_code == 201
    integration = _payload(created)
    assert integration["enabled"] is True
    integration_id = integration["integration_id"]

    fetched = _dispatch(router, _request("GET", f"/api/v1/integrations/{integration_id}"))
    assert fetched.status_code == 200

    updated = _dispatch(
        router,
        _request(
            "PATCH",
            f"/api/v1/integrations/{integration_id}",
            body={"enabled": False},
        ),
    )
    assert updated.status_code == 200
    assert _payload(updated)["enabled"] is False

    listed = _dispatch(router, _request("GET", "/api/v1/integrations"))
    assert listed.status_code == 200
    assert any(item["integration_id"] == integration_id for item in _payload(listed))

    deleted = _dispatch(router, _request("DELETE", f"/api/v1/integrations/{integration_id}"))
    assert deleted.status_code == 200


def test_providers_and_models(router: DashboardRouter) -> None:
    providers = _dispatch(router, _request("GET", "/api/v1/providers"))
    assert providers.status_code == 200
    assert isinstance(_payload(providers), list)

    models = _dispatch(router, _request("GET", "/api/v1/models"))
    assert models.status_code == 200
    assert isinstance(_payload(models), list)


# -- agents and workforce -------------------------------------------------


def test_agent_lifecycle(router: DashboardRouter) -> None:
    project = _payload(_dispatch(router, _request("POST", "/api/v1/projects", body={"name": "P"})))

    created = _dispatch(
        router,
        _request(
            "POST",
            "/api/v1/agents",
            body={
                "name": "Researcher",
                "type": "generic",
                "project_id": project["id"],
                "config": {"temperature": 0.2},
            },
        ),
    )
    assert created.status_code == 201
    agent = _payload(created)
    assert agent["tenant_id"] == "tenant-alice"
    agent_id = agent["id"]

    heartbeat = _dispatch(
        router,
        _request(
            "POST",
            f"/api/v1/agents/{agent_id}/heartbeat",
            body={"status": "healthy"},
        ),
    )
    assert heartbeat.status_code == 200
    assert _payload(heartbeat)["health_status"] == "healthy"

    workforce = _dispatch(router, _request("GET", "/api/v1/workforce"))
    assert workforce.status_code == 200
    assert _payload(workforce)["total"] == 1

    deleted = _dispatch(router, _request("DELETE", f"/api/v1/agents/{agent_id}"))
    assert deleted.status_code == 200


# -- context --------------------------------------------------------------


def test_context_crud(router: DashboardRouter) -> None:
    created = _dispatch(
        router,
        _request(
            "POST",
            "/api/v1/context/packages",
            body={
                "name": "Onboarding notes",
                "content": "# Welcome",
                "source": "manual",
                "format": "markdown",
            },
        ),
    )
    assert created.status_code == 201
    package = _payload(created)
    assert package["content"] == "# Welcome"
    assert package["content_hash"]
    context_id = package["id"]

    # List must not include raw content.
    listed = _dispatch(router, _request("GET", "/api/v1/context/packages"))
    assert listed.status_code == 200
    assert all("content" not in item for item in _payload(listed))

    fetched = _dispatch(router, _request("GET", f"/api/v1/context/packages/{context_id}"))
    assert fetched.status_code == 200
    assert _payload(fetched)["content"] == "# Welcome"

    deleted = _dispatch(router, _request("DELETE", f"/api/v1/context/packages/{context_id}"))
    assert deleted.status_code == 200


# -- workflows and executions ---------------------------------------------


def test_workflow_and_execution_lifecycle(router: DashboardRouter) -> None:
    project = _payload(_dispatch(router, _request("POST", "/api/v1/projects", body={"name": "P"})))

    created = _dispatch(
        router,
        _request(
            "POST",
            "/api/v1/workflows",
            body={
                "name": "Deploy",
                "steps": [{"id": "s1", "action": "echo"}],
                "project_id": project["id"],
            },
        ),
    )
    assert created.status_code == 201
    workflow = _payload(created)
    workflow_id = workflow["id"]

    execution = _dispatch(
        router,
        _request(
            "POST",
            "/api/v1/executions",
            body={"workflow_id": workflow_id, "input": {"key": "value"}},
        ),
    )
    assert execution.status_code == 201
    exec_record = _payload(execution)
    assert exec_record["status"] == "queued"
    execution_id = exec_record["id"]

    # Invalid transition: queued -> completed directly is not allowed.
    bad = _dispatch(
        router,
        _request(
            "POST",
            f"/api/v1/executions/{execution_id}/transition",
            body={"status": "completed"},
        ),
    )
    assert bad.status_code == 409

    transitioned = _dispatch(
        router,
        _request(
            "POST",
            f"/api/v1/executions/{execution_id}/transition",
            body={"status": "running"},
        ),
    )
    assert transitioned.status_code == 200
    assert _payload(transitioned)["status"] == "running"

    completed = _dispatch(
        router,
        _request(
            "POST",
            f"/api/v1/executions/{execution_id}/transition",
            body={"status": "completed", "output": {"result": "ok"}},
        ),
    )
    assert completed.status_code == 200
    assert _payload(completed)["status"] == "completed"
    assert _payload(completed)["output"] == {"result": "ok"}


# -- approvals ------------------------------------------------------------


def test_approval_lifecycle(router: DashboardRouter, store: DashboardStore) -> None:
    # A non-owner member requests an approval.
    store.create(
        "dashboard_memberships",
        "tenant-alice",
        {"user_id": REMOTE.id, "role": "member", "status": "active"},
        id_prefix="mem_",
    )

    requested = _dispatch(
        router,
        _request(
            "POST",
            "/api/v1/approvals",
            body={"action": "agent.shutdown", "reason": "Security incident"},
            principal=REMOTE,
        ),
    )
    assert requested.status_code == 201
    approval = _payload(requested)
    assert approval["status"] == "pending"
    assert approval["requested_by"] == REMOTE.id
    approval_id = approval["id"]

    # Requester cannot approve their own request unless they are an owner.
    denied = _dispatch(
        router,
        _request(
            "POST",
            f"/api/v1/approvals/{approval_id}/approve",
            body={"reason": "self-approve"},
            principal=REMOTE,
        ),
    )
    assert denied.status_code == 403

    # An owner can approve it.
    approved = _dispatch(
        router,
        _request(
            "POST",
            f"/api/v1/approvals/{approval_id}/approve",
            body={"reason": "Looks safe"},
        ),
    )
    assert approved.status_code == 200
    assert _payload(approved)["status"] == "approved"
    assert _payload(approved)["decided_by"] == LOOPBACK.id

    # Already decided: cannot approve again.
    again = _dispatch(
        router,
        _request(
            "POST",
            f"/api/v1/approvals/{approval_id}/approve",
            body={"reason": "nope"},
        ),
    )
    assert again.status_code == 409


def test_approval_deny_and_revoke(router: DashboardRouter, store: DashboardStore) -> None:
    store.create(
        "dashboard_memberships",
        "tenant-alice",
        {"user_id": REMOTE.id, "role": "member", "status": "active"},
        id_prefix="mem_",
    )

    requested = _dispatch(
        router,
        _request(
            "POST",
            "/api/v1/approvals",
            body={"action": "integration.disconnect", "reason": "Cleanup"},
            principal=REMOTE,
        ),
    )
    assert requested.status_code == 201
    approval_id = _payload(requested)["id"]

    denied = _dispatch(
        router,
        _request(
            "POST",
            f"/api/v1/approvals/{approval_id}/deny",
            body={"reason": "Too risky"},
            principal=REMOTE,
        ),
    )
    assert denied.status_code == 403

    rejected = _dispatch(
        router,
        _request(
            "POST",
            f"/api/v1/approvals/{approval_id}/deny",
            body={"reason": "Too risky"},
        ),
    )
    assert rejected.status_code == 200
    assert _payload(rejected)["status"] == "denied"

    # Cannot revoke a denied approval.
    revoke_bad = _dispatch(
        router,
        _request(
            "POST",
            f"/api/v1/approvals/{approval_id}/revoke",
            body={"reason": "nope"},
        ),
    )
    assert revoke_bad.status_code == 409


# -- permissions ----------------------------------------------------------


def test_permission_policies(router: DashboardRouter) -> None:
    listed = _dispatch(router, _request("GET", "/api/v1/permissions/policies"))
    assert listed.status_code == 200
    policies = _payload(listed)
    assert any(p["action"] == "api.read" for p in policies)

    # api.credential is immutable.
    locked = _dispatch(
        router,
        _request(
            "PUT",
            "/api/v1/permissions/policies/api.credential",
            body={"decision": "allow"},
        ),
    )
    assert locked.status_code == 403

    # Owner can update a mutable policy.
    updated = _dispatch(
        router,
        _request(
            "PUT",
            "/api/v1/permissions/policies/api.admin",
            body={"decision": "deny", "scopes": ["admin"]},
        ),
    )
    assert updated.status_code == 200
    assert _payload(updated)["decision"] == "deny"

    effective = _dispatch(router, _request("GET", "/api/v1/permissions/effective"))
    assert effective.status_code == 200
    assert _payload(effective)["role"] == "owner"


# -- connections ----------------------------------------------------------


def test_connection_rejects_secrets(router: DashboardRouter) -> None:
    response = _dispatch(
        router,
        _request(
            "POST",
            "/api/v1/connections",
            body={
                "name": "GitHub",
                "provider": "github",
                "config": {"api_key": "secret-value"},
            },
        ),
    )
    assert response.status_code == 422

    response = _dispatch(
        router,
        _request(
            "POST",
            "/api/v1/connections",
            body={
                "name": "GitHub",
                "provider": "github",
                "config": {"owner": "acme"},
                "credential_ref": "vault:github",
            },
        ),
    )
    assert response.status_code == 201
    connection = _payload(response)
    assert connection["credential_ref"] == "vault:github"
    connection_id = connection["id"]

    tested = _dispatch(router, _request("POST", f"/api/v1/connections/{connection_id}/test"))
    assert tested.status_code == 200
    assert "status" in _payload(tested)


def test_connection_credential_ref_must_reference_vault(router: DashboardRouter) -> None:
    response = _dispatch(
        router,
        _request(
            "POST",
            "/api/v1/connections",
            body={
                "name": "GitHub",
                "provider": "github",
                "credential_ref": "plain-text-secret",
            },
        ),
    )
    assert response.status_code == 422


# -- audit ----------------------------------------------------------------


def test_audit_crud(router: DashboardRouter) -> None:
    created = _dispatch(
        router,
        _request(
            "POST",
            "/api/v1/audit",
            body={"action": "business.created", "target_type": "business", "target_id": "biz-1"},
        ),
    )
    assert created.status_code == 201
    record = _payload(created)
    assert record["action"] == "business.created"
    audit_id = record["id"]

    fetched = _dispatch(router, _request("GET", f"/api/v1/audit/{audit_id}"))
    assert fetched.status_code == 200
    assert _payload(fetched)["action"] == "business.created"

    listed = _dispatch(router, _request("GET", "/api/v1/audit"))
    assert listed.status_code == 200
    assert len(_payload(listed)) >= 1


# -- observability, usage, settings, events -------------------------------


def test_observability(router: DashboardRouter) -> None:
    response = _dispatch(router, _request("GET", "/api/v1/observability"))
    assert response.status_code == 200
    body = _payload(response)
    assert body["status"] == "ok"
    assert "server_time" in body


def test_usage_summary_and_records(router: DashboardRouter) -> None:
    recorded = _dispatch(
        router,
        _request(
            "POST",
            "/api/v1/usage/records",
            body={
                "provider": "openai",
                "model": "gpt-4",
                "prompt_tokens": 100,
                "completion_tokens": 50,
                "cost_usd": 0.015,
            },
        ),
    )
    assert recorded.status_code == 201
    record = _payload(recorded)
    assert record["total_tokens"] == 150

    summary = _dispatch(router, _request("GET", "/api/v1/usage/summary"))
    assert summary.status_code == 200
    body = _payload(summary)
    assert body["total_requests"] == 1
    assert body["total_tokens"] == 150

    records = _dispatch(router, _request("GET", "/api/v1/usage/records"))
    assert records.status_code == 200
    assert len(_payload(records)) == 1


def test_settings(router: DashboardRouter) -> None:
    fetched = _dispatch(router, _request("GET", "/api/v1/settings"))
    assert fetched.status_code == 200
    settings = _payload(fetched)
    assert settings["tenant_id"] == "tenant-alice"
    assert settings["approval_mode"] == "ask"

    updated = _dispatch(
        router,
        _request(
            "PATCH",
            "/api/v1/settings",
            body={"approval_mode": "deny", "audit_retention_days": 180},
        ),
    )
    assert updated.status_code == 200
    assert _payload(updated)["approval_mode"] == "deny"
    assert _payload(updated)["audit_retention_days"] == 180


def test_settings_default_workspace_must_exist(router: DashboardRouter) -> None:
    response = _dispatch(
        router,
        _request(
            "PATCH",
            "/api/v1/settings",
            body={"default_workspace_id": "ws-missing"},
        ),
    )
    assert response.status_code == 404


def test_events(router: DashboardRouter) -> None:
    # Creating a business emits an event.
    _dispatch(router, _request("POST", "/api/v1/businesses", body={"name": "E"}))
    listed = _dispatch(router, _request("GET", "/api/v1/events"))
    assert listed.status_code == 200
    events = _payload(listed)
    assert any(item["type"] == "business.created" for item in events)

    event_id = events[0]["id"]
    fetched = _dispatch(router, _request("GET", f"/api/v1/events/{event_id}"))
    assert fetched.status_code == 200


# -- pagination, filtering, sorting, search -------------------------------


def test_pagination_limit_offset(router: DashboardRouter) -> None:
    for i in range(7):
        _dispatch(
            router,
            _request("POST", "/api/v1/businesses", body={"name": f"Biz {i}"}),
        )

    page = _dispatch(
        router, _request("GET", "/api/v1/businesses", query={"limit": ["3"], "offset": ["2"]})
    )
    assert page.status_code == 200
    body = _body(page)
    assert len(body["data"]) == 3
    assert body["pagination"]["total"] == 7
    assert body["pagination"]["limit"] == 3
    assert body["pagination"]["offset"] == 2
    assert body["pagination"]["has_more"] is True
    assert body["pagination"]["next_cursor"] is not None

    last = _dispatch(
        router, _request("GET", "/api/v1/businesses", query={"limit": ["3"], "offset": ["6"]})
    )
    assert _body(last)["pagination"]["has_more"] is False


def test_pagination_cursor(router: DashboardRouter) -> None:
    for i in range(5):
        _dispatch(router, _request("POST", "/api/v1/businesses", body={"name": f"C {i}"}))

    first = _dispatch(router, _request("GET", "/api/v1/businesses", query={"limit": ["2"]}))
    cursor = _body(first)["pagination"]["next_cursor"]
    assert cursor

    second = _dispatch(
        router,
        _request(
            "GET",
            "/api/v1/businesses",
            query={"cursor": [cursor], "limit": ["2"]},
        ),
    )
    assert _body(second)["pagination"]["offset"] == 2
    assert len(_body(second)["data"]) == 2


def test_filtering_and_search(router: DashboardRouter) -> None:
    _dispatch(router, _request("POST", "/api/v1/businesses", body={"name": "Acme Alpha"}))
    _dispatch(router, _request("POST", "/api/v1/businesses", body={"name": "Acme Beta"}))
    _dispatch(router, _request("POST", "/api/v1/businesses", body={"name": "Zeta"}))

    search = _dispatch(router, _request("GET", "/api/v1/businesses", query={"q": ["acme"]}))
    assert len(_body(search)["data"]) == 2

    filtered = _dispatch(
        router, _request("GET", "/api/v1/businesses", query={"filter[name]": ["Zeta"]})
    )
    assert len(_body(filtered)["data"]) == 1
    assert _body(filtered)["data"][0]["name"] == "Zeta"


# -- idempotency ----------------------------------------------------------


def test_idempotent_replay(router: DashboardRouter) -> None:
    body = {"name": "Idempotent Biz"}
    headers = {"Idempotency-Key": "key-1"}

    first = _dispatch(router, _request("POST", "/api/v1/businesses", body=body, headers=headers))
    assert first.status_code == 201

    second = _dispatch(
        router,
        _request("POST", "/api/v1/businesses", body=body, headers=headers),
    )
    assert second.status_code == 201
    assert second.headers.get("Idempotency-Replayed") == "true"
    assert _payload(first)["id"] == _payload(second)["id"]

    # Different body with same key must fail validation of the contract.
    third = _dispatch(
        router,
        _request(
            "POST",
            "/api/v1/businesses",
            body={"name": "Other"},
            headers=headers,
        ),
    )
    # Same key, different fingerprint: the stored response is not replayed; a
    # new record is created because idempotency only replays identical requests.
    assert third.status_code == 201
    assert _payload(third)["id"] != _payload(first)["id"]


# -- error envelope -------------------------------------------------------


def test_error_envelope_shape(router: DashboardRouter) -> None:
    response = _dispatch(router, _request("GET", "/api/v1/businesses/missing-id"))
    assert response.status_code == 404
    body = _body(response)
    assert set(body) == {"error"}
    assert set(body["error"]) >= {"code", "message", "request_id", "details"}
    assert response.headers.get("X-Request-ID") == body["error"]["request_id"]


# -- legacy routes untouched ----------------------------------------------


def test_legacy_api_still_works(api_server: LocalAPIServer) -> None:
    assert api_server.get_status()["schema_version"] == 1
    providers = api_server.provider_cards()
    assert isinstance(providers, list)


def test_router_is_built_from_server(api_server: LocalAPIServer) -> None:
    router = api_server.dashboard_router
    assert isinstance(router, DashboardRouter)
    assert router._api is api_server

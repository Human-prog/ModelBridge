"""OpenAPI 3.1 generation for the versioned dashboard API.

The specification is generated from the same route table and Pydantic models
the server dispatches, so documentation cannot drift from the contract.  The
``GET /api/v1/openapi.json`` endpoint returns this document, and the script
``scripts/dashboard-api/generate_contract_types.py`` writes both the JSON and
hand-written TypeScript-compatible declarations from it.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from modelbridge.dashboard_api.router import API_PREFIX, API_VERSION
from modelbridge.dashboard_api.schemas import (
    ErrorEnvelope,
    HealthOut,
    PaginationMeta,
)

if TYPE_CHECKING:
    from modelbridge.dashboard_api.router import DashboardRouter, Route

_TAG_LABELS = {
    "businesses": "Business Management",
    "workspaces": "Workspaces",
    "members": "Workspaces",
    "projects": "Projects",
    "integrations": "Integrations",
    "providers": "Models and Providers",
    "models": "Models and Providers",
    "agents": "Agents",
    "workforce": "Workforce",
    "context": "Context",
    "workflows": "Workflows",
    "executions": "Execution",
    "approvals": "Approvals",
    "permissions": "Permissions",
    "connections": "Business Connections",
    "audit": "Audit",
    "observability": "Observability",
    "usage": "Usage and Cost",
    "settings": "Settings",
    "events": "Events",
    "overview": "Overview",
    "meta": "Overview",
    "health": "Overview",
    "openapi": "Overview",
}

_QUERY_PARAMETERS: list[dict[str, Any]] = [
    {"name": "limit", "in": "query", "schema": {"type": "integer", "minimum": 1, "maximum": 200}},
    {"name": "offset", "in": "query", "schema": {"type": "integer", "minimum": 0}},
    {"name": "cursor", "in": "query", "schema": {"type": "string"}},
    {
        "name": "sort",
        "in": "query",
        "description": "Field name; prefix with '-' for descending order",
        "schema": {"type": "string"},
    },
    {"name": "order", "in": "query", "schema": {"type": "string", "enum": ["asc", "desc"]}},
    {
        "name": "q",
        "in": "query",
        "description": "Case-insensitive search over the endpoint's searchable fields",
        "schema": {"type": "string"},
    },
    {
        "name": "filter",
        "in": "query",
        "description": "Field equality filter, e.g. filter[status]=pending",
        "schema": {"type": "string"},
    },
]


def _register_model(model: type[BaseModel], components: dict[str, Any]) -> None:
    name = model.__name__
    if name in components:
        return
    schema = model.model_json_schema(ref_template="#/components/schemas/{model}")
    defs = schema.pop("$defs", {})
    for def_name, def_schema in defs.items():
        components.setdefault(def_name, def_schema)
    components[name] = schema


def _tag_for(route: Route) -> str:
    prefix = route.name.split(".", 1)[0]
    return _TAG_LABELS.get(prefix, prefix.title())


def _operation_id(route: Route) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", route.name)


def _response_schema(route: Route) -> dict[str, Any]:
    if route.name == "openapi":
        return {"type": "object"}
    if route.name == "health":
        return {"$ref": "#/components/schemas/HealthOut"}
    if not route.envelope:
        return {"type": "object"}
    item_ref = (
        {"$ref": f"#/components/schemas/{route.item_model.__name__}"}
        if route.item_model is not None
        else None
    )
    if route.paginated:
        data_schema: dict[str, Any] = {"type": "array"}
        if item_ref is not None:
            data_schema["items"] = item_ref
        return {
            "type": "object",
            "properties": {
                "data": data_schema,
                "pagination": {"$ref": "#/components/schemas/PaginationMeta"},
                "request_id": {"type": "string"},
            },
            "required": ["data", "pagination"],
        }
    return {
        "type": "object",
        "properties": {
            "data": item_ref or {"type": "object"},
            "request_id": {"type": "string"},
        },
        "required": ["data"],
    }


def build_openapi_schema(router: DashboardRouter) -> dict[str, Any]:
    """Build an OpenAPI 3.1 document for ``router``."""

    components: dict[str, Any] = {}
    for model in (ErrorEnvelope, PaginationMeta, HealthOut):
        _register_model(model, components)

    paths: dict[str, dict[str, Any]] = {}
    for route in router.routes:
        openapi_path = route.pattern.pattern
        # Strip the regex anchors and convert named groups back to {param}.
        openapi_path = openapi_path.removeprefix("^").removesuffix("$")
        openapi_path = re.sub(r"\(\?P<([A-Za-z_][A-Za-z0-9_]*)>[^)]+\)", r"{\1}", openapi_path)

        parameters: list[dict[str, Any]] = []
        for param_name in re.findall(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", openapi_path):
            parameters.append(
                {
                    "name": param_name,
                    "in": "path",
                    "required": True,
                    "schema": {"type": "string"},
                }
            )
        if route.paginated:
            parameters.extend(_QUERY_PARAMETERS)

        if route.body_model is not None:
            _register_model(route.body_model, components)
        if route.item_model is not None:
            _register_model(route.item_model, components)

        operation: dict[str, Any] = {
            "operationId": _operation_id(route),
            "tags": [_tag_for(route)],
            "summary": route.name.replace(".", " "),
            "parameters": parameters,
            "responses": {
                str(route.status_code): {
                    "description": "Successful response",
                    "content": {
                        "application/json": {
                            "schema": _response_schema(route),
                        }
                    },
                },
                "default": {
                    "description": "Error response",
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/ErrorEnvelope"}
                        }
                    },
                },
            },
        }
        if route.body_model is not None:
            operation["requestBody"] = {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": f"#/components/schemas/{route.body_model.__name__}"}
                    }
                },
            }
        if not route.public:
            operation["security"] = [{"bearerAuth": []}]

        paths.setdefault(openapi_path, {})[route.method.lower()] = operation

    return {
        "openapi": "3.1.0",
        "info": {
            "title": "ModelBridge Dashboard API",
            "version": API_VERSION,
            "description": (
                "Versioned dashboard backend for ModelBridge. Loopback requests use the "
                "local principal; remote requests require a Bearer session token and "
                "tenant membership. Authorization is default-deny by tenant role "
                "(viewer < member < admin < owner)."
            ),
        },
        "servers": [{"url": API_PREFIX}],
        "tags": [{"name": label} for label in dict.fromkeys(_TAG_LABELS.values())],
        "paths": paths,
        "components": {
            "schemas": components,
            "securitySchemes": {
                "bearerAuth": {
                    "type": "http",
                    "scheme": "bearer",
                    "bearerFormat": "session-token",
                }
            },
        },
    }

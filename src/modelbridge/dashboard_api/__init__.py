"""Versioned dashboard backend API (``/api/v1``).

Public surface:

* :func:`build_dashboard_router` - mount the router on ``LocalAPIServer``.
* :func:`modelbridge.dashboard_api.openapi.build_openapi_schema` - OpenAPI 3.1.
* :mod:`modelbridge.dashboard_api.errors` - uniform error envelope.
* :mod:`modelbridge.dashboard_api.schemas` - Pydantic v2 contracts.
"""

from __future__ import annotations

from modelbridge.dashboard_api.auth import (
    ROLE_RANK,
    PrincipalContext,
    resolve_principal_context,
)
from modelbridge.dashboard_api.errors import (
    ApprovalInvalid,
    ApprovalRequired,
    BadRequest,
    Conflict,
    DashboardAPIError,
    Forbidden,
    NotFound,
    RateLimited,
    Unauthenticated,
    Unsupported,
    ValidationFailed,
)
from modelbridge.dashboard_api.integration import build_dashboard_router
from modelbridge.dashboard_api.router import (
    API_PREFIX,
    API_VERSION,
    ApiRequest,
    ApiResponse,
    DashboardRouter,
    Route,
    paginate,
)
from modelbridge.dashboard_api.store import DashboardStore

__all__ = [
    "API_PREFIX",
    "API_VERSION",
    "ROLE_RANK",
    "ApiRequest",
    "ApiResponse",
    "ApprovalInvalid",
    "ApprovalRequired",
    "BadRequest",
    "Conflict",
    "DashboardAPIError",
    "DashboardRouter",
    "DashboardStore",
    "Forbidden",
    "NotFound",
    "PrincipalContext",
    "RateLimited",
    "Route",
    "Unauthenticated",
    "Unsupported",
    "ValidationFailed",
    "build_dashboard_router",
    "paginate",
    "resolve_principal_context",
]

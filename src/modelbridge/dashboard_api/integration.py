"""Glue that mounts the versioned dashboard API on :class:`LocalAPIServer`."""

from __future__ import annotations

from typing import Any

from modelbridge.dashboard_api.router import DashboardRouter
from modelbridge.dashboard_api.service import DashboardService
from modelbridge.dashboard_api.store import DashboardStore


def build_dashboard_router(api: Any) -> DashboardRouter:
    """Create a router backed by the server's existing storage and services."""

    services = api.services
    store = DashboardStore(services.repos.engine)
    service = DashboardService(api, store, services)
    return DashboardRouter(api, store, service)

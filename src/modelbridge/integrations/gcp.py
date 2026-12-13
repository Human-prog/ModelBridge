"""Google Cloud Platform integration connector (Tier 4).

Connects ModelBridge to the Google Cloud Resource Manager and Compute APIs
(projects, instances). Authentication is via ``credential_ref`` resolving to a
Google Cloud access token through the credential vault -- raw secrets are
never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or GCP.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib import request as _urlrequest
from urllib.error import URLError
from urllib.parse import urlencode

from modelbridge.contracts.connector_v1 import (
    AuthScheme,
    ConnectorCallResult,
    ConnectorCapability,
    ConnectorDescriptor,
    ConnectorHealth,
    ConnectorType,
)
from modelbridge.core.errors import ModelBridgeError
from modelbridge.integration.connectors import ConnectorUnreachableError
from modelbridge.security.credentials import (
    CredentialManager,
    CredentialNotManagedError,
)
from modelbridge.security.redaction import contains_likely_secret


class GCPError(ModelBridgeError):
    """Base class for GCP connector errors."""


class GCPConnector:
    """Google Cloud Platform REST API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "gcp-rest",
        base_url: str = "https://cloudresourcemanager.googleapis.com/v1",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Google Cloud"
        self.connector_type = ConnectorType.REST
        self.base_url = base_url.rstrip("/")
        self.credential_ref = credential_ref
        self._credentials = credential_manager
        self._fetch = fetch or self._default_fetch
        self._token: str | None = None  # resolved lazily, never logged

    # -- ConnectorAdapter interface ----------------------------------------

    def discover(self) -> ConnectorDescriptor:
        return ConnectorDescriptor(
            id=self.connector_id,
            name=self.display_name,
            type=self.connector_type,
            version="1.0.0",
            capabilities=self.list_capabilities(),
            auth_scheme=AuthScheme.CREDENTIAL_REF,
            base_url=self.base_url,
            credential_ref=self.credential_ref,
        )

    def health_check(self) -> ConnectorHealth:
        try:
            status, _ = self._fetch(f"{self.base_url}/projects", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="GCP API reachable" if status == 200 else f"HTTP {status}",
            )
        except Exception as exc:
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=False,
                message=(contains_likely_secret(str(exc)) and "[REDACTED]") or str(exc),
            )

    def list_capabilities(self) -> list[ConnectorCapability]:
        return [
            ConnectorCapability.create(
                name="List projects",
                interface="gcp.projects.list",
                description="List Google Cloud projects.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List compute instances",
                interface="gcp.compute.instances.list",
                description="List Compute Engine instances in a zone.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        token = self._resolve_token()
        headers = self._auth_headers(token)

        if capability_id == "gcp.projects.list":
            return self._projects_list(headers, params)
        if capability_id == "gcp.compute.instances.list":
            return self._instances_list(headers, params)

        return ConnectorCallResult(
            capability_id=capability_id,
            ok=False,
            error=f"unknown capability {capability_id!r}",
        )

    def shutdown(self) -> None:
        self._token = None

    # -- internal ----------------------------------------------------------

    def _resolve_token(self) -> str | None:
        if not self.credential_ref:
            return None
        if self._token is not None:
            return self._token
        if self._credentials is None:
            return None
        try:
            self._token = self._credentials.get_credential(self.credential_ref)
        except CredentialNotManagedError:
            return None
        return self._token

    def _auth_headers(self, token: str | None = None) -> dict[str, str] | None:
        if token is None:
            token = self._resolve_token()
        if not token:
            return None
        return {
            "Authorization": f"Bearer {token}",
        }

    def _projects_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        query = urlencode(
            {"pageSize": params.get("page_size", 50), "pageToken": params.get("page_token", "")}
        )
        status, body = self._fetch(f"{self.base_url}/projects?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="gcp.projects.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="gcp.projects.list",
            ok=True,
            result=[
                {
                    "project_id": p.get("projectId"),
                    "name": p.get("name"),
                    "state": p.get("state"),
                    "create_time": p.get("createTime"),
                }
                for p in data.get("projects", [])
            ],
        )

    def _instances_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        project_id = params.get("project_id", "")
        zone = params.get("zone", "")
        status, body = self._fetch(
            f"https://compute.googleapis.com/compute/v1/projects/{project_id}/zones/{zone}/instances",
            headers,
        )
        if status != 200:
            return ConnectorCallResult(
                capability_id="gcp.compute.instances.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="gcp.compute.instances.list",
            ok=True,
            result=[
                {
                    "name": i.get("name"),
                    "status": i.get("status"),
                    "machine_type": i.get("machineType"),
                    "zone": zone,
                }
                for i in data.get("items", [])
            ],
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"GCP API unreachable: {exc}") from exc


__all__ = ["GCPConnector", "GCPError"]

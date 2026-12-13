"""BambooHR integration connector (Tier 3).

Connects ModelBridge to the BambooHR API (employees, time off).
Authentication is via ``credential_ref`` resolving to a BambooHR API key
through the credential vault -- raw secrets are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or BambooHR.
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


class BambooHRError(ModelBridgeError):
    """Base class for BambooHR connector errors."""


class BambooHRConnector:
    """BambooHR API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "bamboohr-rest",
        base_url: str = "https://api.bamboohr.com/api/gateway.php",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "BambooHR"
        self.connector_type = ConnectorType.REST
        self.base_url = base_url.rstrip("/")
        self.credential_ref = credential_ref
        self._credentials = credential_manager
        self._fetch = fetch or self._default_fetch
        self._api_key: str | None = None  # resolved lazily, never logged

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
            status, _ = self._fetch(f"{self.base_url}/v1/reports/employees", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="BambooHR API reachable" if status == 200 else f"HTTP {status}",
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
                name="List employees",
                interface="bamboohr.employees.list",
                description="List employees in BambooHR.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="Get time off",
                interface="bamboohr.time_off.get",
                description="Retrieve time-off requests for an employee.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        key = self._resolve_key()
        headers = self._auth_headers(key)

        if capability_id == "bamboohr.employees.list":
            return self._employees_list(headers, params)
        if capability_id == "bamboohr.time_off.get":
            return self._time_off_get(headers, params)

        return ConnectorCallResult(
            capability_id=capability_id,
            ok=False,
            error=f"unknown capability {capability_id!r}",
        )

    def shutdown(self) -> None:
        self._api_key = None

    # -- internal ----------------------------------------------------------

    def _resolve_key(self) -> str | None:
        if not self.credential_ref:
            return None
        if self._api_key is not None:
            return self._api_key
        if self._credentials is None:
            return None
        try:
            self._api_key = self._credentials.get_credential(self.credential_ref)
        except CredentialNotManagedError:
            return None
        return self._api_key

    def _auth_headers(self, key: str | None = None) -> dict[str, str] | None:
        if key is None:
            key = self._resolve_key()
        if not key:
            return None
        import base64

        token = base64.b64encode(f"{key}:x".encode()).decode()
        return {
            "Authorization": f"Basic {token}",
            "Accept": "application/json",
        }

    def _employees_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        query = urlencode({"format": "json", "only": "id,firstName,lastName,workEmail,jobTitle"})
        status, body = self._fetch(f"{self.base_url}/v1/reports/employees?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="bamboohr.employees.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="bamboohr.employees.list",
            ok=True,
            result=[
                {
                    "id": str(e.get("id")),
                    "first_name": e.get("firstName"),
                    "last_name": e.get("lastName"),
                    "work_email": e.get("workEmail"),
                    "job_title": e.get("jobTitle"),
                }
                for e in data.get("employees", {}).values()
            ],
        )

    def _time_off_get(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        employee_id = params.get("employee_id", "")
        start = params.get("start", "")
        end = params.get("end", "")
        query = urlencode({"id": employee_id, "start": start, "end": end})
        status, body = self._fetch(f"{self.base_url}/v1/time_off/requests/?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="bamboohr.time_off.get", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="bamboohr.time_off.get",
            ok=True,
            result=[
                {
                    "id": str(r.get("id")),
                    "status": r.get("status"),
                    "start_date": r.get("start"),
                    "end_date": r.get("end"),
                    "hours": r.get("hours"),
                }
                for r in data.get("time_off", [])
            ],
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"BambooHR API unreachable: {exc}") from exc


__all__ = ["BambooHRConnector", "BambooHRError"]

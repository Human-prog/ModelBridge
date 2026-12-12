"""Dropbox integration connector (Tier 2).

Connects ModelBridge to the Dropbox API (files, folders, sharing).
Authentication is via ``credential_ref`` resolving to a Dropbox access token
through the credential vault -- raw tokens are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or Dropbox.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib import request as _urlrequest
from urllib.error import URLError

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


class DropboxError(ModelBridgeError):
    """Base class for Dropbox connector errors."""


class DropboxConnector:
    """Dropbox API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "dropbox-rest",
        base_url: str = "https://api.dropboxapi.com/2",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Dropbox"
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
            status, _ = self._fetch(
                f"{self.base_url}/users/get_current_account", self._auth_headers()
            )
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="Dropbox API reachable" if status == 200 else f"HTTP {status}",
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
                name="Get current account",
                interface="dropbox.users.get_current_account",
                description="Retrieve the authenticated Dropbox account.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List folder",
                interface="dropbox.files.list_folder",
                description="List the contents of a Dropbox folder.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="Get metadata",
                interface="dropbox.files.get_metadata",
                description="Retrieve metadata for a file or folder by path.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        token = self._resolve_token()
        headers = self._auth_headers(token)

        if capability_id == "dropbox.users.get_current_account":
            return self._get_current_account(headers)
        if capability_id == "dropbox.files.list_folder":
            return self._list_folder(headers, params)
        if capability_id == "dropbox.files.get_metadata":
            return self._get_metadata(headers, params)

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
            "Content-Type": "application/json",
        }

    def _get_current_account(self, headers: dict[str, str] | None) -> ConnectorCallResult:
        import json

        status, body = self._fetch(f"{self.base_url}/users/get_current_account", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="dropbox.users.get_current_account",
                ok=False,
                error=f"HTTP {status}: {body}",
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="dropbox.users.get_current_account",
            ok=True,
            result={
                "account_id": data.get("account_id"),
                "name": data.get("name", {}).get("display_name"),
                "email": data.get("email"),
            },
        )

    def _list_folder(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        path = params.get("path", "")
        body = json.dumps({"path": path, "recursive": False}).encode("utf-8")
        headers = dict(headers or {})
        headers["Content-Type"] = "application/json"

        status, resp_body = self._fetch(f"{self.base_url}/files/list_folder", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="dropbox.files.list_folder",
                ok=False,
                error=f"HTTP {status}: {resp_body}",
            )
        try:
            data = json.loads(resp_body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="dropbox.files.list_folder",
            ok=True,
            result=[
                {
                    "name": e.get("name"),
                    "path_lower": e.get("path_lower"),
                    "is_folder": isinstance(e, dict) and e.get(".tag") == "folder",
                }
                for e in data.get("entries", [])
            ],
        )

    def _get_metadata(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        path = params.get("path", "")
        if not path:
            return ConnectorCallResult(
                capability_id="dropbox.files.get_metadata",
                ok=False,
                error="path is required",
            )
        body = json.dumps({"path": path}).encode("utf-8")
        headers = dict(headers or {})
        headers["Content-Type"] = "application/json"

        status, resp_body = self._fetch(f"{self.base_url}/files/get_metadata", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="dropbox.files.get_metadata",
                ok=False,
                error=f"HTTP {status}: {resp_body}",
            )
        try:
            data = json.loads(resp_body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="dropbox.files.get_metadata",
            ok=True,
            result={
                "name": data.get("name"),
                "path_lower": data.get("path_lower"),
                "is_folder": isinstance(data, dict) and data.get(".tag") == "folder",
                "size": data.get("size"),
            },
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="POST")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"Dropbox API unreachable: {exc}") from exc


__all__ = ["DropboxConnector", "DropboxError"]

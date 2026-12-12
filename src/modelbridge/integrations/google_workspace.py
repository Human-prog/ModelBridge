"""Google Workspace integration connector (Tier 1).

Connects ModelBridge to Google Workspace APIs (Gmail, Drive, Calendar, Docs).
Authentication is via ``credential_ref`` resolving to an OAuth2 access token
through the credential vault -- raw tokens are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or Google.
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


class GoogleWorkspaceError(ModelBridgeError):
    """Base class for Google Workspace connector errors."""


class GoogleWorkspaceConnector:
    """Google Workspace REST API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "google-workspace-rest",
        base_url: str = "https://www.googleapis.com",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Google Workspace"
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
            status, _ = self._fetch(f"{self.base_url}/oauth2/v1/userinfo", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="Google Workspace API reachable" if status == 200 else f"HTTP {status}",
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
                name="Get user info",
                interface="google.userinfo.get",
                description="Retrieve the authenticated user's profile information.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List Gmail messages",
                interface="gmail.messages.list",
                description="List messages in the user's Gmail mailbox.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List Drive files",
                interface="drive.files.list",
                description="List files in Google Drive.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        token = self._resolve_token()
        headers = self._auth_headers(token)

        if capability_id == "google.userinfo.get":
            return self._userinfo_get(headers)
        if capability_id == "gmail.messages.list":
            return self._gmail_messages_list(headers, params)
        if capability_id == "drive.files.list":
            return self._drive_files_list(headers, params)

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

    def _userinfo_get(self, headers: dict[str, str] | None) -> ConnectorCallResult:
        import json

        status, body = self._fetch(f"{self.base_url}/oauth2/v1/userinfo", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="google.userinfo.get", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="google.userinfo.get",
            ok=True,
            result={
                "id": data.get("id"),
                "email": data.get("email"),
                "name": data.get("name"),
                "given_name": data.get("given_name"),
                "family_name": data.get("family_name"),
            },
        )

    def _gmail_messages_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        user_id = params.get("user_id", "me")
        max_results = params.get("max_results", 10)
        status, body = self._fetch(
            f"{self.base_url}/gmail/v1/users/{user_id}/messages?maxResults={max_results}",
            headers,
        )
        if status != 200:
            return ConnectorCallResult(
                capability_id="gmail.messages.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="gmail.messages.list",
            ok=True,
            result=[
                {"id": m.get("id"), "thread_id": m.get("threadId")}
                for m in data.get("messages", [])
            ],
        )

    def _drive_files_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        max_results = params.get("max_results", 10)
        status, body = self._fetch(
            f"{self.base_url}/drive/v3/files?pageSize={max_results}&fields=files(id,name,mimeType,modifiedTime)",
            headers,
        )
        if status != 200:
            return ConnectorCallResult(
                capability_id="drive.files.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="drive.files.list",
            ok=True,
            result=[
                {
                    "id": f.get("id"),
                    "name": f.get("name"),
                    "mime_type": f.get("mimeType"),
                    "modified_time": f.get("modifiedTime"),
                }
                for f in data.get("files", [])
            ],
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"Google Workspace API unreachable: {exc}") from exc


__all__ = ["GoogleWorkspaceConnector", "GoogleWorkspaceError"]

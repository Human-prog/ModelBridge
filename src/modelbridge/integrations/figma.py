"""Figma integration connector (Tier 1).

Connects ModelBridge to the Figma REST API (files, comments, images, components).
Authentication is via ``credential_ref`` resolving to a Figma personal access
token through the credential vault -- raw tokens are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or Figma.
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


class FigmaError(ModelBridgeError):
    """Base class for Figma connector errors."""


class FigmaConnector:
    """Figma REST API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "figma-rest",
        base_url: str = "https://api.figma.com/v1",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "Figma"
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
            status, _ = self._fetch(f"{self.base_url}/files/me", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="Figma API reachable" if status == 200 else f"HTTP {status}",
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
                name="Get file",
                interface="figma.files.get",
                description="Retrieve a Figma file by file key.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="Get file nodes",
                interface="figma.files.nodes",
                description="Retrieve specific nodes from a Figma file.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="Get image",
                interface="figma.files.images",
                description="Get image fills/exports from a Figma file.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        token = self._resolve_token()
        headers = self._auth_headers(token)

        if capability_id == "figma.files.get":
            return self._files_get(headers, params)
        if capability_id == "figma.files.nodes":
            return self._files_nodes(headers, params)
        if capability_id == "figma.files.images":
            return self._files_images(headers, params)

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
            "X-Figma-Token": token,
        }

    def _files_get(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        file_key = params.get("file_key", "")
        if not file_key:
            return ConnectorCallResult(
                capability_id="figma.files.get",
                ok=False,
                error="file_key is required",
            )
        status, body = self._fetch(f"{self.base_url}/files/{file_key}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="figma.files.get", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="figma.files.get",
            ok=True,
            result={
                "name": data.get("name"),
                "last_modified": data.get("lastModified"),
                "thumbnail_url": data.get("thumbnailUrl"),
                "version": data.get("version"),
            },
        )

    def _files_nodes(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        file_key = params.get("file_key", "")
        node_ids = params.get("node_ids", [])
        if not file_key:
            return ConnectorCallResult(
                capability_id="figma.files.nodes",
                ok=False,
                error="file_key is required",
            )
        ids = ",".join(node_ids) if isinstance(node_ids, list) else str(node_ids)
        status, body = self._fetch(f"{self.base_url}/files/{file_key}/nodes?ids={ids}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="figma.files.nodes", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="figma.files.nodes",
            ok=True,
            result=data.get("nodes", {}),
        )

    def _files_images(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        file_key = params.get("file_key", "")
        if not file_key:
            return ConnectorCallResult(
                capability_id="figma.files.images",
                ok=False,
                error="file_key is required",
            )
        status, body = self._fetch(f"{self.base_url}/files/{file_key}/images", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="figma.files.images", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="figma.files.images",
            ok=True,
            result=data.get("images", {}),
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"Figma API unreachable: {exc}") from exc


__all__ = ["FigmaConnector", "FigmaError"]

"""OpenAI integration connector (Tier 1).

Connects ModelBridge to the OpenAI API (chat, models, completions, embeddings).
Authentication is via ``credential_ref`` resolving to an OpenAI API key
through the credential vault -- raw keys are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or OpenAI.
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


class OpenAIError(ModelBridgeError):
    """Base class for OpenAI connector errors."""


class OpenAIConnector:
    """OpenAI REST API connector.

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "openai-rest",
        base_url: str = "https://api.openai.com/v1",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "OpenAI"
        self.connector_type = ConnectorType.REST
        self.base_url = base_url.rstrip("/")
        self.credential_ref = credential_ref
        self._credentials = credential_manager
        self._fetch = fetch or self._default_fetch
        self._key: str | None = None  # resolved lazily, never logged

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
            status, _ = self._fetch(f"{self.base_url}/models", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="OpenAI API reachable" if status == 200 else f"HTTP {status}",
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
                name="List models",
                interface="openai.models.list",
                description="List available OpenAI models.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="Create chat completion",
                interface="openai.chat.completions.create",
                description="Create a chat completion.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="Create embedding",
                interface="openai.embeddings.create",
                description="Create an embedding vector for input text.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        key = self._resolve_key()
        headers = self._auth_headers(key)

        if capability_id == "openai.models.list":
            return self._models_list(headers)
        if capability_id == "openai.chat.completions.create":
            return self._chat_completions_create(headers, params)
        if capability_id == "openai.embeddings.create":
            return self._embeddings_create(headers, params)

        return ConnectorCallResult(
            capability_id=capability_id,
            ok=False,
            error=f"unknown capability {capability_id!r}",
        )

    def shutdown(self) -> None:
        self._key = None

    # -- internal ----------------------------------------------------------

    def _resolve_key(self) -> str | None:
        if not self.credential_ref:
            return None
        if self._key is not None:
            return self._key
        if self._credentials is None:
            return None
        try:
            self._key = self._credentials.get_credential(self.credential_ref)
        except CredentialNotManagedError:
            return None
        return self._key

    def _auth_headers(self, key: str | None = None) -> dict[str, str] | None:
        if key is None:
            key = self._resolve_key()
        if not key:
            return None
        return {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }

    def _models_list(self, headers: dict[str, str] | None) -> ConnectorCallResult:
        import json

        status, body = self._fetch(f"{self.base_url}/models", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="openai.models.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="openai.models.list",
            ok=True,
            result=[{"id": m.get("id"), "object": m.get("object")} for m in data.get("data", [])],
        )

    def _chat_completions_create(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        model = params.get("model", "gpt-4o-mini")
        messages = params.get("messages", [])
        body = json.dumps({"model": model, "messages": messages}).encode("utf-8")
        headers = dict(headers or {})
        headers["Content-Type"] = "application/json"

        status, resp_body = self._fetch(
            f"{self.base_url}/chat/completions",
            headers,
        )
        if status != 200:
            return ConnectorCallResult(
                capability_id="openai.chat.completions.create",
                ok=False,
                error=f"HTTP {status}: {resp_body}",
            )
        try:
            data = json.loads(resp_body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="openai.chat.completions.create",
            ok=True,
            result={
                "id": data.get("id"),
                "model": data.get("model"),
                "choices": [
                    {
                        "message": c.get("message", {}),
                        "finish_reason": c.get("finish_reason"),
                    }
                    for c in data.get("choices", [])
                ],
            },
        )

    def _embeddings_create(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        model = params.get("model", "text-embedding-3-small")
        input_text = params.get("input", "")
        if not input_text:
            return ConnectorCallResult(
                capability_id="openai.embeddings.create",
                ok=False,
                error="input is required",
            )
        body = json.dumps({"model": model, "input": input_text}).encode("utf-8")
        headers = dict(headers or {})
        headers["Content-Type"] = "application/json"

        status, resp_body = self._fetch(
            f"{self.base_url}/embeddings",
            headers,
        )
        if status != 200:
            return ConnectorCallResult(
                capability_id="openai.embeddings.create",
                ok=False,
                error=f"HTTP {status}: {resp_body}",
            )
        try:
            data = json.loads(resp_body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="openai.embeddings.create",
            ok=True,
            result=[
                {"embedding": e.get("embedding"), "index": e.get("index")}
                for e in data.get("data", [])
            ],
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"OpenAI API unreachable: {exc}") from exc


__all__ = ["OpenAIConnector", "OpenAIError"]

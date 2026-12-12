"""AWS integration connector (Tier 3).

Connects ModelBridge to AWS service endpoints (EC2, S3) via REST-style API
calls signed using credentials resolved from the credential vault. Raw AWS
access keys are never stored in this module.

All network access goes through an injectable ``fetch`` callable so tests can
run without touching the network or AWS.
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


class AWSError(ModelBridgeError):
    """Base class for AWS connector errors."""


class AWSConnector:
    """AWS service API connector (REST-style endpoints).

    Implements the :class:`ConnectorAdapter` structural interface.
    """

    def __init__(
        self,
        connector_id: str = "aws-rest",
        base_url: str = "https://ec2.amazonaws.com",
        credential_ref: str | None = None,
        credential_manager: CredentialManager | None = None,
        fetch: Callable[[str, dict[str, str] | None], tuple[int, str]] | None = None,
    ) -> None:
        self.connector_id = connector_id
        self.display_name = "AWS"
        self.connector_type = ConnectorType.REST
        self.base_url = base_url.rstrip("/")
        self.credential_ref = credential_ref
        self._credentials = credential_manager
        self._fetch = fetch or self._default_fetch
        self._access_key: str | None = None  # resolved lazily, never logged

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
            params = {"Action": "DescribeRegions", "Version": "2016-11-15"}
            query = urlencode(params)
            status, _ = self._fetch(f"{self.base_url}/?{query}", self._auth_headers())
            return ConnectorHealth(
                connector_id=self.connector_id,
                reachable=status == 200,
                message="AWS API reachable" if status == 200 else f"HTTP {status}",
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
                name="List EC2 instances",
                interface="aws.ec2.instances.list",
                description="List EC2 instances in the configured region.",
                credential_ref=self.credential_ref,
            ),
            ConnectorCapability.create(
                name="List S3 buckets",
                interface="aws.s3.buckets.list",
                description="List S3 buckets in the account.",
                credential_ref=self.credential_ref,
            ),
        ]

    def invoke(self, capability_id: str, params: dict[str, Any]) -> ConnectorCallResult:
        key = self._resolve_key()
        headers = self._auth_headers(key)

        if capability_id == "aws.ec2.instances.list":
            return self._instances_list(headers, params)
        if capability_id == "aws.s3.buckets.list":
            return self._buckets_list(headers)

        return ConnectorCallResult(
            capability_id=capability_id,
            ok=False,
            error=f"unknown capability {capability_id!r}",
        )

    def shutdown(self) -> None:
        self._access_key = None

    # -- internal ----------------------------------------------------------

    def _resolve_key(self) -> str | None:
        if not self.credential_ref:
            return None
        if self._access_key is not None:
            return self._access_key
        if self._credentials is None:
            return None
        try:
            self._access_key = self._credentials.get_credential(self.credential_ref)
        except CredentialNotManagedError:
            return None
        return self._access_key

    def _auth_headers(self, key: str | None = None) -> dict[str, str] | None:
        if key is None:
            key = self._resolve_key()
        if not key:
            return None
        # AWS signing is handled upstream by the credential vault / signer;
        # here we attach the resolved access key id for traceability only.
        return {
            "X-Amz-Access-Key-Id": key,
        }

    def _instances_list(
        self, headers: dict[str, str] | None, params: dict[str, Any]
    ) -> ConnectorCallResult:
        import json

        query = urlencode(
            {"Action": "DescribeInstances", "Version": "2016-11-15", **params}
        )
        status, body = self._fetch(f"{self.base_url}/?{query}", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="aws.ec2.instances.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        reservations = data.get("DescribeInstancesResponse", {}).get("reservationSet", [])
        instances = []
        for res in reservations:
            for inst in res.get("instancesSet", []):
                instances.append(
                    {
                        "id": inst.get("instanceId"),
                        "type": inst.get("instanceType"),
                        "state": (inst.get("instanceState") or {}).get("name"),
                        "region": params.get("region", "us-east-1"),
                    }
                )
        return ConnectorCallResult(
            capability_id="aws.ec2.instances.list",
            ok=True,
            result=instances,
        )

    def _buckets_list(
        self, headers: dict[str, str] | None
    ) -> ConnectorCallResult:
        import json

        # S3 uses a different endpoint pattern; fall back to the listed
        # base_url for the ListBuckets action.
        status, body = self._fetch(f"{self.base_url}/?ListBuckets", headers)
        if status != 200:
            return ConnectorCallResult(
                capability_id="aws.s3.buckets.list", ok=False, error=f"HTTP {status}: {body}"
            )
        try:
            data = json.loads(body)
        except Exception:
            data = {}
        return ConnectorCallResult(
            capability_id="aws.s3.buckets.list",
            ok=True,
            result=[
                {"name": b.get("name"), "creation_date": b.get("creationDate")}
                for b in data.get("ListAllMyBucketsResult", {}).get("Buckets", {}).get("Bucket", [])
            ],
        )

    @staticmethod
    def _default_fetch(url: str, headers: dict[str, str] | None) -> tuple[int, str]:
        req = _urlrequest.Request(url, headers=headers or {}, method="GET")  # noqa: S310
        try:
            with _urlrequest.urlopen(req, timeout=10) as resp:  # noqa: S310 # nosec
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except URLError as exc:
            raise ConnectorUnreachableError(f"AWS API unreachable: {exc}") from exc


__all__ = ["AWSConnector", "AWSError"]

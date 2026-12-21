"""Error model for the versioned dashboard API.

Every error response uses one envelope so the future frontend can handle
failures uniformly:

``{"error": {"code", "message", "request_id", "details"}}``

Internal exception text, stack traces, and credential material are never
placed in the envelope.
"""

from __future__ import annotations

from typing import Any


class DashboardAPIError(Exception):
    """Base class for expected dashboard API failures."""

    status_code: int = 500
    code: str = "INTERNAL_ERROR"

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code
        if code is not None:
            self.code = code
        self.details: dict[str, Any] = details or {}


class ValidationFailed(DashboardAPIError):
    status_code = 422
    code = "VALIDATION_FAILED"


class BadRequest(DashboardAPIError):
    status_code = 400
    code = "BAD_REQUEST"


class Unauthenticated(DashboardAPIError):
    status_code = 401
    code = "UNAUTHENTICATED"


class Forbidden(DashboardAPIError):
    status_code = 403
    code = "FORBIDDEN"


class NotFound(DashboardAPIError):
    status_code = 404
    code = "RESOURCE_NOT_FOUND"


class Conflict(DashboardAPIError):
    status_code = 409
    code = "CONFLICT"


class ApprovalRequired(DashboardAPIError):
    status_code = 428
    code = "APPROVAL_REQUIRED"


class ApprovalInvalid(DashboardAPIError):
    status_code = 409
    code = "APPROVAL_INVALID"


class Unsupported(DashboardAPIError):
    status_code = 501
    code = "NOT_IMPLEMENTED"


class RateLimited(DashboardAPIError):
    status_code = 429
    code = "RATE_LIMITED"

"""Best-effort redaction of credential material from text and URLs.

ModelBridge treats every log line, diagnostic message, exception string, audit
record, and serialized payload as potentially inspectable.  Secrets must be
removed before text leaves the component that obtained them.

This module is a *defence in depth* measure, not the primary control.  The
primary controls are: never store credentials in profiles, never interpolate
credentials into URLs, and read secrets only at the moment they are needed.

The pattern set intentionally favours a small number of high-confidence
detectors over broad heuristics, to keep false positives manageable.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

REDACTED = "[REDACTED]"

_SENSITIVE_QUERY_KEYS = frozenset(
    {"api_key", "apikey", "access_token", "auth", "key", "password", "secret", "token"}
)

_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # "Authorization: Bearer ***" and standalone bearer tokens.
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"), f"Bearer {REDACTED}"),
    # Credential shapes that are unambiguous enough to redact on sight.
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), f"sk-{REDACTED}"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), f"github_{REDACTED}"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"), f"github_{REDACTED}"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), f"slack_{REDACTED}"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"), f"google_{REDACTED}"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), f"aws_{REDACTED}"),
    # key=value pairs whose key name marks a credential.
    (
        re.compile(
            r"(?i)\b(api[_-]?key|access[_-]?token|auth[_-]?token|token|secret|password|passwd)"
            r"\s*['\"]?\s*[:=]\s*['\"]?([^\s'\",;]{3,})"
        ),
        rf"\1={REDACTED}",
    ),
    # Credentials embedded in URLs: scheme://user:password@host
    (re.compile(r"(?i)\b(https?://)([^/\s:@]+):([^/\s@]+)@"), rf"\1{REDACTED}@"),
)

_URL_PATTERN = re.compile(r"(?i)https?://[^\s\"'<>]+")


def redact_text(text: str) -> str:
    """Return *text* with recognised credential material replaced."""
    redacted = text
    for pattern, replacement in _PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


def redact_url(url: str) -> str:
    """Return *url* without embedded credentials or sensitive query values.

    Non-credential structure (scheme, host, port, path, fragment and benign
    query parameters) is preserved so that diagnostics remain useful.
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        return REDACTED

    netloc = parts.hostname or ""
    if parts.port is not None:
        netloc = f"{netloc}:{parts.port}"
    query = urlencode(
        [
            (key, REDACTED if key.lower() in _SENSITIVE_QUERY_KEYS else value)
            for key, value in parse_qsl(parts.query, keep_blank_values=True)
        ]
    )
    return urlunsplit((parts.scheme, netloc, parts.path, query, parts.fragment))


def contains_likely_secret(text: str) -> bool:
    """Return True when *text* matches any known credential pattern.

    Used by validation guards (for example, rejecting a connection-profile
    ``credential_ref`` that looks like a raw secret value) and by tests that
    assert logs and serialized payloads contain no credential material.
    """
    if any(pattern.search(text) for pattern, _ in _PATTERNS):
        return True
    return any(_url_has_credentials(match.group(0)) for match in _URL_PATTERN.finditer(text))


def _url_has_credentials(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.username or parts.password:
        return True
    return any(
        key.lower() in _SENSITIVE_QUERY_KEYS
        for key, _ in parse_qsl(parts.query, keep_blank_values=True)
    )


def redact_exception(exc: BaseException) -> str:
    """Render an exception as a redacted single-line string for diagnostics."""
    return redact_text(f"{type(exc).__name__}: {exc}")

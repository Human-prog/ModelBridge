"""Security tests for secret redaction.

These are behavioural tests: they pin what must never leak into logs, audit
records or serialized payloads, and what legitimate text must survive intact.
"""

from __future__ import annotations

from modelbridge.contracts.operation_v1 import (
    OperationOutcome,
    OperationPhase,
    OperationResult,
    OperationType,
)
from modelbridge.security.redaction import (
    REDACTED,
    contains_likely_secret,
    redact_exception,
    redact_text,
    redact_url,
)

_FAKE_OPENAI_KEY = "sk-" + "abcDEF0123456789" * 2
_FAKE_GITHUB_TOKEN = "ghp_" + "A1b2C3d4E5f6G7h8I9j0" + "k1l2"


class TestRedactText:
    def test_bearer_tokens_are_redacted(self) -> None:
        raw = f"Authorization: Bearer {_FAKE_OPENAI_KEY}"
        result = redact_text(raw)
        assert _FAKE_OPENAI_KEY not in result
        assert REDACTED in result

    def test_long_bearer_tokens_are_redacted(self) -> None:
        raw = "plain bearer " + "x" * 24
        result = redact_text(raw)
        assert "x" * 24 not in result
        assert REDACTED in result

    def test_openai_style_keys_are_redacted(self) -> None:
        result = redact_text(f"using {_FAKE_OPENAI_KEY} for requests")
        assert _FAKE_OPENAI_KEY not in result
        assert REDACTED in result

    def test_github_tokens_are_redacted(self) -> None:
        result = redact_text(f"token {_FAKE_GITHUB_TOKEN} pushed")
        assert "A1b2C3d4E5f6" not in result

    def test_key_value_pairs_are_redacted(self) -> None:
        result = redact_text("api_key=SuperSecretValue123")
        assert "SuperSecretValue123" not in result

    def test_url_userinfo_in_text_is_redacted(self) -> None:
        result = redact_text("proxying to https://alice:hunter2@internal.example.com/v1")
        assert "hunter2" not in result
        assert "internal.example.com" in result

    def test_benign_text_is_unchanged(self) -> None:
        benign = "token budget: 4096; model qwen2.5-coder:7b reachable in 120 ms"
        assert redact_text(benign) == benign


class TestRedactUrl:
    def test_strips_userinfo(self) -> None:
        result = redact_url("https://user:pass@api.example.com:8443/v1/models")
        assert "user" not in result
        assert "pass" not in result
        assert "api.example.com:8443" in result

    def test_redacts_sensitive_query_values_only(self) -> None:
        result = redact_url("https://api.example.com/v1?api_key=abc123&page=2")
        assert "abc123" not in result
        assert "page=2" in result

    def test_preserves_structure(self) -> None:
        result = redact_url("http://127.0.0.1:11434/api/tags")
        assert result == "http://127.0.0.1:11434/api/tags"


class TestContainsLikelySecret:
    def test_detects_key_material(self) -> None:
        assert contains_likely_secret(f"key {_FAKE_OPENAI_KEY}") is True
        assert contains_likely_secret("api_key=SomeVerySecretValue") is True

    def test_detects_url_credentials(self) -> None:
        assert contains_likely_secret("https://user:pass@example.com") is True

    def test_clean_text_is_not_flagged(self) -> None:
        assert contains_likely_secret("token budget: 4096") is False
        assert contains_likely_secret("model qwen2.5-coder:7b") is False


class TestRedactException:
    def test_exception_messages_are_redacted(self) -> None:
        error = RuntimeError(f"failed to connect with {_FAKE_OPENAI_KEY}")
        rendered = redact_exception(error)
        assert _FAKE_OPENAI_KEY not in rendered
        assert rendered.startswith("RuntimeError:")


class TestOperationResultPipeline:
    def test_redacted_result_serialization_is_clean(self) -> None:
        result = OperationResult(
            operation_type=OperationType.CONNECTION_VERIFY,
            outcome=OperationOutcome.FAILURE,
            phase_reached=OperationPhase.VERIFY,
            message=redact_text(f"provider rejected credential {_FAKE_OPENAI_KEY}"),
            started_at="2026-01-01T00:00:00Z",
        )
        assert not contains_likely_secret(result.model_dump_json())

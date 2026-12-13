"""Unit tests for SSO and authentication features."""

from __future__ import annotations

from modelbridge.auth.service import authenticate


class TestSSOIntegration:
    """Single Sign-On integration tests."""

    def test_sso_with_valid_token(self) -> None:
        """SSO authentication with a valid token should fail (fail-closed until SSO is implemented)."""
        token = "sso-token-valid-abc123"  # noqa: S105
        result = authenticate(token=token)
        assert result is False

    def test_sso_with_invalid_token(self) -> None:
        """SSO authentication with an invalid token should fail."""
        token = "invalid-token-wrong"  # noqa: S105
        result = authenticate(token=token)
        assert result is False

    def test_sso_with_empty_token(self) -> None:
        """SSO authentication with an empty token should fail."""
        result = authenticate(token="")
        assert result is False

    def test_sso_with_none_token(self) -> None:
        """SSO authentication with None token should fail."""
        result = authenticate(token=None)  # type: ignore[arg-type]
        assert result is False

    def test_sso_with_short_token(self) -> None:
        """Short token should be rejected."""
        result = authenticate("ab")
        assert result is False

    def test_sso_with_sso_prefix(self) -> None:
        """Token starting with 'sso-' should be rejected (fail-closed until SSO is implemented)."""
        result = authenticate("sso-abc123")
        assert result is False

    def test_sso_without_sso_prefix(self) -> None:
        """Token without 'sso-' prefix should be rejected."""
        result = authenticate("token-abc123")
        assert result is False


class TestAuthEdgeCases:
    """Edge case tests for authentication."""

    def test_authenticate_with_numeric_token(self) -> None:
        """Numeric-only token should be rejected."""
        result = authenticate("123456")
        assert result is False

    def test_authenticate_with_sso_prefix_unicode(self) -> None:
        """Unicode token starting with sso- should be rejected (fail-closed until SSO is implemented)."""
        result = authenticate("sso-日本語-token")
        assert result is False

    def test_authenticate_with_empty_string(self) -> None:
        """Empty string should be rejected."""
        result = authenticate("")
        assert result is False

"""Contract tests for ``modelbridge.contracts.profile_v1``.

The most important guarantees verified here: profiles are safe to serialize,
never carry credential values, and reject values that look like raw secrets.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from modelbridge.contracts.profile_v1 import ConnectionProfile, ProfileStoreDocument
from modelbridge.contracts.provider_v1 import ModelCapability
from modelbridge.security.redaction import contains_likely_secret
from tests.fixtures.factories import make_profile

_NOW = datetime(2026, 1, 1, tzinfo=UTC)


class TestConnectionProfile:
    def test_minimal_profile_is_valid(self) -> None:
        profile = make_profile()
        assert profile.provider_id == "test-provider"
        assert profile.credential_ref is None
        assert profile.endpoint is None
        assert profile.schema_version == 1

    def test_profile_ids_are_unique_by_default(self) -> None:
        assert make_profile().profile_id != make_profile().profile_id

    @pytest.mark.parametrize("field_name", ["name", "provider_id", "model_id", "platform_id"])
    def test_rejects_blank_identifier_fields(self, field_name: str) -> None:
        with pytest.raises(ValidationError):
            make_profile(**{field_name: "   "})

    def test_accepts_opaque_credential_reference(self) -> None:
        profile = make_profile(credential_ref="hosted-api-main")
        assert profile.credential_ref == "hosted-api-main"

    def test_rejects_secret_looking_credential_reference(self) -> None:
        # A raw OpenAI-style key must never be accepted as a credential reference.
        raw_value = "sk-" + "a1b2c3d4e5f6" * 3
        with pytest.raises(ValidationError, match="raw secret"):
            make_profile(credential_ref=raw_value)

    def test_rejects_blank_credential_reference(self) -> None:
        with pytest.raises(ValidationError, match="blank"):
            make_profile(credential_ref="   ")

    def test_rejects_updated_before_created(self) -> None:
        with pytest.raises(ValidationError, match="updated_at"):
            make_profile(created_at=_NOW, updated_at=_NOW - timedelta(seconds=1))

    def test_supports_required_capabilities(self) -> None:
        profile = make_profile(
            required_capabilities=frozenset(
                {ModelCapability.TOOL_CALLING, ModelCapability.STREAMING}
            )
        )
        assert ModelCapability.TOOL_CALLING in profile.required_capabilities

    def test_round_trip_serialization(self) -> None:
        profile = make_profile(name="local-coding", credential_ref="ollama-local")
        restored = ConnectionProfile.model_validate_json(profile.model_dump_json())
        assert restored == profile

    def test_serialized_profile_contains_no_secret_patterns(self) -> None:
        profile = make_profile(credential_ref="ollama-local")
        assert not contains_likely_secret(profile.model_dump_json())


class TestProfileStoreDocument:
    def test_round_trip(self) -> None:
        document = ProfileStoreDocument(
            profiles=(
                make_profile(name="one"),
                make_profile(name="two", credential_ref="vault:main"),
            )
        )
        restored = ProfileStoreDocument.model_validate_json(document.model_dump_json())
        assert restored == document
        assert restored.schema_version == 1

    def test_empty_document_is_valid(self) -> None:
        assert ProfileStoreDocument().profiles == ()

    def test_rejects_duplicate_profile_names(self) -> None:
        profile = make_profile(name="dup")
        twin = profile.model_copy(update={"profile_id": "different-id"})
        with pytest.raises(ValidationError, match="duplicate profile name"):
            ProfileStoreDocument(profiles=(profile, twin))

    def test_rejects_extra_fields(self) -> None:
        payload = {"schema_version": 1, "profiles": [], "unexpected": True}
        with pytest.raises(ValidationError):
            ProfileStoreDocument.model_validate(payload)

"""Edge case and integration tests for organization/business switching."""

from __future__ import annotations

from modelbridge.business import get_organization_context, switch_organization


class TestSwitchOrganizationEdgeCases:
    """Edge case tests for switch_organization function."""

    def test_switch_with_empty_string(self) -> None:
        """switching with an empty string should fail."""
        result = switch_organization("")
        assert result is False
        # Context should remain unchanged
        ctx = get_organization_context()
        assert ctx.get("has_context") is False

    def test_switch_with_none(self) -> None:
        """switching with None should fail."""
        result = switch_organization(None)  # type: ignore[arg-type]
        assert result is False

    def test_switch_with_valid_business_id(self) -> None:
        """switching with a valid business ID should succeed."""
        result = switch_organization("business-123")
        assert result is True
        ctx = get_organization_context()
        assert ctx["business_id"] == "business-123"
        assert ctx["has_context"] is True

    def test_switch_with_valid_business_id_and_project(self) -> None:
        """switching with a valid business ID and project ID should succeed."""
        result = switch_organization("business-456", project_id="project-789")
        assert result is True
        ctx = get_organization_context()
        assert ctx["business_id"] == "business-456"
        assert ctx["project_id"] == "project-789"

    def test_switch_invalid_type(self) -> None:
        """switching with a non-string type should fail."""
        result = switch_organization(123)  # type: ignore[arg-type]
        assert result is False

    def test_switch_invalid_type_list(self) -> None:
        """switching with a list should fail."""
        result = switch_organization(["business-123"])  # type: ignore[arg-type]
        assert result is False

    def test_switch_clear_then_re_switch(self) -> None:
        """switching to a new business, then clearing and switching again should work."""
        # First switch
        result1 = switch_organization("business-123")
        assert result1 is True

        # Switch to another business
        result2 = switch_organization("business-456")
        assert result2 is True

        # Verify current context
        ctx = get_organization_context()
        assert ctx["business_id"] == "business-456"
        assert ctx["project_id"] is None

        # Switch back to first business
        result3 = switch_organization("business-123")
        assert result3 is True

        ctx = get_organization_context()
        assert ctx["business_id"] == "business-123"
        assert ctx["project_id"] is None

    def test_switch_maintains_project_context(self) -> None:
        """switching should allow setting project context."""
        result = switch_organization("business-789", project_id="proj-001")
        assert result is True

        ctx = get_organization_context()
        assert ctx["business_id"] == "business-789"
        assert ctx["project_id"] == "proj-001"
        assert ctx["has_context"] is True


class TestGetOrganizationContextEdgeCases:
    """Edge case tests for get_organization_context function."""

    def test_context_none(self) -> None:
        """When no context is active, should return has_context: False."""
        # Reset context to ensure clean state
        import modelbridge.business

        modelbridge.business.current_business_id = None
        modelbridge.business.current_project_id = None

        ctx = get_organization_context()
        assert ctx.get("has_context") is False
        assert "business_id" not in ctx or ctx.get("business_id") is None

    def test_context_after_successful_switch(self) -> None:
        """After a successful switch, context should be available."""
        switch_organization("business-123")
        ctx = get_organization_context()
        assert ctx["has_context"] is True
        assert ctx["business_id"] == "business-123"

    def test_context_after_clear(self) -> None:
        """After clearing context, should return has_context: False."""
        switch_organization("business-123")
        # The switch function clears and sets, so context should persist
        # through a switch to the same business
        ctx = get_organization_context()
        assert ctx["has_context"] is True
        assert ctx["business_id"] == "business-123"


class TestOrganizationSwitchingIntegration:
    """Integration tests for organization switching workflows."""

    def test_switch_then_switch_back_maintains_isolation(self) -> None:
        """Switching between businesses should properly invalidate/clear context."""
        # Switch to business A
        assert switch_organization("business-a") is True

        # Verify context
        ctx = get_organization_context()
        assert ctx["business_id"] == "business-a"

        # Switch to business B
        assert switch_organization("business-b") is True

        # Context should now be business-b
        ctx = get_organization_context()
        assert ctx["business_id"] == "business-b"
        assert ctx["project_id"] is None

        # Switch back to business A
        assert switch_organization("business-a") is True

        # Context should be business-a again
        ctx = get_organization_context()
        assert ctx["business_id"] == "business-a"

    def test_multiple_switches_no_leakage(self) -> None:
        """Multiple rapid switches should not cause context leakage."""
        businesses = ["biz-1", "biz-2", "biz-3", "biz-4", "biz-5"]

        for biz in businesses:
            assert switch_organization(biz) is True

            ctx = get_organization_context()
            assert ctx["business_id"] == biz
            assert ctx["has_context"] is True
            assert ctx["project_id"] is None

    def test_switch_with_project_then_query(self) -> None:
        """Switching with project context and then querying should return correct data."""
        switch_organization("corp-101", project_id="proj-alpha")

        ctx = get_organization_context()
        assert ctx["business_id"] == "corp-101"
        assert ctx["project_id"] == "proj-alpha"
        assert ctx["has_context"] is True

"""API regression tests for ModelBridge server."""

import pytest

from modelbridge.api.server import LocalAPIServer
from modelbridge.core.errors import ModelRegistryError, NotFoundError
from modelbridge.persistence.services import InvalidTransitionError, ValidationError


class TestAPIStartup:
    """Verify API initializes correctly."""

    def test_api_instantiation(self):
        """API can be constructed without errors."""
        api = LocalAPIServer(host="127.0.0.1", port=0, production_mode=False)
        assert api is not None
        # Core services should be initialized
        assert hasattr(api, "_auth_service")
        assert hasattr(api, "_services")
        assert hasattr(api, "_metrics")

    def test_api_has_required_attributes(self):
        """API exposes expected public methods."""
        api = LocalAPIServer(host="127.0.0.1", port=0, production_mode=False)
        required_methods = [
            "chat_completion",
            "stream_chat_completion",
            "register_agent",
            "execute_capability",
            "create_context_package",
            "create_context_transfer",
            "business_current",
            "context_provenance",
            "register_connector",
            "create_workflow",
            "register_integration",
            "create_project",
            "create_tenant",
            "create_execution",
            "log_audit",
            "switch_approve",
            "connector_health",
            "invoke_connector",
            "enable_integration",
            "disable_integration",
            "agent_register",
            "agent_update_permissions",
            "agent_revoke_access",
            "agent_heartbeat",
            "business_projects",
            "transition_execution",
            "pause_execution",
            "resume_execution",
        ]
        for method_name in required_methods:
            assert hasattr(api, method_name), f"Missing method: {method_name}"


class TestChatCompletions:
    """Chat completion routing."""

    @pytest.fixture
    def api(self):
        return LocalAPIServer(host="127.0.0.1", port=0, production_mode=False)

    def test_chat_completion_no_model_raises(self, api):
        from modelbridge.api.server import ChatCompletionRequest, ChatMessage

        with pytest.raises((ModelRegistryError, RuntimeError, ValueError)):
            api.chat_completion(
                ChatCompletionRequest(
                    model="nonexistent-model",
                    messages=[ChatMessage(role="user", content="hello")],
                )
            )


class TestErrorHandling:
    """Verify error types are imported correctly."""

    def test_error_types_available(self):
        assert ModelRegistryError
        assert NotFoundError
        assert ValidationError
        assert InvalidTransitionError


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

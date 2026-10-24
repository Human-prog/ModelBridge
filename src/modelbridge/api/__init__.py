"""ModelBridge local API server package.

Phase 16: OpenAI-compatible facade served by the local API for OpenCode to
consume as a gateway client.
"""

from modelbridge.api.server import (
    DEFAULT_HOST,
    DEFAULT_PORT,
    ChatCompletionRequest,
    ChatCompletionResponse,
    LocalAPIServer,
    ModelListResponse,
)

__all__ = [
    "DEFAULT_HOST",
    "DEFAULT_PORT",
    "ChatCompletionRequest",
    "ChatCompletionResponse",
    "LocalAPIServer",
    "ModelListResponse",
]

"""Agent adapters."""

from modelbridge.agents.adapters.generic_http import GenericHTTPAgentAdapter
from modelbridge.agents.adapters.hermes import HermesAgentAdapter
from modelbridge.agents.adapters.opencode import OpenCodeAgentAdapter

__all__ = [
    "GenericHTTPAgentAdapter",
    "HermesAgentAdapter",
    "OpenCodeAgentAdapter",
]

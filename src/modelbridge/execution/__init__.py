"""Capability execution package.

The Milestone 3 capability execution path lives here.  It reuses the existing
permission engine, capability catalog, persistence services, audit service,
and API server -- it introduces no parallel systems.
"""

from modelbridge.execution.gateway import CapabilityExecutionService

__all__ = ["CapabilityExecutionService"]

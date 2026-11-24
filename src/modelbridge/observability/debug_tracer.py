"""Content-free debug tracer for ModelBridge.

Emits JSON Lines to stderr, gated by MODELBRIDGE_DEBUG_ACTIONS and
MODELBRIDGE_DEBUG_PIPELINE environment variables.  Never contains frames,
audio, transcripts, prompts, completions, secrets, or sensitive parameters
-- only component name, stage, action, result, and bounded metadata.

Disabled by default.  Enable with:

    MODELBRIDGE_DEBUG_ACTIONS=1   # trace action-level events
    MODELBRIDGE_DEBUG_PIPELINE=1  # trace pipeline/stage-level events
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any


def _env_enabled(name: str) -> bool:
    return os.getenv(name, "0").strip().lower() in {"1", "true", "yes", "on"}


DEBUG_ACTIONS = _env_enabled("MODELBRIDGE_DEBUG_ACTIONS")
DEBUG_PIPELINE = _env_enabled("MODELBRIDGE_DEBUG_PIPELINE")


class DebugEvent:
    """Content-free debug event serialized as JSON."""

    def __init__(
        self,
        *,
        component: str,
        name: str,
        kind: str,
        result: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.component = component
        self.name = name
        self.kind = kind  # "action" or "pipeline"
        self.result = result
        self.metadata = metadata or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "component": self.component,
            "kind": self.kind,
            "metadata": self.metadata,
            "name": self.name,
            "result": self.result,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), default=str, separators=(",", ":"))


def trace_action(
    *,
    component: str,
    action: str,
    result: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Emit a content-free action-level debug event.

    Gated by MODELBRIDGE_DEBUG_ACTIONS=1.  *metadata* must not contain
    frames, audio, transcripts, prompts, completions, secrets, or
    sensitive parameters.
    """
    if not DEBUG_ACTIONS:
        return
    event = DebugEvent(
        component=component,
        name=action,
        kind="action",
        result=result,
        metadata=metadata,
    )
    print(event.to_json(), file=sys.stderr)


def trace_pipeline(
    *,
    component: str,
    stage: str,
    result: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Emit a content-free pipeline/stage-level debug event.

    Gated by MODELBRIDGE_DEBUG_PIPELINE=1.  *metadata* must not contain
    frames, audio, transcripts, prompts, completions, secrets, or
    sensitive parameters.
    """
    if not DEBUG_PIPELINE:
        return
    event = DebugEvent(
        component=component,
        name=stage,
        kind="pipeline",
        result=result,
        metadata=metadata,
    )
    print(event.to_json(), file=sys.stderr)


def is_debug_enabled() -> bool:
    """Return True if either debug trace is enabled."""
    return DEBUG_ACTIONS or DEBUG_PIPELINE

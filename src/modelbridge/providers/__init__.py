"""Provider adapters registry package.

Phase 1 defines the contract only.  Concrete adapters ship in later phases:
Ollama (Phase 2), generic OpenAI-compatible (Phase 5), GitHub (Phase 11), hosted APIs (Phase 8+).
"""

from __future__ import annotations

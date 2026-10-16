"""Versioned, externally serialized contracts shared by core, adapters and CLI.

Modules are named after their schema: ``provider_v1`` is schema version 1 of the
provider contract.  Incompatible changes create a new module and a migration
decision document rather than mutating an existing one.
"""

from __future__ import annotations

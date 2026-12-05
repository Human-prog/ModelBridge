"""Authentication principal model and credential resolution.

This module defines the ``Principal`` value object used to represent the
authenticated identity of an API request, and the logic used to derive that
principal exclusively from validated authentication credentials.

Design decisions (Milestone 3.1):

* A principal carries only identity -- never credentials, secrets, or tokens.
* The principal is resolved per-request and attached to the request handler
  instance; no global mutable principal state is introduced.
* Loopback requests are authenticated as a single ``local`` principal (the
  existing loopback trust model is preserved unchanged).
* Remote requests require a valid bearer token; the principal identifier is a
  salted hash of the token, never the token itself.
* Invalid or missing credentials resolve to ``None`` -- fail-closed.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Principal:
    """Authenticated identity of a single API request.

    ``id`` is a stable, non-secret identifier derived from validated
    credentials.  ``source`` describes how the principal was established
    (``loopback`` or ``remote``).  No credential material is stored here.
    """

    id: str
    source: str  # "loopback" | "remote"

    def __repr__(self) -> str:
        return f"Principal(id={self.id!r}, source={self.source!r})"

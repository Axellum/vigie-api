"""Entity tags of the answers served already serialized: a client that sends back the tag it holds gets a 304 without the body."""

from __future__ import annotations

import hashlib
from typing import Optional


def etag_of(body: bytes) -> str:
    """A strong entity tag of the bytes (the first 32 hex digits of their SHA-256, in quotes)."""
    return '"' + hashlib.sha256(body).hexdigest()[:32] + '"'


def etag_matches(if_none_match: Optional[str], etag: str) -> bool:
    """Whether ``If-None-Match`` names this tag (weak comparison, as RFC 9110 asks for ``If-None-Match``), or is ``*``."""
    if not if_none_match:
        return False
    wanted = etag.removeprefix("W/")
    for candidate in if_none_match.split(","):
        candidate = candidate.strip()
        if candidate == "*" or candidate.removeprefix("W/") == wanted:
            return True
    return False

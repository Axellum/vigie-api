"""What a client of ``WS /v1/stream`` may use of the API: connections open at once, and messages it sends.

A connection stays open for days (one per place of a Home Assistant), so nothing in front of the API counts it once it is open: the
limit of requests of a proxy sees one ``GET`` when it starts. Each connection takes memory, every push is written to all of them, and
a ``follow`` works out the warnings of a position. Neither had a bound.

No address is read here: the bound on the connections is that of the instance. Whoever is refused still has ``GET /v1/vigilances``,
which is where the states come from (the push is only a hint to read it again).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Optional

from app import clock

STREAM_MAX_CONNECTIONS_ENV = "VIGIE_STREAM_MAX_CONNECTIONS"
# Zero or a word that is not a number gives this default: the stream always has a bound.
DEFAULT_STREAM_MAX_CONNECTIONS = 500
# Seconds a client refused for want of room is asked to wait.
STREAM_RETRY_AFTER_S = 300

# A client sends one "follow" per place (ten at most) when it connects, then at most a "ping" now and then.
STREAM_MESSAGE_BURST = 30
STREAM_MESSAGES_PER_S = 1.0
# The longest useful message is a "follow" of about 60 characters. The command of the image gives uvicorn the same bound in bytes
# (``--ws-max-size``), so that a longer one is not even read whole.
STREAM_MESSAGE_MAX_CHARS = 4096

# Close codes of RFC 6455 (section 7.4.1).
CLOSE_POLICY = 1008
CLOSE_TOO_BIG = 1009
CLOSE_TRY_LATER = 1013

REFUSED_CONNECTIONS = "connections"
REFUSED_MESSAGES = "messages"
REFUSED_SIZE = "size"
REFUSAL_REASONS = (REFUSED_CONNECTIONS, REFUSED_MESSAGES, REFUSED_SIZE)


def stream_max_connections(env: Optional[Mapping[str, str]] = None) -> int:
    """``VIGIE_STREAM_MAX_CONNECTIONS``: a whole number above zero, else the default."""
    raw = (os.environ if env is None else env).get(STREAM_MAX_CONNECTIONS_ENV, "").strip()
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_STREAM_MAX_CONNECTIONS
    return value if value > 0 else DEFAULT_STREAM_MAX_CONNECTIONS


class MessageAllowance:
    """The messages one connection may still send: ``burst`` at once, then ``per_s`` a second (a token bucket)."""

    def __init__(self, burst: int = STREAM_MESSAGE_BURST, per_s: float = STREAM_MESSAGES_PER_S) -> None:
        self._burst = float(burst)
        self._per_s = per_s
        self._left = float(burst)
        self._at = clock.monotonic()

    def take(self) -> bool:
        """Count one message; ``False`` when the connection has sent too many."""
        now = clock.monotonic()
        self._left = min(self._burst, self._left + max(0.0, now - self._at) * self._per_s)
        self._at = now
        if self._left < 1.0:
            return False
        self._left -= 1.0
        return True

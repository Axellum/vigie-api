"""Who a request is read for: the caller behind the proxy, known by a hash held in memory only, or nobody (everyone).

``CallerMiddleware`` notes the caller of a request for the reads it starts, so that one caller gets at most a share of the call
budget of a provider asked place by place (``CallerShares`` in ``app/collectors/budget.py``, ``VIGIE_CALLER_SHARE``).

- Only a request that came through a proxy that sets ``X-Forwarded-For`` has a caller. One without that header (a site on the same
  host that asks for all its visitors, an instance at home) has none, and no share: the budget of the provider is its only bound.
- A caller is a keyed hash of its address, under a key drawn at the start of the process and never written: the address itself is
  not kept, logged or counted. An IPv6 address counts by its /56 (what a home line is usually given), an IPv4 address by itself: the
  phones behind one address of an operator are one caller.
- An answer made while a share was refusing something is less than another caller would get: it leaves with ``Cache-Control:
  no-store``, so that no cache on the way gives it to somebody else.
- What is read for everyone (an answer kept ready, the watched zones) is read in a ``for_everyone()`` block: it is nobody's share.
"""

from __future__ import annotations

import contextlib
import contextvars
import hashlib
import ipaddress
import os
from collections.abc import Iterator
from typing import Optional

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

IPV6_PREFIX = 56
_KEY = os.urandom(16)
_CALLER: contextvars.ContextVar[Optional[bytes]] = contextvars.ContextVar("vigie_caller", default=None)


class _Answer:
    """The answer being made for a request: whether a share refused one of its reads (or of the tasks it started)."""

    __slots__ = ("refused",)

    def __init__(self) -> None:
        self.refused = False


_ANSWER: contextvars.ContextVar[Optional[_Answer]] = contextvars.ContextVar("vigie_answer", default=None)


def caller_of(forwarded_for: Optional[str]) -> Optional[bytes]:
    """The caller named by ``X-Forwarded-For`` (its first address, as the proxy of the project sets it); ``None`` without one."""
    raw = (forwarded_for or "").split(",")[0].strip()
    if not raw:
        return None
    try:
        address = ipaddress.ip_address(raw)
    except ValueError:
        group = raw  # not an address: whatever the proxy wrote is one caller
    else:
        mapped = address.ipv4_mapped if isinstance(address, ipaddress.IPv6Address) else None
        if mapped is not None:
            group = str(mapped)
        elif address.version == 6:
            group = str(ipaddress.ip_network(f"{address}/{IPV6_PREFIX}", strict=False).network_address)
        else:
            group = str(address)
    return hashlib.blake2b(group.encode(), digest_size=16, key=_KEY).digest()


def current_caller() -> Optional[bytes]:
    """The caller the running code reads for; ``None`` for everyone (a background task, a request without a proxy)."""
    return _CALLER.get()


def note_refusal() -> None:
    """A share just refused a read of the request being answered."""
    answer = _ANSWER.get()
    if answer is not None:
        answer.refused = True


@contextlib.contextmanager
def reading_for(caller: Optional[bytes]) -> Iterator[None]:
    """For the reads made inside (and in the tasks they start): they are ``caller``'s."""
    token = _CALLER.set(caller)
    try:
        yield
    finally:
        _CALLER.reset(token)


def for_everyone() -> contextlib.AbstractContextManager[None]:
    """For the reads made inside: what they bring serves everyone, so they count in nobody's share."""
    return reading_for(None)


class CallerMiddleware:
    """Notes the caller of each HTTP request while it is answered; an answer its share reduced is for no cache."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        header = next((value for name, value in scope.get("headers", ()) if name == b"x-forwarded-for"), b"")
        answer = _Answer()

        async def sent(message: Message) -> None:
            if answer.refused and message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        token = _ANSWER.set(answer)
        try:
            with reading_for(caller_of(header.decode("latin-1"))):
                await self.app(scope, receive, sent)
        finally:
            _ANSWER.reset(token)

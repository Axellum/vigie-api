"""Answers kept ready, already serialized, until something they were made from changes: ``GET /v1/events``, ``GET /v1/snapshot``
and ``GET /v1/geojson/hazards`` (one ``EventsAnswers`` for the events, one for the other two).

The world view reads about sixty sources, groups every warning and hazard, and writes several megabytes of JSON: 150 ms at every
call on the server, although its inputs only change when a source is read again (every few minutes at best). The answer is kept
for each set of parameters, and served again while ``freshness.Witness.still_holds()``: every cache entry the computation read is
still the entry of its collector and still fresh, so that computing it again would send no request and read the same objects. It is
dropped as soon as one of them is replaced or expires, when a warning ends (the answer holds only warnings in force), or when the
state that is not in a collector's cache changes (simulation, watched zones, settings, the registry read). A read that failed (and
would be tried again) or a partial read (documents still to be fetched) is never kept.

Calls that arrive while the answer is being worked out share that one computation. ``server_utc`` and ``fetched_age_s`` of
``coverage`` are those of the moment it was worked out.

Each answer has a strong entity tag (``etag_of`` of its bytes), worked out once with it: the routes answer 304 to an
``If-None-Match`` that names it. The scheduler keeps the answers that visitors asked for within the last day ready
(``warm``, every cycle): an answer that no longer holds is worked out again then, by the same function and with the same
parameters as the visitor's request, so that the next visitor does not wait for it.

``GET /v1/health`` counts the answers that could not be kept and the ones dropped, by reason (``freshness.Witness.why_not``: the
provider, never a cache key).
"""

from __future__ import annotations

import asyncio
from collections import Counter, OrderedDict
from collections.abc import Awaitable, Callable, Hashable
from dataclasses import dataclass
from typing import Any, Optional

from app import clock, freshness
from app.callers import for_everyone
from app.etag import etag_of

MAX_ENTRIES = 8  # sets of parameters kept (the world, its compact form, a few countries)
MAX_BYTES = 64 * 1024 * 1024  # what all of them may weigh together (the world with every warning is about 6 MB)
REASONS_SHOWN = 8  # the most frequent reasons ``stats()`` lists
WANTED_S = 86400.0  # an answer nobody asked for within this long is not kept ready by ``warm``
MAX_RECIPES = 32  # sets of parameters ``warm`` remembers (the most recently asked)

State = tuple[Any, ...]


def same_state(a: State, b: State) -> bool:
    """True when every element is the same object as last time (or an equal number)."""
    return len(a) == len(b) and all(x is y or (isinstance(x, (int, bool)) and isinstance(y, (int, bool)) and x == y) for x, y in zip(a, b, strict=True))


@dataclass
class Kept:
    """An answer and what it was made from."""

    body: bytes
    witness: freshness.Witness
    state: State
    etag: str


class EventsAnswers:
    """The answers of ``GET /v1/events``, serialized, by set of parameters."""

    def __init__(self, max_entries: int = MAX_ENTRIES, max_bytes: int = MAX_BYTES) -> None:
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self._kept: OrderedDict[Hashable, Kept] = OrderedDict()
        self._inflight: dict[Hashable, asyncio.Task[tuple[bytes, str]]] = {}
        self.hits = 0  # answers served from what was kept
        self.misses = 0  # answers worked out
        self.not_kept = 0  # of those, the ones that could not be kept (a failed read, documents to come, the state moved)
        self.not_kept_by: Counter[str] = Counter()  # why
        self.dropped_by: Counter[str] = Counter()  # why kept answers stopped holding
        self.warmed = 0  # answers worked out again by ``warm``, before a visitor asked
        # What ``warm`` needs to work an answer out again, by set of parameters: the state, the work, when a visitor last asked.
        self._recipes: OrderedDict[Hashable, tuple[Callable[[], State], Callable[[], Awaitable[bytes]], float]] = OrderedDict()

    def __len__(self) -> int:
        return len(self._kept)

    def size_bytes(self) -> int:
        return sum(len(kept.body) for kept in self._kept.values())

    def stats(self) -> dict[str, Any]:
        """What ``GET /v1/health`` says of it: how many answers are kept, what they weigh, how the calls were served, and why not."""
        return {
            "kept": len(self._kept),
            "bytes": self.size_bytes(),
            "hits": self.hits,
            "misses": self.misses,
            "not_kept": self.not_kept,
            "not_kept_by": dict(self.not_kept_by.most_common(REASONS_SHOWN)),
            "dropped_by": dict(self.dropped_by.most_common(REASONS_SHOWN)),
            "warmed": self.warmed,
        }

    async def get(self, key: Hashable, state: Callable[[], State], work: Callable[[], Awaitable[bytes]]) -> bytes:
        """The answer for ``key``: the one kept when it still holds, else ``work()`` (once, whatever the number of callers)."""
        return (await self.get_tagged(key, state, work))[0]

    async def get_tagged(
        self, key: Hashable, state: Callable[[], State], work: Callable[[], Awaitable[bytes]], asked: bool = True
    ) -> tuple[bytes, str]:
        """The answer for ``key`` and its entity tag. ``asked``: a visitor asked for it (``warm`` keeps it ready for a day)."""
        if asked:
            self._recipes[key] = (state, work, clock.wall())
            self._recipes.move_to_end(key)
            while len(self._recipes) > MAX_RECIPES:
                self._recipes.popitem(last=False)
        kept = self._kept.get(key)
        if kept is not None:
            why = "state changed" if not same_state(kept.state, state()) else kept.witness.why_not()
            if why is None:
                self._kept.move_to_end(key)
                self.hits += 1
                return kept.body, kept.etag
            self.dropped_by[why] += 1
            del self._kept[key]
        loop = asyncio.get_running_loop()
        task = self._inflight.get(key)
        if task is not None and (task.done() or task.get_loop() is not loop):
            self._inflight.pop(key, None)  # a leftover of a closed event loop (a test client, a restarted server)
            task = None
        if task is None:
            self.misses += 1
            task = loop.create_task(self._compute(key, state, work))
            self._inflight[key] = task
            task.add_done_callback(lambda done, k=key: self._done(k, done))
        return await asyncio.shield(task)

    async def warm(self, wanted_s: float = WANTED_S) -> int:
        """Work out again the answers visitors asked for within ``wanted_s`` that no longer hold; how many were worked out.

        An answer that still holds costs nothing (``get_tagged`` serves it). One that fails is left to the next visitor."""
        now = clock.wall()
        worked = 0
        for key, (state, work, asked_at) in list(self._recipes.items()):
            if now - asked_at >= wanted_s:
                self._recipes.pop(key, None)
                continue
            misses = self.misses
            try:
                await self.get_tagged(key, state, work, asked=False)
            except Exception:  # the visitor's next request tries again, and says what failed
                continue
            if self.misses > misses:
                worked += 1
        self.warmed += worked
        return worked

    def _done(self, key: Hashable, task: asyncio.Task[tuple[bytes, str]]) -> None:
        if self._inflight.get(key) is task:
            del self._inflight[key]
        if not task.cancelled():
            task.exception()  # every caller may have gone: the error is not "never retrieved"

    async def _compute(self, key: Hashable, state: Callable[[], State], work: Callable[[], Awaitable[bytes]]) -> tuple[bytes, str]:
        before = state()
        with for_everyone(), freshness.watching() as witness:  # kept for every caller: in nobody's share of a call budget
            body = await work()
        # Kept only if what it read could be read again as is: nothing replaced it meanwhile, nothing failed, no state moved.
        if not witness.reusable:
            why: Optional[str] = witness.why_not()
        elif not witness.reads():
            why = "nothing read"
        elif not same_state(before, state()):
            why = "state changed"
        else:
            why = witness.why_not()
        etag = etag_of(body)
        if why is None:
            self._kept[key] = Kept(body, witness, before, etag)
            self._kept.move_to_end(key)
            while len(self._kept) > self.max_entries or (len(self._kept) > 1 and self.size_bytes() > self.max_bytes):
                self._kept.popitem(last=False)
        else:
            self.not_kept += 1
            self.not_kept_by[why] += 1
        return body, etag

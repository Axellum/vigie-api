"""The hours of GFS the next radar images need, read before they come (ADR 0114).

An image is worked out as soon as it is there: the air above it must be known by then. One hour of GFS serves about twelve images; the hours of the
images of the last quarter of an hour and of the next ten minutes are kept, nothing else. An hour that could not be read is asked again five
minutes later, as long as an image needs it; when the failure came after the indexes, which costs up to sixteen requests, the wait doubles each time. Until it comes, or when it never does, ``at`` says ``None``: nothing stands in for it.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Optional

import numpy as np

from app import clock
from app.collectors.noaa_gfs import Hour, NoaaGfsCollector, hour_of

logger = logging.getLogger(__name__)

CHECK_EVERY_S = 30.0
RETRY_S = 300.0
IMAGE_S = 300
BEHIND_S, AHEAD_S = 900, 600
INDEXES = 2  # the requests before the first field


class GfsAhead:
    """Reads and keeps the hours while the application runs."""

    def __init__(self, collector: NoaaGfsCollector) -> None:
        self.collector = collector
        self._kept: dict[Hour, np.ndarray] = {}
        self._failed: dict[Hour, tuple[int, float]] = {}  # how many times, and not to be asked again before
        self._error = ""
        self._task: Optional[asyncio.Task[None]] = None

    def at(self, image: int) -> Optional[tuple[Hour, np.ndarray]]:
        """The hour of an image and its fields, or ``None`` when they are not there."""
        hour = hour_of(image)
        fields = self._kept.get(hour)
        return None if fields is None else (hour, fields)

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.get_running_loop().create_task(self._loop())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _loop(self) -> None:
        while True:
            try:
                if await self.check():
                    self._error = ""
            except asyncio.CancelledError:
                raise
            except Exception as error:  # an experiment never stops the API (rule 3)
                said = self.collector.redact(f"{type(error).__name__}: {error}")
                if said != self._error:  # said once, not at each try
                    logger.warning("air above, in shadow: an hour of GFS was not read (%s)", said)
                self._error = said
            await asyncio.sleep(CHECK_EVERY_S)

    async def check(self) -> bool:
        """One turn. True when an hour was read."""
        now = clock.wall()
        last = int(now) // IMAGE_S * IMAGE_S
        needed = list(dict.fromkeys(hour_of(image) for image in range(last - BEHIND_S, last + AHEAD_S + 1, IMAGE_S)))
        self._kept = {hour: fields for hour, fields in self._kept.items() if hour in needed}
        self._failed = {hour: failed for hour, failed in self._failed.items() if hour in needed}
        for hour in needed:
            times, not_before = self._failed.get(hour, (0, 0.0))
            if hour in self._kept or now < not_before:
                continue
            sent = self.collector.requests_total
            try:
                self._kept[hour] = await self.collector.hour(hour)
            except Exception:
                # Not asked at all (the circuit is open after another hour, or the budget is short): that is not a failure of this one.
                cost = self.collector.requests_total - sent
                if cost > INDEXES:
                    self._failed[hour] = (times + 1, now + RETRY_S * 2**times)
                elif cost:  # a run that is only late: two requests at most
                    self._failed[hour] = (times, now + RETRY_S)
                raise
            return True
        return False

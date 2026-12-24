"""The hours of GFS the next radar images need, read before they come (ADR 0114).

One hour of GFS serves about twelve images; the hours of the images of the last quarter of an hour and of the next ten minutes are kept, nothing else.
An hour that could not be read is asked again five minutes later, as long as an image needs it; when the failure came after the indexes, which costs
up to sixteen requests, the wait doubles each time. Until it comes, or when it never does, ``at`` says ``None``: nothing stands in for it.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from app import clock
from app.collectors.noaa_gfs import Hour, NoaaGfsCollector, hour_of
from app.services.read_ahead import ReadAhead

IMAGE_S = 300
BEHIND_S, AHEAD_S = 900, 600
INDEXES = 2  # the requests before the first field


class GfsAhead(ReadAhead):
    what = "an hour of GFS"

    def __init__(self, collector: NoaaGfsCollector) -> None:
        super().__init__()
        self.collector = collector
        self._kept: dict[Hour, np.ndarray] = {}

    def redact(self, text: str) -> str:
        return self.collector.redact(text)

    def at(self, image: int) -> Optional[tuple[Hour, np.ndarray]]:
        """The hour of an image and its fields, or ``None`` when they are not there."""
        hour = hour_of(image)
        fields = self._kept.get(hour)
        return None if fields is None else (hour, fields)

    async def check(self) -> bool:
        last = int(clock.wall()) // IMAGE_S * IMAGE_S
        needed = list(dict.fromkeys(hour_of(image) for image in range(last - BEHIND_S, last + AHEAD_S + 1, IMAGE_S)))
        self._kept = {hour: fields for hour, fields in self._kept.items() if hour in needed}
        self._failed = {hour: failed for hour, failed in self._failed.items() if hour in needed}
        for hour in needed:
            if hour in self._kept or not self.may_ask(hour):
                continue
            sent = self.collector.requests_total
            try:
                self._kept[hour] = await self.collector.hour(hour)
            except Exception:
                self.note_failure(hour, self.collector.requests_total - sent, cheap=INDEXES)
                raise
            return True
        return False

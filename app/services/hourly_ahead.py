"""The hours of AROME the learned rain needs beyond the end of AROME-PI, read before the images come (ADR 0118).

The model is the one of the forecast rain map (``GET /v1/rain/field``), on its grid of 0.025 degree, asked through the collector of the map: the same key, pacer and budget. The map itself cannot
be relied on, since it is only read when somebody looks at it. Only the hours the next images need are asked: eight when a run comes, then one an hour until the next.

The trees were learned with the same model on its grid of 0.01 degree. Compared on 2026-12-25 over 30 hours of three runs, at 1,740 gauges, the two say the same: correlation 0.9998 for
the mean over 3 km and for the highest block, which the coarse grid lowers by 1 %.
"""

from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
from typing import Optional

import numpy as np

from app import clock
from app.collectors.base import CollectorUnavailableError
from app.collectors.budget import BudgetExhaustedError
from app.collectors.map_frames import FRAME_RETRY_S, RunMissingError
from app.collectors.meteofrance_rain_field import MeteoFranceRainFieldCollector, RainGrid
from app.services.rain_forecasts import SHAPE, SOUTH, STEP_DEG, WEST, Forecast
from app.services.rain_six_hours import HORIZON_S, WINDOWS
from app.services.read_ahead import ReadAhead

HOUR_S = 3600
RUN_EVERY_S = 3 * HOUR_S
READY_S = 12600  # the run of 2026-12-24 12 UTC had its first 22 hours after 3 h 26, more than what is read here; the one of 21 UTC had nothing after 3 h 24
RUNS_TRIED = 3
BEHIND_S = 900  # an image can come this late
AHEAD_S = 1800  # an hour is asked this long before the first image that needs it


@lru_cache(maxsize=4)
def _part(first: float, step: float, cells: int, first_block: float, blocks: int) -> np.ndarray:
    """``(blocks, cells)`` along one side: the part of each block that each cell of the grid, centred on its point, covers."""
    start = first + step * (np.arange(cells) - 0.5)
    block = first_block + STEP_DEG * (np.arange(blocks)[:, None] - 0.5)
    return np.maximum(np.minimum(start + step, block + STEP_DEG) - np.maximum(start, block), 0.0) / STEP_DEG


def blocks_of_arome(grid: RainGrid) -> np.ndarray:
    """The rain of an hour (mm) on the blocks, first row in the south; ``NaN`` where the model covers less than half of the block."""
    rows, columns = grid.shape
    south_north = _part(grid.south, grid.step_lat, rows, SOUTH, SHAPE[0])
    west_east = _part(grid.west, grid.step_lon, columns, WEST, SHAPE[1])
    values = grid.values[::-1].astype(np.float64)  # the grid starts in the north
    known = np.isfinite(values)
    covered = south_north @ known @ west_east.T
    total = south_north @ np.where(known, values, 0.0) @ west_east.T
    return np.where(covered >= 0.5, total / np.maximum(covered, 1e-9), np.nan).astype(np.float32)


def hours_for(first_image: float, last_image: float) -> list[int]:
    """The ends (UTC seconds) of the hours the windows of these images look at."""
    first, last = int(first_image + WINDOWS[0][0]) // HOUR_S, -(-int(last_image + HORIZON_S) // HOUR_S)
    return [HOUR_S * hour for hour in range(first + 1, last + 1)]


class HourlyAhead(ReadAhead):
    what = "an hour of AROME"

    def __init__(self, rain_map: MeteoFranceRainFieldCollector) -> None:
        super().__init__()
        self.rain_map = rain_map
        self._kept: dict[tuple[int, int], np.ndarray] = {}  # (run, end of the hour) in UTC seconds -> blocks

    def redact(self, text: str) -> str:
        return self.rain_map.redact(text)

    def at(self, image: int) -> Optional[tuple[int, Forecast]]:
        """The latest run that holds every hour the windows of the image need, with those hours; ``None`` when there is none."""
        kept, ends = dict(self._kept), hours_for(image, image)  # asked from the thread of the calculation, while an hour may come
        for run in sorted({run for run, _ in kept}, reverse=True):
            if all((run, end) in kept for end in ends):
                return run, Forecast(ends[0] - HOUR_S, np.stack([kept[run, end] for end in ends]), HOUR_S)
        return None

    async def check(self) -> bool:
        now = clock.wall()
        ends = hours_for(now - BEHIND_S, now + AHEAD_S)
        newest = int((now - READY_S) // RUN_EVERY_S * RUN_EVERY_S)
        runs = [newest - k * RUN_EVERY_S for k in range(RUNS_TRIED)]
        whole = [run for run in runs if all((run, end) in self._kept for end in ends)]
        self._kept = {key: blocks for key, blocks in self._kept.items() if key[0] >= (whole or runs[-1:])[0] and key[1] >= ends[0]}
        self._failed = {run: failed for run, failed in self._failed.items() if run in runs}
        missing: Optional[RunMissingError] = None
        for run in runs:
            if run in whole:
                return False  # an older one would serve nobody, and a newer one not published yet is no news
            if not self.may_ask(run):
                continue
            try:
                for end in ends:
                    if (run, end) not in self._kept:
                        await self._read(run, end)
            except RunMissingError as error:  # published hour by hour: what was read is kept, the rest is asked again
                self._wait(run)
                missing = missing or error
            except (BudgetExhaustedError, CollectorUnavailableError):  # nothing was sent
                raise
            except Exception:
                self._wait(run)
                raise
            else:
                return True
        if missing is not None:
            raise missing
        return False

    def _wait(self, run: int) -> None:
        """Asked again as the map does, whatever the failure: one request each time."""
        self._failed[run] = (1, clock.wall() + FRAME_RETRY_S)

    async def _read(self, run: int, end: int) -> None:
        start, valid = (datetime.fromtimestamp(t, tz=timezone.utc) for t in (run, end))
        self._kept[run, end] = await clock.run_blocking(blocks_of_arome, await self.rain_map.hour_over_france(start, valid))

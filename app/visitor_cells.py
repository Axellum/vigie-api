"""How many distinct forecast cells the visitors of the API ask for in an hour.

The size of the weather caches depends on it: a cell is up to three entries of ``open_meteo_hd``, and the cap of that cache has to
hold the cells of the towns the API reads ahead (``app/services/points_warm.py``) and the ones the visitors ask for. Nothing
measured the second number. ``vigie_api_visitor_distinct_cells_current_hour`` and ``..._last_hour`` (``app/metrics.py``) say it.

Only the two routes a visitor reads a place from, ``GET /v1/point`` and ``GET /v1/points``, note a cell (``app/main.py``). The
read-ahead does not, nor ``/v1/watched-points``: those places are not what visitors ask for, and a watched point is personal.

Zero personal data: a cell is two whole numbers (the position on a grid of 0.05 degrees, the default grid of the forecast), kept
in memory for the current UTC hour only, never in a label, a log line or an answer. Only the two counts leave this module. The set
is bounded (``MAX_CELLS``), and when the hour changes it is dropped, so a client that walks the whole planet cannot grow it.
"""

from __future__ import annotations

import math
from typing import Optional

from app import clock
from app.collectors.grid import DEFAULT_FORECAST_GRID_DEG

CELLS_PER_DEGREE = round(1.0 / DEFAULT_FORECAST_GRID_DEG)  # 20: a cell is 0.05 degrees
# The most cells held for one hour: 32 768, a few MB of whole numbers in a set. About nine times the 3 500 cells an hour that would
# already fill a cache of 16 384 entries (the study of 2026-12-18), and as many cells as the biggest cache cap considered has
# entries. A count that reads this number is "at least this many", not an exact count.
MAX_CELLS = 32_768

_LONGITUDE_CELLS = 360 * CELLS_PER_DEGREE + 1
_LATITUDE_OFFSET = 90 * CELLS_PER_DEGREE
_LONGITUDE_OFFSET = 180 * CELLS_PER_DEGREE


class VisitorCells:
    """The distinct cells asked in the current UTC hour, and how many there were in the one before."""

    def __init__(self, max_cells: int = MAX_CELLS) -> None:
        self.max_cells = max_cells
        self._hour: Optional[int] = None  # the UTC hour (hours since the epoch) the cells below were asked in
        self._cells: set[int] = set()
        self._last_hour_count = 0

    def _roll(self, now: float) -> None:
        """Move to the hour of ``now``: the cells of the hour that ended become a count, the set starts again."""
        hour = int(now // 3600)
        if hour == self._hour:
            return
        # Only the hour right before is "the last hour": after a quiet hour or more nobody asked for anything in it
        self._last_hour_count = len(self._cells) if self._hour is not None and hour == self._hour + 1 else 0
        self._cells = set()  # a new set, so that the memory of a large one is given back
        self._hour = hour

    def note(self, lat: float, lon: float, now: Optional[float] = None) -> None:
        """A visitor asked for the weather of ``(lat, lon)``. A position that is not a number is not a cell."""
        if not (math.isfinite(lat) and math.isfinite(lon)):
            return
        self._roll(clock.wall() if now is None else now)
        if len(self._cells) >= self.max_cells:
            return
        lat_index = round(lat * CELLS_PER_DEGREE) + _LATITUDE_OFFSET
        lon_index = round(lon * CELLS_PER_DEGREE) + _LONGITUDE_OFFSET
        self._cells.add(lat_index * _LONGITUDE_CELLS + lon_index)

    def counts(self, now: Optional[float] = None) -> tuple[int, int]:
        """``(cells asked this hour so far, cells asked in the hour before)``."""
        self._roll(clock.wall() if now is None else now)
        return len(self._cells), self._last_hour_count


CELLS = VisitorCells()


def note(lat: float, lon: float) -> None:
    """A visitor asked ``GET /v1/point`` for ``(lat, lon)``."""
    CELLS.note(lat, lon)


def note_all(places: list[tuple[float, float]]) -> None:
    """A visitor asked ``GET /v1/points`` for ``places``."""
    for lat, lon in places:
        CELLS.note(lat, lon)


def counts() -> tuple[int, int]:
    """``(cells asked this hour so far, cells asked in the hour before)``."""
    return CELLS.counts()


def reset() -> None:
    """Forget everything (for tests)."""
    global CELLS
    CELLS = VisitorCells(CELLS.max_cells)

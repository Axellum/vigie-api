"""Whether the means of several models are told whole, with a model missing, from an old read, or not at all (ADR 0148).

Counted at each point of France whose weather is put together, and kept for the last hour: ``GET /v1/health`` says it, and
``vigie_api_means_told_total`` counts it since the start. No place is kept.
"""

from __future__ import annotations

from collections import deque
from typing import Optional

from app import clock
from app.metrics import MEANS_TOLD_TOTAL

#: Every model; one missing or replaced; an old read of our instance, that could not be read again; what is served without the mean.
FULL, SHORT, KEPT, SERVED = STEPS = ("full", "short", "kept", "served")
#: A cell is read again after an hour, by the first that asks for it: an older read is one that failed since.
OLD_READ_S = 5400
FORECASTS = ("rain", "rain_week", "temperature", "temperature_later", "temperature_week", "wind_direction", "gusts")
WINDOW_S = 3600
_SLICE_S = 300
#: Under this number of answers in the hour, nothing is said of a forecast: a single slow read is not an outage.
FEWEST = 10


class MeansTold:
    def __init__(self) -> None:
        self._slices: deque[tuple[int, dict[tuple[str, str], int]]] = deque()

    def note(self, forecast: str, step: str, read_at: Optional[float] = None) -> None:
        """``read_at``: when the models were read (monotonic)."""
        if step != SERVED and read_at is not None and clock.monotonic() - read_at > OLD_READ_S:
            step = KEPT
        MEANS_TOLD_TOTAL.labels(forecast=forecast, step=step).inc()
        now = int(clock.monotonic() // _SLICE_S)
        if not self._slices or self._slices[-1][0] != now:
            self._slices.append((now, {}))
        counts = self._slices[-1][1]
        counts[forecast, step] = counts.get((forecast, step), 0) + 1
        self._forget(now)

    def _forget(self, now: int) -> None:
        while self._slices and self._slices[0][0] <= now - WINDOW_S // _SLICE_S:
            self._slices.popleft()

    def last_hour(self) -> dict[str, dict[str, int]]:
        """The answers of the last hour by step, for each forecast that was told at least once."""
        self._forget(int(clock.monotonic() // _SLICE_S))
        out: dict[str, dict[str, int]] = {}
        for forecast in FORECASTS:
            counts = {step: sum(told.get((forecast, step), 0) for _, told in self._slices) for step in STEPS}
            if any(counts.values()):
                out[forecast] = counts
        return out

    def on_backup(self) -> list[str]:
        """The forecasts of which more than half of the answers of the last hour were not whole."""
        return [name for name, told in self.last_hour().items() if (total := sum(told.values())) >= FEWEST and 2 * told[FULL] < total]

    def clear(self) -> None:
        self._slices.clear()


means_told = MeansTold()


def step_of(told: int, asked: int) -> str:
    """The step of a mean of ``told`` models where ``asked`` were wanted; ``SERVED`` when none is told."""
    return SERVED if told == 0 else FULL if told >= asked else SHORT

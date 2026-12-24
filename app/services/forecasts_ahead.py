"""The runs of the two rain forecasts the next radar images need, read before they come (ADR 0115).

A run an hour of each model: **AROME-PI**, from the blocks the gateway already keeps for the rain map (nothing more is asked of Météo-France), and
**ICON-D2-RUC**, from the DWD. A run is read from ``READY_S`` after its hour on, whole or not at all, and asked again five minutes later when it is
not there. Both are read for the same hour: the trees were learned with the two models started together.

``at`` gives an image the latest run both models have; when there is none, the latest of AROME-PI alone, whose neighbour stays empty, as over the places
ICON-D2-RUC does not cover. A run too old for the three half hours to come serves nothing, and without AROME-PI nothing is worked out.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import NamedTuple, Optional

import numpy as np

from app import clock
from app.collectors.dwd_rain_forecast import DwdRainForecastCollector
from app.collectors.meteofrance_radar import MeteoFranceRadarCollector
from app.collectors.meteofrance_rain_nowcast import grid_from_gateway
from app.services.rain_forecasts import HALF_HOURS, MODELS, QUARTER_S, SOUTH, STEP_DEG, WEST, Forecast
from app.services.read_ahead import ReadAhead

RUN_EVERY_S = 3600
READY_S = 2400  # on 2026-12-24 ICON-D2-RUC was there after 33 minutes, AROME-PI on the gateway after 37
OLDEST_S = 9000  # at the image; the trees were learned with runs of 60 to 120 minutes
YOUNGEST_S = 1800  # the half hour before the image is in the run as well
BEHIND_S = 900  # an image can come this late
QUARTERS = (OLDEST_S + max(end for _, end in HALF_HOURS)) // QUARTER_S
FRENCH, GERMAN = MODELS


class Runs(NamedTuple):
    """What an image is told: the same hour of both models, or of the French one alone."""

    run: int
    french: Forecast
    german: Optional[Forecast]


def blocks_of_gateway(body: object, run: int, step: int) -> np.ndarray:
    """One quarter of an hour of AROME-PI (mm), first row in the south. ``ValueError`` when it is not on the blocks of ``rain_forecasts.py``."""
    if not isinstance(body, dict):
        raise ValueError("the gateway's grid is not an object")
    start, end = (datetime.fromtimestamp(t, tz=timezone.utc) for t in (run, run + step * QUARTER_S))
    grid = grid_from_gateway(body, start, end)
    corner = (grid.south, grid.west, grid.step_lat, grid.step_lon)
    if not np.allclose(corner, (SOUTH, WEST, STEP_DEG, STEP_DEG), atol=1e-6):
        raise ValueError(f"unexpected blocks of the gateway: {corner}")
    return np.asarray(grid.values[::-1] / 4, dtype=np.float32)  # that grid is an hourly rate, from the north


class ForecastsAhead(ReadAhead):
    what = "a run of a rain forecast"

    def __init__(self, gateway: MeteoFranceRadarCollector, german: DwdRainForecastCollector) -> None:
        super().__init__()
        self.gateway = gateway
        self.german = german
        self._kept: dict[tuple[str, int], Forecast] = {}

    def redact(self, text: str) -> str:
        return self.gateway.redact(self.german.redact(text))

    def at(self, image: int) -> Optional[Runs]:
        """The runs of an image, or ``None`` when AROME-PI is not there."""
        kept = dict(self._kept)  # asked from the thread of the calculation, while a run may come
        runs = sorted((run for model, run in kept if model == FRENCH and YOUNGEST_S <= image - run <= OLDEST_S), reverse=True)
        found = [Runs(run, kept[FRENCH, run], kept.get((GERMAN, run))) for run in runs]
        return next((runs for runs in found if runs.german is not None), found[0] if found else None)

    async def check(self) -> bool:
        now = clock.wall()
        newest = int((now - READY_S) // RUN_EVERY_S * RUN_EVERY_S)
        needed = [run for run in (newest, newest - RUN_EVERY_S) if now - run <= OLDEST_S]
        whole = [run for run in needed if self._has_both(run) and now - run >= YOUNGEST_S + BEHIND_S]
        oldest = max(whole, default=int(now) - OLDEST_S - BEHIND_S)  # nothing older than a run every image can use
        self._kept = {key: forecast for key, forecast in self._kept.items() if key[1] >= oldest}
        self._failed = {key: failed for key, failed in self._failed.items() if key in {(m, run) for m in MODELS for run in needed}}
        error: Optional[Exception] = None
        for run in needed:
            if self._has_both(run):
                break  # an older one would serve nobody
            for model in MODELS:
                if (model, run) in self._kept or not self.may_ask((model, run)):
                    continue
                sent = self.german.requests_total
                try:
                    self._kept[model, run] = await (self._french(run) if model == FRENCH else self.german.run(run, QUARTERS))
                except Exception as failure:  # one model does not wait for the other
                    # The gateway is ours: asked again every five minutes, whatever it answered.
                    self.note_failure((model, run), 1 if model == FRENCH else self.german.requests_total - sent, cheap=1)
                    error = error or failure  # the first one said: AROME-PI's, without which there is no calculation
                else:
                    return True
        if error is not None:
            raise error
        return False

    def _has_both(self, run: int) -> bool:
        return all((model, run) in self._kept for model in MODELS)

    async def _french(self, run: int) -> Forecast:
        quarters = []
        for step in range(1, QUARTERS + 1):
            body = await self.gateway.forecast_step(run, step)
            quarters.append(await clock.run_blocking(blocks_of_gateway, body, run, step))
        return Forecast(run, np.stack(quarters))

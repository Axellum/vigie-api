"""DWD ICON-D2-RUC: the rain of the next hours by quarters of an hour, for the learned rain in shadow (ADR 0115).

**What is read.** The DWD's open data server (no registration) holds the last day of the runs of ICON-D2-RUC, its rapid update model: one run an
hour, on cells of about 2 km over Germany and around. ``TOT_PREC`` is the rain since the start of the run, one GRIB2 file for each step of 15
minutes, 0.4 MB each. The files of a quarter of an hour and of the one before are subtracted, then brought to the blocks of the gateway
(``rain_forecasts.blocks_of_icon``).

**When.** On 2026-12-24 the files of the first four hours came 30 to 33 minutes after the start of the run; other days, up to 57.

**What it does not cover.** Over France the model stops at a line from 2 degrees west in the north to 0.4 in the south, and near 43.3 north:
Brittany, most of the Atlantic coast, the foot of the Pyrenees, the Mediterranean shore in part and Corsica are outside it, and stay empty.

**Licence.** CC BY 4.0 with a source note (https://www.dwd.de/EN/service/legal_notice/legal_notice.html).

A run is read whole or not at all: a file that is missing is not replaced.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

import httpx
import numpy as np

from app import clock
from app.collectors.base import BaseCollector, CollectorUnavailableError
from app.collectors.grib import DECODE_LOCK, split_messages
from app.services.rain_forecasts import QUARTER_S, Forecast, blocks_of_icon

URL = "https://opendata.dwd.de/weather/nwp/v1/m/icon-d2-ruc/p/TOT_PREC"
MAX_BYTES = 2_000_000  # without any compression, a file would be 1.2 MB
CELLS = 542_040
#: The grid of the model, as the DWD names it: with another one, the table of ``icon-d2-blocks.npz`` would point to other places.
GRID_UUID = "c6b12daa91ad64045b26c1b6452a2a20"
#: A total cannot go down from a step to the next (mm): a little is the rounding of the files, more is another file.
ROUNDING_MM = 0.05


def file_url(run: int, minutes: int) -> str:
    start = datetime.fromtimestamp(run, tz=timezone.utc)
    return f"{URL}/r/{start:%Y-%m-%dT%H}%3A{start:%M}/s/PT{minutes // 60:03d}H{minutes % 60:02d}M.grib2"


def decode_total(data: bytes, run: int, minutes: int) -> np.ndarray:
    """The rain (mm) of each cell from the start of the run to ``minutes`` later; ``NaN`` at the cells of the edge, which the model leaves
    empty. ``ValueError`` when the file is not the quantity, the grid, the run or the step asked for."""
    import eccodes  # imported only when a file is read

    (message,) = split_messages(data)
    start = datetime.fromtimestamp(run, tz=timezone.utc)
    expected: dict[str, Any] = {
        "centre": "edzw",
        "discipline": 0,
        "parameterCategory": 1,
        "parameterNumber": 52,  # total precipitation rate, added up: kg/m2, mm
        "typeOfStatisticalProcessing": 1,
        "uuidOfHGrid": GRID_UUID,
        "numberOfDataPoints": CELLS,
        "dataDate": int(f"{start:%Y%m%d}"),
        "dataTime": int(f"{start:%H%M}"),
        "forecastTime": 0,
        "indicatorOfUnitForTimeRange": 0,  # minutes
        "lengthOfTimeRange": minutes,
    }
    with DECODE_LOCK:
        handle = eccodes.codes_new_from_message(message)
        try:
            for key, value in expected.items():
                told = eccodes.codes_get(handle, key)
                if told != value:
                    raise ValueError(f"unexpected file of ICON-D2-RUC: {key} is {told}, not {value}")
            values = np.asarray(eccodes.codes_get_values(handle), dtype=np.float64)
            if eccodes.codes_get(handle, "bitmapPresent"):
                values = np.where(values == float(eccodes.codes_get(handle, "missingValue")), np.nan, values)
        finally:
            eccodes.codes_release(handle)
    return values


def quarter(data: bytes, run: int, minutes: int, before: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The total at ``minutes``, and the rain since the total ``before`` on the blocks, to 0.1 mm a cell as in the archive of the learning."""
    total = decode_total(data, run, minutes)
    rain = total - before
    if np.nanmin(rain) < -ROUNDING_MM:
        raise ValueError(f"the total of ICON-D2-RUC goes down before +{minutes} min")
    return total, blocks_of_icon(np.round(np.maximum(rain, 0.0), 1)).astype(np.float32)


class DwdRainForecastCollector(BaseCollector[Forecast]):
    """The first quarters of an hour of one run of ICON-D2-RUC, on the blocks of the gateway."""

    listed = False  # counted in the metrics, never in the public lists of the sources: nothing of it is served (ADR 0115)

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id="dwd_rain_forecast",
            name="DWD ICON-D2-RUC rain every 15 minutes, in shadow",
            domain="weather",
            ttl_seconds=3600,
            timeout_seconds=httpx.Timeout(30.0, connect=10.0),
            http_client=http_client,
        )

    async def run(self, run: int, quarters: int, after: int = 0) -> Forecast:
        """The run started at ``run``, up to its ``quarters``-th quarter of an hour; only what comes after the first ``after`` ones when they were read before. Another run is not
        an answer: ``CollectorUnavailableError``.

        Nothing is asked when a whole run does not fit in the budget: the requests of a read cut short would be lost."""
        quota = self.budget.status(clock.monotonic())
        if quota is not None and any(limit.budget - limit.used < quarters - after + bool(after) for limit in quota.limits):
            raise CollectorUnavailableError("a whole run of ICON-D2-RUC does not fit in what is left of the budget")
        fetched = await self.fetch_ex(force_refresh=True, run=run, quarters=quarters, after=after)
        if fetched.stale:
            raise CollectorUnavailableError(self.last_error or "the DWD's open data server did not answer")
        return fetched.value

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Forecast:
        run, after = int(kwargs["run"]), int(kwargs["after"])
        total, blocks = np.zeros(CELLS), []
        if after:  # what had fallen by then is asked again: only the blocks of a run are kept, not its cells
            minutes = after * QUARTER_S // 60
            total = await clock.run_blocking(decode_total, await self._file(client, run, minutes), run, minutes)
        for k in range(after + 1, kwargs["quarters"] + 1):  # one at a time: nothing waits for them
            minutes = k * QUARTER_S // 60
            total, rain = await clock.run_blocking(quarter, await self._file(client, run, minutes), run, minutes, total)
            blocks.append(rain)
        return Forecast(run + after * QUARTER_S, np.stack(blocks))

    async def _file(self, client: httpx.AsyncClient, run: int, minutes: int) -> bytes:
        response = await self._get_capped(client, file_url(run, minutes), max_bytes=MAX_BYTES)
        response.raise_for_status()
        return response.content

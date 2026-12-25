"""What the learned rain is told of two rain forecasts: the numbers added to the chances of ``rain_model.py`` (ADR 0115).

Two models, each worked out every hour with the radar in it, by steps of 15 minutes: **AROME-PI** of Météo-France, which the gateway already
keeps for the rain map, and **ICON-D2-RUC** of the Deutscher Wetterdienst (``app/collectors/dwd_rain_forecast.py``). The second does not see the
whole country: Brittany, most of the Atlantic coast, the foot of the Pyrenees, the Mediterranean shore in part and Corsica are outside it, one gauge
in five, and stay empty.

Both are brought to the same grid, the blocks of 0.04 degree of the gateway, then read around each gauge over the three half hours to come and the
half hour just past: a forecast that is right now is more to be trusted for later. The numbers, in the order the trees were learned with (``NAMES``):

1. the four chances of ``rain_model.py`` (``TARGETS``), as logits: they carry all that the radar, the air and the neighbouring gauges say;
2. the age of the run at the image, in minutes;
3. for each model and each half hour, the rain forecast (mm): its mean over 3, 10 and 30 km, and its highest block within 10 km.

This module works them out for the learning as well as for the server: a change in it calls for new trees. A forecast is not a measure: these
numbers only feed a calculation, they are never shown as an observation.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np

from app.services.rain_model import KM_PER_DEG, KM_PER_DEG_EAST, TARGETS

MODEL_FILE = Path(__file__).resolve().parents[1] / "data" / "rain-model-forecasts.npz"
ICON_FILE = MODEL_FILE.with_name("icon-d2-blocks.npz")
ANSWERS = ("0-30", "30-60", "60-90")  # what these trees answer: a forecast says nothing of the rain of now that the gauges do not say better

#: The blocks of the gateway: the centre of the first one (south-west), their step in degrees, how many rows (northward) and columns.
SOUTH, WEST, STEP_DEG, SHAPE = 41.015, -5.985, 0.04, (263, 413)
QUARTER_S = 900
#: Under this, a quarter of an hour of a block is dry (mm). The archives the trees were learned with are rounded to 0.1 mm, the runs read on the
#: server are not: without it, a drizzle the trees never saw would be everywhere.
DRIZZLE_MM = 0.05
HALF_HOURS = ((0, 1800), (1800, 3600), (3600, 5400), (-1800, 0))  # seconds from the image: the three to come, then the one just past
REACHES_KM = (3.0, 10.0, 30.0)
HIGHEST_WITHIN = 1  # the highest block is looked for within the second reach
MODELS = ("arome", "icon")
NAMES = (
    *(f"chance_{target}" for target in TARGETS),
    "age_min",
    *(f"{model}_{what}_{when}" for model in MODELS for when in (*ANSWERS, "past") for what in ("mean3", "mean10", "mean30", "highest10")),
)


@dataclass(frozen=True)
class Forecast:
    """One run of a model, on the blocks. ``quarters[k]`` is the rain (mm) from ``run + k`` to ``run + k + 1`` quarters of an hour, or hours when ``step_s`` says so."""

    run: int  # UTC seconds: the start of the first step
    quarters: np.ndarray  # (steps, *SHAPE); NaN where the model says nothing
    step_s: int = QUARTER_S

    def __post_init__(self) -> None:
        if self.quarters.ndim != 3 or self.quarters.shape[1:] != SHAPE:
            raise ValueError(f"unexpected blocks of a rain forecast: {self.quarters.shape}")

    def between(self, start: int, end: int) -> Optional[np.ndarray]:
        """The rain (mm) between two moments, the steps they cut taken in proportion; ``None`` when the run does not hold them all."""
        first, last = (start - self.run) / self.step_s, (end - self.run) / self.step_s
        if first < 0 or last > len(self.quarters):
            return None
        total = np.zeros(SHAPE)
        for k in range(int(first), int(np.ceil(last))):
            rain = self.quarters[k]
            total += (min(k + 1, last) - max(k, first)) * np.where(rain < DRIZZLE_MM, 0.0, rain)
        return total


class Around:
    """The blocks around each point, up to the widest of ``REACHES_KM``."""

    def __init__(self, lat: np.ndarray, lon: np.ndarray) -> None:
        reach = [int(REACHES_KM[-1] / (STEP_DEG * km) + 1.5) for km in (KM_PER_DEG, KM_PER_DEG_EAST)]
        rows, columns = (part.ravel() for part in np.mgrid[-reach[0] : reach[0] + 1, -reach[1] : reach[1] + 1])
        row = np.rint((lat - SOUTH) / STEP_DEG).astype(np.int64)[:, None] + rows
        column = np.rint((lon - WEST) / STEP_DEG).astype(np.int64)[:, None] + columns
        north = (SOUTH + row * STEP_DEG - lat[:, None]) * KM_PER_DEG
        east = (WEST + column * STEP_DEG - lon[:, None]) * KM_PER_DEG_EAST
        km = np.hypot(north, east)
        inside = (row >= 0) & (row < SHAPE[0]) & (column >= 0) & (column < SHAPE[1])
        self._block = np.where(inside, row * SHAPE[1] + column, SHAPE[0] * SHAPE[1])  # one block more, after the last, says nothing
        self._within = [km <= reach_km for reach_km in REACHES_KM]

    def read(self, blocks: np.ndarray) -> np.ndarray:
        """``(points, 4)``: the mean over each reach and the highest block; ``NaN`` where less than half of the blocks around say something."""
        values = np.append(blocks.ravel(), np.nan)[self._block]
        known = np.isfinite(values)
        values = np.where(known, values, 0.0)
        columns = []
        for within in self._within:
            count = (within & known).sum(axis=1)
            enough = 2 * count >= np.maximum(within.sum(axis=1), 1)
            columns.append(np.where(enough, (values * within).sum(axis=1) / np.maximum(count, 1), np.nan))
        highest = np.where(self._within[HIGHEST_WITHIN], values, 0.0).max(axis=1)
        columns.append(np.where(np.isfinite(columns[HIGHEST_WITHIN]), highest, np.nan))
        return np.stack(columns, axis=1)


def forecast_inputs(around: Around, forecast: Optional[Forecast], image: int, points: int) -> np.ndarray:
    """``(points, 16)`` for one model: the four numbers of each of ``HALF_HOURS``. Empty without the model."""
    columns = []
    for start, end in HALF_HOURS:
        rain = None if forecast is None else forecast.between(image + start, image + end)
        columns.append(np.full((points, len(REACHES_KM) + 1), np.nan) if rain is None else around.read(rain))
    return np.concatenate(columns, axis=1).astype(np.float32)


def inputs(chances: np.ndarray, age_s: float | np.ndarray, french: np.ndarray, german: np.ndarray) -> np.ndarray:
    """``(points, len(NAMES))``. ``chances``: what ``rain_model.probabilities`` says; ``french`` and ``german``: ``forecast_inputs`` of each model."""
    chances = np.clip(chances, 0.001, 0.999)
    age = np.broadcast_to(np.asarray(age_s, np.float64) / 60, len(chances))[:, None]
    return np.concatenate([np.log(chances / (1 - chances)), age, french, german], axis=1).astype(np.float32)


@lru_cache(maxsize=1)
def _cells_of_blocks(path: Path = ICON_FILE) -> np.ndarray:
    with np.load(path, allow_pickle=False) as z:
        return np.cumsum(z["steps"], axis=1, dtype=np.int64)  # written as steps from one block to the next, which take less room


def blocks_of_icon(cells: np.ndarray, path: Path = ICON_FILE) -> np.ndarray:
    """ICON-D2's own cells (triangles of about 2 km, in the order of the DWD's files) brought to the blocks: the mean of the three nearest;
    ``NaN`` outside the model (``app/data/icon-d2-blocks.md``)."""
    table = _cells_of_blocks(path)
    if cells.ndim != 1 or len(cells) <= table.max():
        raise ValueError(f"unexpected cells of ICON-D2: {cells.shape}")
    return np.where(table < 0, np.nan, cells[np.maximum(table, 0)]).mean(axis=0).reshape(SHAPE)

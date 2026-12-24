"""Rain at the ground now, and the chances of rain over the next 90 minutes, learned on the radar and the rain gauges: the calculation.

Nothing here is served to a client, and nothing here asks a provider (ADR 0113). ``app/services/rain_shadow.py`` feeds it and stores
what it says, to be compared later with what the gauges measured. A probability is a calculation, never a measure: it must not
replace a value of the radar nor of a station.

The inputs of a point, in the order the trees were learned with (``INPUTS`` columns; the data, the scores and the limits are in
``app/data/rain-model.md``):

1. the 52 numbers the gateway (vigie-meteo) works out from the radar images of the last 15 minutes: how much rain the radar sees where
   the rain that comes to the point is now, sharp and blurred, the motion of the showers, the hour and the day of the year;
2. the air at the ground: temperature (brought to the altitude of the point), humidity, distance to the dew point and wind of the
   nearest stations, and the altitude;
3. the rain the neighbouring gauges measured over the last 30 minutes: around the point, upstream of it, and against what the radar
   saw above the same gauges.

A station never informs its own point, so the score at a gauge holds for a place that has none.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

MODEL_FILE = Path(__file__).resolve().parents[1] / "data" / "rain-model.npz"
# ``now``: at least 0.2 mm from 18 minutes before the image to 12 minutes after it; the others: at least 0.2 mm in that half hour.
TARGETS = ("now", "0-30", "30-60", "60-90")
RADAR_INPUTS = 52
INPUTS = RADAR_INPUTS + 5 + 11
# Where the gateway puts, in its 52 numbers, the rain of the pixel at t, t-5, t-10 and t-15 min (mm/h) and the motion (cells of 0.01
# degree in 5 minutes, northward and eastward).
RAIN_COLUMNS, NORTH_COLUMN, EAST_COLUMN = (33, 39, 40, 41), 45, 46
SLOTS = 5  # the 6-minute rains of the last 30 minutes, newest first
MIN_GAUGES = 100  # with fewer neighbours nothing is worked out: the trees never saw a country without gauges

KM_PER_DEG = 111.2
KM_PER_DEG_EAST = KM_PER_DEG * float(np.cos(np.radians(46.5)))  # one value for the whole country, the one the trees were learned with
LAPSE_C_PER_M = 0.0065
WET_MM = 0.19  # 0.2 mm in 30 minutes, whatever the rounding


@dataclass(frozen=True)
class Points:
    """The places where the chances are worked out: the public gauges, by their number."""

    station: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    alt_m: np.ndarray  # NaN when unknown


@dataclass(frozen=True)
class Ground:
    """What the stations measured, one row a station; ``NaN`` is a value the station did not give."""

    station: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    alt_m: np.ndarray
    rain_mm: np.ndarray  # (SLOTS, stations): each 6 minutes, newest first
    temp_c: np.ndarray
    humidity_pct: np.ndarray
    wind_ms: np.ndarray


def _km(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    return np.stack([lat * KM_PER_DEG, lon * KM_PER_DEG_EAST], axis=1).astype(np.float64)


class Neighbours:
    """The ``count`` stations nearest to each point, up to ``reach_km``, weighted by the inverse of their distance.

    The station of the point itself is left out, and so is one less than 500 m away (often the same place under another number)."""

    def __init__(self, at: np.ndarray, number: np.ndarray, stations: np.ndarray, numbers: np.ndarray, count: int, reach_km: float) -> None:
        near = min(count + 3, len(stations))
        self.index = np.empty((len(at), near), np.int64)
        self.km = np.empty((len(at), near))
        for start in range(0, len(at), 256):  # by parts: the whole table of distances would take 40 MB
            part = slice(start, start + 256)
            squared = ((at[part, None, :] - stations[None, :, :]) ** 2).sum(axis=2)
            index = np.argpartition(squared, near - 1, axis=1)[:, :near]
            found = np.take_along_axis(squared, index, axis=1)
            order = np.argsort(found, axis=1)
            self.index[part] = np.take_along_axis(index, order, axis=1)
            self.km[part] = np.sqrt(np.take_along_axis(found, order, axis=1))
        left_out = (numbers[self.index] == number[:, None]) | (self.km > reach_km) | (self.km < 0.5)
        weight = np.where(left_out, 0.0, 1.0 / np.maximum(self.km, 2.0))
        self.weight = np.where(np.cumsum(weight > 0, axis=1) <= count, weight, 0.0)
        self.total = self.weight.sum(axis=1)

    def mean(self, values: np.ndarray) -> np.ndarray:
        """The weighted mean around each point, ``NaN`` where no station is near enough."""
        return np.where(self.total > 0, (values[self.index] * self.weight).sum(axis=1) / np.maximum(self.total, 1e-9), np.nan)


def _air(points: Points, at: np.ndarray, ground: Ground, where: np.ndarray) -> np.ndarray:
    def around(values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        known = np.isfinite(values) & np.isfinite(ground.alt_m)
        if not known.any():
            return np.full(len(at), np.nan), np.full(len(at), np.nan)
        near = Neighbours(at, points.station, where[known], ground.station[known], 3, 80.0)
        return near.mean(values[known]), near.mean(ground.alt_m[known])

    temp, their_alt = around(ground.temp_c)
    temp = temp + LAPSE_C_PER_M * (their_alt - points.alt_m)
    humidity, _ = around(ground.humidity_pct)
    wind, _ = around(ground.wind_ms)
    a, b = 17.62, 243.12  # Magnus
    g = np.log(np.clip(humidity, 1, 100) / 100) + a * temp / (b + temp)
    return np.stack([temp, humidity, temp - b * g / (a - g), wind, points.alt_m], axis=1)


def _rain_around(points: Points, at: np.ndarray, ground: Ground, where: np.ndarray, radar: np.ndarray, seen: np.ndarray) -> np.ndarray:
    last_30 = ground.rain_mm.sum(axis=0)  # NaN as soon as one of the five is missing
    known = np.isfinite(last_30)
    rain, number, place = last_30[known], ground.station[known], where[known]
    near = Neighbours(at, points.station, place, number, 5, 60.0)
    used = near.weight > 0
    around = [
        near.mean(rain),
        near.mean(ground.rain_mm[:2, known].sum(axis=0)),
        np.where(used, rain[near.index], 0).max(axis=1),
        np.where(used, rain[near.index] >= WET_MM, 0).sum(axis=1) / np.maximum(used.sum(axis=1), 1),
        np.where(used, near.km, 99).min(axis=1),
    ]
    # What the gauges around measured, against what the radar saw above the same gauges in the same half hour.
    above = dict(zip(points.station[seen].tolist(), (radar[seen][:, list(RAIN_COLUMNS)].mean(axis=1) / 2).tolist(), strict=True))
    saw = np.array([above.get(n, np.nan) for n in number.tolist()])
    both = np.isfinite(saw)
    if both.any():
        wide = Neighbours(at, points.station, place[both], number[both], 12, 80.0)
        measured, seen_above = wide.mean(rain[both]), wide.mean(saw[both])
    else:
        measured = seen_above = np.full(len(at), np.nan)
    around += [measured, seen_above, np.log((measured + 0.1) / (seen_above + 0.1))]
    for steps in (3, 9, 15):  # where the rain of the middle of each half hour is now
        upstream = _km(points.lat - 0.01 * radar[:, NORTH_COLUMN] * steps, points.lon - 0.01 * radar[:, EAST_COLUMN] * steps)
        around.append(Neighbours(upstream, points.station, place, number, 3, 40.0).mean(rain))
    return np.stack(around, axis=1)


def inputs(points: Points, radar: np.ndarray, seen: np.ndarray, ground: Ground) -> np.ndarray | None:
    """``(points, INPUTS)``, or ``None`` when fewer than ``MIN_GAUGES`` gauges gave their last five rains. ``seen``: the points whose whole path the radar covers."""
    if np.isfinite(ground.rain_mm.sum(axis=0)).sum() < MIN_GAUGES:
        return None
    at, where = _km(points.lat, points.lon), _km(ground.lat, ground.lon)
    parts = [radar, _air(points, at, ground, where), _rain_around(points, at, ground, where, radar, seen)]
    return np.concatenate(parts, axis=1).astype(np.float32)


@dataclass(frozen=True)
class Trees:
    """The trees of one question, end to end. A leaf points to itself."""

    roots: np.ndarray
    feature: np.ndarray
    threshold: np.ndarray
    missing_left: np.ndarray
    left: np.ndarray
    right: np.ndarray
    value: np.ndarray
    baseline: float
    depth: int

    def total(self, x: np.ndarray) -> np.ndarray:
        """What the leaves each row of ``x`` ends in add up to."""
        node = np.broadcast_to(self.roots, (len(x), len(self.roots))).copy()
        row = np.arange(len(x))[:, None]
        for _ in range(self.depth):
            value = x[row, self.feature[node]]
            goes_left = np.where(np.isnan(value), self.missing_left[node], value <= self.threshold[node])
            node = np.where(goes_left, self.left[node], self.right[node])
        return self.baseline + self.value[node].sum(axis=1, dtype=np.float64)

    def probability(self, x: np.ndarray) -> np.ndarray:
        return 1 / (1 + np.exp(-self.total(x)))


@lru_cache(maxsize=3)  # this one, the one told of the terrain and of the air above (rain_aloft.py) and the one told of forecasts (rain_forecasts.py)
def load_model(path: Path = MODEL_FILE, targets: tuple[str, ...] = TARGETS) -> dict[str, Trees]:
    with np.load(path, allow_pickle=False) as z:
        names = ("roots", "feature", "threshold", "missing_left", "left", "right", "value")
        return {
            target: Trees(*(z[f"{target}/{name}"] for name in names), baseline=float(z[f"{target}/baseline"]), depth=int(z[f"{target}/depth"]))
            for target in targets
        }


def probabilities(x: np.ndarray, model: Path = MODEL_FILE, targets: tuple[str, ...] = TARGETS) -> np.ndarray:
    """``(points, len(targets))``: the probability of each question the file answers, ``TARGETS`` for this one."""
    out = np.empty((len(x), len(targets)))
    for start in range(0, len(x), 512):  # by parts, to keep the tables of nodes small
        for j, trees in enumerate(load_model(model, targets).values()):
            out[start : start + 512, j] = trees.probability(x[start : start + 512])
    return out

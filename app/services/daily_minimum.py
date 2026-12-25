"""The lowest temperature of each of the next three days, learned on what four models forecast: the calculation (ADR 0116).

Nothing here is served to a client, and nothing here asks a provider: ``app/services/daily_minimum_shadow.py`` feeds it and stores what it
says, to be compared later with what the stations measured. The data, the scores and the limits are in ``app/data/daily-minimum.md``.

The day is the one of ``daily`` in ``GET /v1/point``: from midnight to midnight in Paris. What is worked out is the lowest temperature a station
measures in it, which can fall between two round hours. For each of the four models, brought to the height of the place, two numbers
(``QUANTITIES``): the highest and the lowest of the hourly temperatures. The place is told by five numbers (``PLACE``), never by its name nor its
position.

First a straight line on the four minima and the place, then small trees that correct it. **A model that is missing leaves the day empty**: the
line and the trees never saw a day without one of them.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

from app.services.rain_model import Trees

MODEL_FILE = Path(__file__).resolve().parents[1] / "data" / "daily-minimum.npz"
#: What Vigie serves in France first, then the three others, under the names Open-Meteo gives them.
FRENCH = "meteofrance_seamless"
WORLD = ("ecmwf_ifs", "ncep_gfs013", "dwd_icon_eu")
MODELS = (FRENCH, *WORLD)
VARIABLE, UNIT = "temperature_2m", "°C"
QUANTITIES = ("highest", "lowest")
WEATHER = tuple(f"{what}:{model}" for what in QUANTITIES for model in MODELS)
PLACE = ("height_km", "sea", "above_2km", "above_10km", "rough_10km")
NAMES = WEATHER + PLACE
DAYS_AHEAD = (1, 2, 3)
PARIS = ZoneInfo("Europe/Paris")


@dataclass(frozen=True)
class Places:
    """The places where the minimum is worked out: public stations none of the learning saw. ``told`` is what ``PLACE`` names."""

    station: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    alt_m: np.ndarray
    told: np.ndarray


@dataclass(frozen=True)
class DailyMinimum:
    line: np.ndarray  # one row a day ahead: the constant, the four minima, the place
    trees: tuple[Trees, ...]  # one set a day ahead
    places: Places


def tell(alt_m: np.ndarray, sea_km: np.ndarray, above_2km_m: np.ndarray, above_10km_m: np.ndarray, rough_10km_m: np.ndarray) -> np.ndarray:
    """What ``PLACE`` names: the height, the distance to the sea, how far above (or below) the ground around within 2 and 10 km, how uneven
    that ground is."""
    return np.stack([alt_m / 1000, np.log1p(sea_km), above_2km_m / 100, above_10km_m / 100, rough_10km_m / 100], axis=1).astype(np.float64)


@lru_cache(maxsize=1)
def load(path: Path = MODEL_FILE) -> DailyMinimum:
    with np.load(path, allow_pickle=False) as z:
        if tuple(z["names"].tolist()) != NAMES:
            raise ValueError(f"{path.name} was learned on other numbers than those of this version")
        parts = ("roots", "feature", "threshold", "missing_left", "left", "right", "value")
        trees = tuple(Trees(*(z[f"{ahead}/{part}"] for part in parts), baseline=0.0, depth=int(z[f"{ahead}/depth"])) for ahead in DAYS_AHEAD)
        alt_m = z["alt_m"].astype(np.float64)
        told = tell(alt_m, z["sea_km"], z["above_2km_m"], z["above_10km_m"], z["rough_10km_m"])
        return DailyMinimum(z["line"], trees, Places(z["station"], z["lat"], z["lon"], alt_m, told))


def day_of(epoch: float, ahead: int) -> tuple[int, int]:
    """The two midnights, in Paris, of the day ``ahead`` days after the one of ``epoch`` (UTC seconds): 23, 24 or 25 hours."""
    day = datetime.fromtimestamp(epoch, PARIS).date() + timedelta(days=ahead)
    first, last = (datetime(d.year, d.month, d.day, tzinfo=PARIS) for d in (day, day + timedelta(days=1)))
    return int(first.timestamp()), int(last.timestamp())


def hours_of(answer: Any, places: int, names: Sequence[str], unit: str = UNIT) -> tuple[np.ndarray, np.ndarray]:
    """An answer of Open-Meteo for a list of places: its hours (UTC seconds) and the values ``(names, places, hours)``, ``NaN`` where it says
    nothing. ``ValueError`` when the answer is not what was asked."""
    items = answer if isinstance(answer, list) else [answer]
    if len(items) != places or not all(isinstance(item, Mapping) and isinstance(item.get("hourly"), Mapping) for item in items):
        raise ValueError(f"not the hours of {places} places")
    times = items[0]["hourly"].get("time")
    if not isinstance(times, list) or not times or any(item["hourly"].get("time") != times for item in items):
        raise ValueError("the places do not have the same hours")
    at = np.array(times, np.int64)
    if (np.diff(at) != 3600).any():
        raise ValueError("an hour is missing")
    table = np.empty((len(names), places, len(times)))
    for i, name in enumerate(names):
        for j, item in enumerate(items):
            if (item.get("hourly_units") or {}).get(name) != unit:
                raise ValueError(f"{name} is not in {unit}")
            values = item["hourly"].get(name)
            if not isinstance(values, list) or len(values) != len(times):
                raise ValueError(f"{name} does not have a value an hour")
            table[i, j] = np.array(values, np.float64)  # None becomes NaN
    return at, table


def quantities(at: np.ndarray, temperature: np.ndarray, first: int, last: int) -> np.ndarray:
    """``(2, places)``, in the order of ``QUANTITIES``, from the temperature ``(places, hours)`` at the hours ``at``, between two midnights. One hour
    without a value, and the day is ``NaN``."""
    here = (at >= first) & (at < last)
    if here.sum() != (last - first) // 3600:
        return np.full((len(QUANTITIES), len(temperature)), np.nan)
    return np.round(np.stack([temperature[:, here].max(axis=1), temperature[:, here].min(axis=1)]), 2)


def inputs(by_model: Sequence[np.ndarray], places: Places) -> np.ndarray:
    """``(places, len(NAMES))``, from the ``quantities`` of each model of ``MODELS``."""
    weather = np.stack(by_model, axis=1).reshape(len(WEATHER), -1)
    return np.concatenate([weather.T, places.told], axis=1)


def minima(x: np.ndarray, ahead: int, model: DailyMinimum) -> tuple[np.ndarray, np.ndarray]:
    """The lowest temperature of the day ``ahead`` at each row of ``inputs``: by the line alone, then corrected by the trees. ``NaN`` where a
    number is missing."""
    k = DAYS_AHEAD.index(ahead)
    line = np.full(len(x), np.nan)
    corrected = line.copy()
    whole = np.isfinite(x).all(axis=1)
    if whole.any():
        told = x[whole, NAMES.index(f"lowest:{FRENCH}") :]  # the four minima, then the place
        line[whole] = model.line[k, 0] + told @ model.line[k, 1:]
        corrected[whole] = line[whole] + model.trees[k].total(x[whole])
    return line, corrected

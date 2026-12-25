"""The temperature of the next 24 hours corrected by the recent error of the forecast at the stations around: the calculation (ADR 0126).

Nothing here is served to a client, and nothing here asks a provider: ``app/services/near_stations_shadow.py`` feeds it and stores what it says. The
data, the scores and the limits are in ``app/data/near-stations.md``.

The error of a station at an hour is what it measured minus what was forecast, at its height. A place gets the weighted mean of the errors of its neighbours:
a station counts for less as it is farther, higher or lower, or not as near the sea. Five numbers tell these errors (``SIGNALS``), and a straight line for
each hour ahead makes the correction of them. It was learned on other stations, and is not learned again here.

**The measure of the place itself is never used**, even when the place is a station.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

RECIPE_FILE = Path(__file__).resolve().parents[1] / "data" / "near-stations.npz"
#: The error at the last hour, over the last 3 hours, over the last 24, at the same hour of the day before, at that hour over two weeks.
SIGNALS = ("last", "three_hours", "day", "same_hour", "two_weeks")
HOURS_AHEAD = 24
DAYS_BACK = 14
HOURS_BACK = 24 * DAYS_BACK
#: Hours needed around the place for the mean of 3 hours and of a day; days a station needs for its mean over two weeks at an hour of the day.
OF_THREE_HOURS, OF_A_DAY, OF_TWO_WEEKS = 2, 18, 8

NEIGHBOURS = 10
FARTHEST_KM = 150.0
EARTH_KM = 6371.0

#: A measure that is set aside. None was, of the 3.9 million on which the recipe was learned and scored: the largest error was under 15 °C, and no thermometer
#: gave the same tenth 11 hours in a row.
COLDEST_C, WARMEST_C = -45.0, 50.0
LARGEST_ERROR_C = 15.0
FROZEN_HOURS = 12


@dataclass(frozen=True)
class Recipe:
    """The stations that are read, those among them where the correction is judged, and the line of each hour ahead."""

    station: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    alt_m: np.ndarray
    sea_km: np.ndarray
    judged: np.ndarray  # rows of the stations where it is judged: nobody's neighbours
    kind: np.ndarray  # of each judged station: ``coast``, ``mountain`` or ``plain``
    coefficients: np.ndarray  # (HOURS_AHEAD, the five numbers and the constant)
    neighbour: np.ndarray  # (judged, NEIGHBOURS), rows of the stations
    weight: np.ndarray  # of each, 0 where there is no neighbour


def neighbours_of(
    place: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray], stations: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray], allowed: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """The ``NEIGHBOURS`` stations that count most for each place, and what each counts for: 0 where fewer are within ``FARTHEST_KM``. A place and a station are
    told by their latitudes, longitudes, heights (m) and distances to the sea (km). ``allowed`` ``(places, stations)``: a station that is the place itself is not."""

    def on_the_globe(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
        north, east = np.radians(lat), np.radians(lon)
        return EARTH_KM * np.stack([np.cos(north) * np.cos(east), np.cos(north) * np.sin(east), np.sin(north)], axis=1)

    here, there = on_the_globe(*place[:2]), on_the_globe(*stations[:2])
    sea_there = np.exp(-stations[3] / 10)
    row = np.zeros((len(here), NEIGHBOURS), np.int64)
    weight = np.zeros((len(here), NEIGHBOURS))
    for i in range(len(here)):
        km = np.linalg.norm(there - here[i], axis=1)
        counts = np.exp(-km / 50) * np.exp(-np.abs(stations[2] - place[2][i]) / 300) + 1e-9
        counts *= np.exp(-np.abs(sea_there - np.exp(-place[3][i] / 10)) / 0.3)
        near = np.flatnonzero(allowed[i] & (km < FARTHEST_KM))
        first = near[np.argsort(-counts[near])[:NEIGHBOURS]]
        row[i, : len(first)], weight[i, : len(first)] = first, counts[first]
    return row, weight


@lru_cache(maxsize=1)
def load(path: Path = RECIPE_FILE) -> Recipe:
    with np.load(path, allow_pickle=False) as z:
        if tuple(z["names"].tolist()) != (*SIGNALS, "constant") or z["coefficients"].shape != (HOURS_AHEAD, len(SIGNALS) + 1):
            raise ValueError(f"{path.name} was learned on other numbers than those of this version")
        told = (z["lat"], z["lon"], z["alt_m"].astype(np.float64), z["sea_km"])
        judged = np.flatnonzero(z["judged"])
        allowed = np.broadcast_to(~z["judged"], (len(judged), len(z["station"])))
        row, weight = neighbours_of(tuple(column[judged] for column in told), told, allowed)  # type: ignore[arg-type]
        return Recipe(z["station"], *told, judged, z["kind"][judged], z["coefficients"], row, weight)


def errors_of(measured: np.ndarray, forecast: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """``(stations, hours)``: measured minus forecast, consecutive hours, ``NaN`` where one of the two is missing or the measure is set aside; and which measures
    were set aside."""
    with np.errstate(invalid="ignore"):
        wrong = (measured < COLDEST_C) | (measured > WARMEST_C) | (np.abs(measured - forecast) > LARGEST_ERROR_C)
    tenths = np.where(np.isfinite(measured), np.rint(np.nan_to_num(measured) * 10), np.nan)
    run = np.where(np.isfinite(tenths), 1, 0)
    for hour in range(1, run.shape[1]):
        run[:, hour] = np.where(tenths[:, hour] == tenths[:, hour - 1], run[:, hour - 1] + 1, run[:, hour])
    for hour in range(run.shape[1] - 2, -1, -1):  # a whole run is told by its length, from its first hour on
        run[:, hour] = np.where(tenths[:, hour] == tenths[:, hour + 1], run[:, hour + 1], run[:, hour])
    aside = wrong | (run >= FROZEN_HOURS)
    return np.where(aside, np.nan, measured - forecast), aside


def _mean(errors: np.ndarray, at_least: int) -> np.ndarray:
    known = np.isfinite(errors)
    count = known.sum(axis=-1)
    return np.where(count >= at_least, np.where(known, errors, 0.0).sum(axis=-1) / np.maximum(count, 1), np.nan)


def around(told: np.ndarray, neighbour: np.ndarray, weight: np.ndarray) -> np.ndarray:
    """``(places, hours)``: the weighted mean of what the neighbours say in ``told`` ``(stations, hours)``, at each hour over those that say something."""
    theirs = told[neighbour]  # (places, neighbours, hours)
    share = np.where(np.isfinite(theirs), weight[:, :, None], 0.0)
    total = share.sum(axis=1)
    return np.where(total > 0, (share * np.nan_to_num(theirs)).sum(axis=1) / np.where(total > 0, total, 1.0), np.nan)


def signals_of(errors: np.ndarray, neighbour: np.ndarray, weight: np.ndarray) -> np.ndarray:
    """``(places, HOURS_AHEAD, SIGNALS)`` from the errors ``(stations, HOURS_BACK)`` of the last two weeks, the last column being the last hour measured.

    The errors of the last day are those around the place, hour by hour, and their means over 3 and 24 hours come after: so were they learned."""
    if errors.shape[1] != HOURS_BACK:
        raise ValueError(f"{HOURS_BACK} hours are needed, not {errors.shape[1]}")

    def every_hour(value: np.ndarray) -> np.ndarray:
        return np.repeat(value[:, None], HOURS_AHEAD, axis=1)

    by_day = errors.reshape(len(errors), DAYS_BACK, 24)
    last_day = around(errors[:, -24:], neighbour, weight)
    return np.stack(
        [
            every_hour(last_day[:, -1]),
            every_hour(_mean(last_day[:, -3:], OF_THREE_HOURS)),
            every_hour(_mean(last_day, OF_A_DAY)),
            last_day,  # 1 hour ahead has the same hour of the day as 23 hours ago
            around(_mean(by_day.transpose(0, 2, 1), OF_TWO_WEEKS), neighbour, weight),
        ],
        axis=-1,
    )


def corrected(forecast: np.ndarray, signals: np.ndarray, coefficients: np.ndarray) -> np.ndarray:
    """``(places, HOURS_AHEAD)``: the forecast plus the correction. ``NaN`` where one of the numbers is missing: no correction is made of a part of them."""
    return forecast + (signals * coefficients[None, :, :-1]).sum(axis=-1) + coefficients[None, :, -1]

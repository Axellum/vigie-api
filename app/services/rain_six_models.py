"""The chance of rain of the next five days, learned on what six models forecast: the calculation (ADR 0122).

Nothing here is served to a client, and nothing here asks a server: ``app/services/rain_six_shadow.py`` feeds it and stores what it says, to be
compared later with what the rain gauges measured. The data, the scores and the limits are in ``app/data/rain-six-models.md``.

For each three hours (UTC) of a day ahead, a straight line turned into a chance (a logistic regression), one for 0.2 mm or more and one for 1 mm or
more. It is fed with the rain of each model in those three hours, in the three before and the three after, with how much they agree, with what they
said a day earlier, with the hour and the height of the place. Neither the day of the year nor the position is one of its numbers.

**It was learned with holes**: a model that is missing is a number of its own, and its rain is taken as the mean of the others. The chance is left empty
only where every model is missing.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np

from app.services import daily_minimum as dm

MODEL_FILE = Path(__file__).resolve().parents[1] / "data" / "rain-six-models.npz"
AIFS, GEM = "ecmwf_aifs025_single", "gem_global"
#: What Open-Meteo calls the six, in the order of the learning.
SOURCES = (dm.FRENCH, "dwd_icon_eu", "ecmwf_ifs", "ncep_gfs013", AIFS, GEM)
#: The models of Météo-France end early in the fourth day, ICON-EU with it.
SOURCES_OF = {1: SOURCES, 2: SOURCES, 3: SOURCES, 4: SOURCES[1:], 5: SOURCES[2:]}
DAYS_AHEAD = tuple(SOURCES_OF)
THRESHOLDS_MM = (0.2, 1.0)
#: What the models agree on is counted from these amounts, a hundredth under each for the rounding.
AGREE_MM = (0.2, 1.0, 5.0)
STEP_H = 3
STEPS = 24 // STEP_H
#: The steps the calculation reads, from the midnight (UTC) of the turn: today, the five days, and the step after them.
STEPS_READ = STEPS * (1 + DAYS_AHEAD[-1]) + 1


def names_of(ahead: int) -> tuple[str, ...]:
    """What the numbers of a day ahead are, in order. The model file says them too: another order is refused."""
    sources = SOURCES_OF[ahead]
    names = [f"{when}:{source}" for when in ("rain", "before", "after") for source in sources] + [f"missing:{source}" for source in sources]
    names += [f"agree:{limit:g}" for limit in AGREE_MM] + ["mean", "median", "highest", "spread"]
    if ahead < DAYS_AHEAD[-1]:  # the day before, the fifth day was the sixth: not read
        names += ["day_before:mean", "day_before:agree:0.2", "day_before:agree:1"]
    return (*names, "hour_sin", "hour_cos", "height_km")


@lru_cache(maxsize=1)
def load(path: Path = MODEL_FILE) -> Mapping[int, np.ndarray]:
    """For each day ahead, ``(len(THRESHOLDS_MM), 1 + numbers)``: the constant, then the weight of each number."""
    with np.load(path, allow_pickle=False) as z:
        if tuple(z["thresholds_mm"].tolist()) != THRESHOLDS_MM or any(tuple(z[f"{ahead}/names"].tolist()) != names_of(ahead) for ahead in DAYS_AHEAD):
            raise ValueError(f"{path.name} was learned on other numbers than those of this version")
        return {ahead: z[f"{ahead}/weights"].astype(np.float64) for ahead in DAYS_AHEAD}


@dataclass(frozen=True)
class Step:
    """Three hours at some places, as each model tells them: ``(models, places)``, ``NaN`` where a model is missing."""

    rain: np.ndarray
    before: np.ndarray
    after: np.ndarray
    day_before: Optional[np.ndarray]  # the same three hours, as forecast a day earlier
    hour: int  # the one they start at, UTC


def _root(amount: np.ndarray) -> np.ndarray:
    return np.sqrt(np.clip(amount, 0, None))


def inputs(step: Step, alt_m: np.ndarray) -> np.ndarray:
    """``(places, numbers)``, in the order of ``names_of``. A row is ``NaN`` where every model is missing."""
    here = np.isfinite(step.rain)
    count = np.where(here.any(axis=0), here.sum(axis=0), np.nan)

    def mean(values: np.ndarray) -> np.ndarray:
        return np.where(here, values, 0).sum(axis=0) / count

    def or_the_step(values: np.ndarray) -> np.ndarray:  # as in the learning: what is not known beside it is taken as the step itself
        return np.where(np.isfinite(values), values, step.rain)

    amounts = [_root(np.where(here, values, mean(values))) for values in (step.rain, or_the_step(step.before), or_the_step(step.after))]
    middle = mean(step.rain)
    ordered = np.sort(np.where(here, step.rain, np.inf), axis=0)
    last = np.maximum(here.sum(axis=0), 1) - 1
    low, high, top = (np.take_along_axis(ordered, at[None], axis=0)[0] for at in (last // 2, (last + 1) // 2, last))
    rows = [*np.concatenate(amounts), *(~here).astype(np.float64)]
    rows += [((step.rain >= limit - 0.01) & here).sum(axis=0) / count for limit in AGREE_MM]
    rows += [_root(middle), _root((low + high) / 2), _root(top), np.sqrt(mean((step.rain - middle) ** 2))]
    if step.day_before is not None:
        earlier = or_the_step(step.day_before)
        rows += [_root(mean(earlier)), *(((earlier >= limit) & here).sum(axis=0) / count for limit in (0.19, 0.99))]
    turn = 2 * np.pi * step.hour / 24
    rows += [np.full(len(alt_m), np.sin(turn)), np.full(len(alt_m), np.cos(turn)), alt_m / 1000]
    return np.stack(rows, axis=1)


def chances(x: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """``(len(THRESHOLDS_MM), places)``: the chance, from 0 to 1, of each amount or more. ``NaN`` where a number is missing."""
    return 1 / (1 + np.exp(-(weights[:, :1] + weights[:, 1:] @ x.T)))


def chances_of_days(rain: np.ndarray, day_before: np.ndarray, alt_m: np.ndarray, model: Mapping[int, np.ndarray]) -> np.ndarray:
    """``(len(THRESHOLDS_MM), days, places, STEPS)``, from the rain ``(len(SOURCES), places, STEPS_READ or more)`` as forecast now and a day earlier."""
    out = np.full((len(THRESHOLDS_MM), len(DAYS_AHEAD), rain.shape[1], STEPS), np.nan)
    for k, ahead in enumerate(DAYS_AHEAD):
        rows = [SOURCES.index(source) for source in SOURCES_OF[ahead]]
        for step in range(STEPS):
            at = STEPS * ahead + step
            now = rain[rows]
            earlier = day_before[rows, :, at] if ahead < DAYS_AHEAD[-1] else None
            x = inputs(Step(now[..., at], now[..., at - 1], now[..., at + 1], earlier, STEP_H * step), alt_m)
            out[:, k, :, step] = chances(x, model[ahead])
    return out

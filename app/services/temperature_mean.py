"""The temperature of the next five days as the mean of several models: the calculation (ADR 0124).

Nothing here is served to a client, and nothing here asks a provider: ``app/services/temperature_mean_shadow.py`` feeds it and stores what it says.

**Nothing is learned**: a mean, where each model counts for one. It counts for less in two cases only, so that the curve has no step where a model stops:

- near the end of what it says, or near a hole in it: its weight goes down to nothing over ``SEAM_FADE_HOURS`` hours (``near_the_end``);
- from one turn to the next, when what it says gets old: its weight goes down with the age, and comes back at the same pace (``weights_of``).

Fewer than ``AT_LEAST`` models at an hour, and that hour has no mean.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from typing import Optional

import numpy as np

from app.collectors.weather import SEAM_FADE_HOURS
from app.services.daily_minimum import FRENCH

ENV_MODELS = "VIGIE_TEMPERATURE_MEAN_MODELS"
BRITISH = "ukmo_global_deterministic_10km"
#: The seven of the tournament of 2026-12-25, which read four of them under names that chain finer models (ADR 0124). The names are Open-Meteo's:
#: Météo-France, ECMWF, the American, ICON, ECMWF's AIFS, the Canadian, the British.
MODELS = (FRENCH, "ecmwf_ifs", "ncep_gfs013", "dwd_icon_eu", "ecmwf_aifs025_single", "gem_global", BRITISH)
#: Asked of the vigie-meteo gateway, whose Open-Meteo is only ever asked for models by their name. Next to the world's models, the British one would be
#: served to the United Kingdom and Ireland by ``best_match``, which puts it before ECMWF.
AT_THE_GATEWAY = frozenset({FRENCH, BRITISH})
#: More than half of the seven, and as many as the instance copied the temperature of when this was written.
AT_LEAST = 4
#: The Canadian model has two runs a day: twelve hours is not old for it.
FULL_WEIGHT_H, NO_WEIGHT_H = 12, 30


def models_of(env: Optional[Mapping[str, str]] = None) -> tuple[str, ...]:
    """The models of the mean: ``MODELS``, or those the instance's owner names. ``ValueError`` when the setting cannot be followed."""
    told = (os.environ if env is None else env).get(ENV_MODELS, "").strip()
    if not told:
        return MODELS
    models = tuple(name.strip() for name in told.split(","))
    if not all(re.fullmatch(r"[a-z][a-z0-9_]*", name) for name in models) or len(set(models)) != len(models):
        raise ValueError(f"{ENV_MODELS} is not a list of different names of models, separated by commas")
    if len(models) < AT_LEAST:
        raise ValueError(f"{ENV_MODELS} names {len(models)} models, and the mean needs {AT_LEAST}")
    return models


def near_the_end(known: np.ndarray) -> np.ndarray:
    """What each hour counts for, from 0 to 1, by its distance to the nearest hour without a value: 0 there, then a share more each hour, 1 from
    ``SEAM_FADE_HOURS`` hours on. ``known`` ends with the hours, all of them consecutive; what is before the first and after the last is not looked at."""
    share = np.where(known, 1.0, 0.0)
    for hours in range(1, SEAM_FADE_HOURS):
        near = np.zeros(known.shape, bool)
        near[..., hours:] |= ~known[..., :-hours]
        near[..., :-hours] |= ~known[..., hours:]
        share = np.where(near, np.minimum(share, hours / SEAM_FADE_HOURS), share)
    return share


def weights_of(age_h: np.ndarray, before: Optional[np.ndarray] = None, hours_since: int = 0) -> np.ndarray:
    """What each model counts for at a turn, from the age of what it says (hours, below 0 when it says nothing): 1 up to ``FULL_WEIGHT_H``, nothing from
    ``NO_WEIGHT_H`` on, in a straight line between the two. ``before`` is what it counted for ``hours_since`` hours ago: it goes back up no faster than it
    comes down."""
    pace = 1 / (NO_WEIGHT_H - FULL_WEIGHT_H)
    target = np.where(age_h < 0, 0.0, np.clip((NO_WEIGHT_H - age_h) * pace, 0.0, 1.0))
    weight = target if before is None else np.minimum(target, before + hours_since * pace)
    return np.where(np.isclose(weight, 1, atol=1e-4), 1.0, weight)  # thirds stored and added up again make one, to the last decimal


def mean_of(temperature: np.ndarray, weights: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The mean and how many models are in it, ``(places, hours)`` both, from ``temperature`` ``(models, places, hours)``, already at the height of each
    place, and what each model counts for. ``NaN`` where fewer than ``AT_LEAST`` count."""
    share = weights[:, None, None] * near_the_end(np.isfinite(temperature))
    count = (share > 0).sum(axis=0)
    enough = count >= AT_LEAST
    total = (share * np.nan_to_num(temperature)).sum(axis=0)
    mean = np.full(count.shape, np.nan)
    mean[enough] = total[enough] / share.sum(axis=0)[enough]
    return mean, count

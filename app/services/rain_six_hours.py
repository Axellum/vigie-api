"""The chances of rain from 90 minutes to 6 hours ahead, learned on three rain forecasts and on what the radar and the gauges say now (ADR 0118).

``rain_model.py`` stops at 90 minutes, where the showers the radar sees stop telling much. Further, nearly everything comes from the forecasts: the two of
``rain_forecasts.py``, **AROME-PI** and **ICON-D2-RUC** by steps of 15 minutes, and **AROME** hour by hour (``hourly_ahead.py``), which goes on where AROME-PI
stops, 6 hours after the start of its run. One question a window of ``WINDOWS``: at least 0.2 mm in the gauge between its two ends?

The numbers of a window, in the order its trees were learned with:

1. the hour and the day of the year (four numbers), the altitude, the age of the run of the first two models (minutes);
2. for each of the three models, the rain (mm) it gives in the window: its mean over 3, 10 and 30 km, and its highest block within 10 km; then its mean over 10 km in the
   window before (the first window has only the first two models there: the half hour that ends at 90 minutes) and in the window after, as a rain forecast at the wrong hour
   is often the neighbour of the right one;
3. what the first two models give in the 90 minutes to come and the half hour just past (``rain_forecasts.forecast_inputs``);
4. the other inputs of ``rain_model.py`` and its four chances, as logits. The last window was learned without these: there they no longer helped.

This module serves the learning as well as the server: a change in it calls for new trees. Nothing here asks a provider, and nothing here is served:
``rain_shadow.py`` feeds it and stores what it says. Data, scores and limits: ``app/data/rain-model-six-hours.md``.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Optional

import numpy as np

from app.services import rain_model
from app.services.rain_forecasts import REACHES_KM, Around, Forecast

MODEL_FILE = Path(__file__).resolve().parents[1] / "data" / "rain-model-six-hours.npz"
WINDOWS = ((5400, 7200), (7200, 10800), (10800, 14400), (14400, 18000), (18000, 21600))  # seconds from the image
ANSWERS = ("90-120", "120-180", "180-240", "240-300", "300-360")  # the same, in minutes: the names of the questions in the file of the trees
READ = (*WINDOWS, (21600, 25200))  # one more, to know what comes after the last window
HORIZON_S = READ[-1][1]
MODELS = ("arome", "icon", "hourly")

CLOCK = (47, 48, 49, 50)  # where ``rain_model.inputs`` has the hour and the day of the year
ALTITUDE = rain_model.RADAR_INPUTS + 4
MEAN_3, MEAN_10 = 0, 1  # in what ``Around.read`` gives
LAST_HALF_HOUR = 2 * (len(REACHES_KM) + 1) + MEAN_10  # the mean over 10 km from 60 to 90 minutes, in ``rain_forecasts.forecast_inputs``


def read(around: Around, forecast: Optional[Forecast], image: int, points: int) -> np.ndarray:
    """``(points, len(READ), 4)`` for one model: empty without it, and in the windows its run does not hold whole."""
    out = np.full((points, len(READ), len(REACHES_KM) + 1), np.nan, np.float32)
    for k, (start, end) in enumerate(READ):
        rain = None if forecast is None else forecast.between(image + start, image + end)
        if rain is not None:
            out[:, k] = around.read(rain)
    return out


def inputs(x: np.ndarray, chances: np.ndarray, age_s: float | np.ndarray, near: Sequence[np.ndarray], ahead: np.ndarray, window: int) -> np.ndarray:
    """The numbers of one window. ``x``: ``rain_model.inputs``; ``chances``: what it says of them; ``near``: ``rain_forecasts.forecast_inputs`` of AROME-PI, then of
    ICON-D2-RUC; ``ahead``: ``(points, MODELS, READ, 4)``, ``read`` of each of the three."""
    points = len(x)
    chances = np.clip(chances, 0.001, 0.999)
    before = np.stack([model[:, LAST_HALF_HOUR] for model in near], axis=1) if window == 0 else ahead[:, :, window - 1, MEAN_10]
    parts = [
        x[:, CLOCK],
        x[:, [ALTITUDE]],
        np.broadcast_to(np.asarray(age_s, np.float64) / 60, points)[:, None],
        ahead[:, :, window].reshape(points, -1),
        before,
        ahead[:, :, window + 1, MEAN_10],
        *near,
        np.delete(x, [*CLOCK, ALTITUDE], axis=1),
        np.log(chances / (1 - chances)),
    ]
    return np.concatenate(parts, axis=1).astype(np.float32)


def probabilities(x: np.ndarray, chances: np.ndarray, age_s: float | np.ndarray, near: Sequence[np.ndarray], ahead: np.ndarray) -> np.ndarray:
    """``(points, len(WINDOWS))``: the chance of at least 0.2 mm in each window."""
    trees = rain_model.load_model(MODEL_FILE, ANSWERS)
    return np.stack([trees[answer].probability(inputs(x, chances, age_s, near, ahead, k)) for k, answer in enumerate(ANSWERS)], axis=1)


def forecast_shown(ahead: np.ndarray) -> np.ndarray:
    """``(points, len(WINDOWS))``: the rain (mm, mean over 3 km) of Météo-France's forecast, AROME-PI as far as it goes and AROME after it: what the chances are to be
    compared with."""
    first, after = (ahead[:, MODELS.index(model), : len(WINDOWS), MEAN_3] for model in ("arome", "hourly"))
    return np.where(np.isfinite(first), first, after)

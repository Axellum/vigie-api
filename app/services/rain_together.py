"""The learned rain told at once of the three additions that each helped alone (ADR 0117): two steps, one file of trees.

1. The four chances of ``rain_model.py`` are worked out again, by trees told besides of the terrain and of the air above (``rain_aloft.py``) and of
   whether the showers on their way grow or fade: ``CHANGES`` numbers the gateway (vigie-meteo) works out from its images of now and of 10 minutes ago.
2. Those chances, and not the ones of ``rain_model.py``, are then corrected with what two models forecast (``rain_forecasts.py``).

Each question of the first step was learned with six of the ``CHANGES`` numbers, those of the way to its half hour; its trees read no other. Nothing
here asks a provider, and nothing here is served: ``rain_shadow.py`` feeds it and stores what it says. Data, scores and limits: ``app/data/rain-model-together.md``.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from app.services import rain_forecasts, rain_model

MODEL_FILE = Path(__file__).resolve().parents[1] / "data" / "rain-model-together.npz"
#: At the gauge, then where the rain of the middle of each half hour to come is now: the change in 10 minutes of the rain blurred over 2 and 5.5 km, and
#: of the highest within 5 km. Their order is a contract with the gateway.
CHANGES = 12
FIRST = tuple(f"first/{target}" for target in rain_model.TARGETS)
SECOND = tuple(f"second/{answer}" for answer in rain_forecasts.ANSWERS)


def chances(x: np.ndarray, above: np.ndarray, change: np.ndarray) -> np.ndarray:
    """``(points, 4)``: the first step. ``x``: ``rain_model.inputs``; ``above``: ``rain_aloft.inputs``."""
    return rain_model.probabilities(np.concatenate([x, above, change], axis=1).astype(np.float32), MODEL_FILE, FIRST)


def corrected(first: np.ndarray, age_s: float | np.ndarray, french: np.ndarray, german: np.ndarray) -> np.ndarray:
    """``(points, 3)``: the second step, for ``rain_forecasts.ANSWERS``. ``french`` and ``german``: ``rain_forecasts.forecast_inputs`` of each model."""
    return rain_model.probabilities(rain_forecasts.inputs(first, age_s, french, german), MODEL_FILE, SECOND)

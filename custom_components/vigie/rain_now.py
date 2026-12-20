"""The weather code of now as the API sets it from the radar (``weather_code_now`` of its ``app/services/rain_now.py``, ADR 0082 and
0100 of the API), for the rain of now read between two reads of ``/v1/point``: ``/v1/rain/soon`` carries no weather code.

Rain now (``wet_now`` from the radar) turns a code without precipitation into rain (slight, moderate or heavy, as snow below 0.5 deg
C), at the rate measured on the place, else at the rate of the forecast's step of now (the API says it rains there when that step is
wet and the radar measures a shower within 5 km); no rain now and no rain measured within 1 km turn a code of rain into an overcast
sky. Nothing of Home Assistant is imported here: the API's own tests load this
file and check that it gives the API's codes (``tests/test_home_assistant_contract.py``).
"""

from __future__ import annotations

import math
from typing import Any

RAIN_CODES = frozenset({61, 63, 65, 80, 81, 82})
PRECIPITATION_CODES = frozenset({*range(51, 68), *range(71, 78), *range(80, 87), 95, 96, 99})
CLOUDY_CODE = 3
SNOW_BELOW_C = 0.5
AT_POINT_MM_H = 0.1  # rain measured on the place: this class in its pixel (`radar_wet_at_mm_h` of the API)
NEAR_MM_H = 0.5  # ... or this class within 1 km (`radar_wet_near_mm_h`)
STEP_S = 300


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def forecast_step_now(place: dict[str, Any], now_s: float | None) -> float | None:
    """The rate (mm/h) of the 5-minute step of ``place`` (`start_utc`, `rate_5m_mm_h`) that holds ``now_s``; ``None`` when none."""
    start, rates = _number(place.get("start_utc")), place.get("rate_5m_mm_h")
    if start is None or now_s is None or not isinstance(rates, list) or now_s < start:
        return None
    i = int((now_s - start) // STEP_S)
    return _number(rates[i]) if i < len(rates) else None


def weather_code_of_now(
    current: dict[str, Any], place: dict[str, Any], now_s: float | None = None
) -> tuple[int | None, int | None]:
    """The weather code of now and the model's when the radar changed it (``weather_code`` and ``model_weather_code`` of
    `current`), from the rain of now of ``place`` (a place of ``/v1/rain/soon``, or the `rain_nowcast` of ``/v1/point``) read at
    ``now_s`` (`generated_utc` of the answer: the step of now of the forecast). The model's code is the one the read of
    ``/v1/point`` kept: ``model_weather_code`` when the radar had changed it then, else ``weather_code``. Without a radar reading
    (`wet_now_source` other than `radar`) the model's code."""
    held = _number(current.get("model_weather_code"))
    if held is None:
        held = _number(current.get("weather_code"))
    model = None if held is None else int(held)
    if model is None or place.get("wet_now_source") != "radar":
        return model, None
    near = _number(place.get("radar_near_mm_h"))
    wet = place.get("wet_now") is True
    code = model
    if wet and model not in PRECIPITATION_CODES:
        at = _number(place.get("radar_mm_h")) or 0.0
        if at >= AT_POINT_MM_H or (near or 0.0) >= NEAR_MM_H:  # measured on the place
            rate = at if at > 0 else near or 0.0
        else:  # the forecast's step of now, with a shower measured close by
            rate = forecast_step_now(place, now_s) or 0.0
        level = 0 if rate < 2.5 else 1 if rate < 7.6 else 2
        temp = _number(current.get("temp_c"))
        code = (71, 73, 75)[level] if temp is not None and temp < SNOW_BELOW_C else (61, 63, 65)[level]
    elif not wet and near is not None and near <= 0 and model in RAIN_CODES:
        code = CLOUDY_CODE
    return code, (model if code != model else None)

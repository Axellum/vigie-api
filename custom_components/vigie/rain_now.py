"""The weather code of now as the API sets it from the radar (``weather_code_now`` of its ``app/services/rain_now.py``, ADR 0082 of
the API), for the rain of now read between two reads of ``/v1/point``: ``/v1/rain/soon`` carries no weather code.

Rain measured turns a code without precipitation into rain (slight, moderate or heavy, as snow below 0.5 deg C); no rain measured
within 1 km turns a code of rain into an overcast sky. Nothing of Home Assistant is imported here: the API's own tests load this
file and check that it gives the API's codes (``tests/test_home_assistant_contract.py``).
"""

from __future__ import annotations

import math
from typing import Any

RAIN_CODES = frozenset({61, 63, 65, 80, 81, 82})
PRECIPITATION_CODES = frozenset({*range(51, 68), *range(71, 78), *range(80, 87), 95, 96, 99})
CLOUDY_CODE = 3
SNOW_BELOW_C = 0.5


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def weather_code_of_now(current: dict[str, Any], place: dict[str, Any]) -> tuple[int | None, int | None]:
    """The weather code of now and the model's when the radar changed it (``weather_code`` and ``model_weather_code`` of
    `current`), from the rain of now of ``place`` (a place of ``/v1/rain/soon``, or the `rain_nowcast` of ``/v1/point``). The model's
    code is the one the read of ``/v1/point`` kept: ``model_weather_code`` when the radar had changed it then, else ``weather_code``.
    Without a radar reading (`wet_now_source` other than `radar`) the model's code."""
    held = _number(current.get("model_weather_code"))
    if held is None:
        held = _number(current.get("weather_code"))
    model = None if held is None else int(held)
    if model is None or place.get("wet_now_source") != "radar":
        return model, None
    near = _number(place.get("radar_near_mm_h"))
    code = model
    if place.get("wet_now") is True and model not in PRECIPITATION_CODES:
        at = _number(place.get("radar_mm_h")) or 0.0
        rate = at if at > 0 else near or 0.0
        level = 0 if rate < 2.5 else 1 if rate < 7.6 else 2
        temp = _number(current.get("temp_c"))
        code = (71, 73, 75)[level] if temp is not None and temp < SNOW_BELOW_C else (61, 63, 65)[level]
    elif near is not None and near <= 0 and model in RAIN_CODES:
        code = CLOUDY_CODE
    return code, (model if code != model else None)

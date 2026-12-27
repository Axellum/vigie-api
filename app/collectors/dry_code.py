"""No rain drawn on a dry hour: the weather code of an hour follows its amount of rain (ADR 0127, amended on 2026-12-27).

The code and the amount of an hour come side by side from the source and do not always agree: "light drizzle" (51) beside 0.0 mm. Every
client draws the icon from the code and writes "dry" from the amount, so that one line said both. The amount decides, as in ADR 0125: under
0.1 mm, the least a gauge tells, a code of drizzle or rain becomes that of the clouds. Snow, freezing rain and thunder keep theirs: a trace
of them matters, and the amount says little of it.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Optional

from app.collectors.base import optional_float

RAIN_CODES = frozenset({51, 53, 55, 61, 63, 65, 80, 81, 82})
SEEN_MM = 0.1
#: From this cover on the sky is overcast.
OVERCAST_PCT = 80


def sky_code(cover_pct: float) -> int:
    """The WMO code of a sky by its cloud cover, at the limits of Open-Meteo, which the codes that are served already follow."""
    return 0 if cover_pct < 20 else 1 if cover_pct < 50 else 2 if cover_pct < OVERCAST_PCT else 3


def code_of(code: Optional[int], mm: Optional[float], cloud_pct: Optional[float]) -> Optional[int]:
    """``code``, or that of the clouds at the end of the hour (overcast when they are unknown) when it tells rain in an hour known dry."""
    if code not in RAIN_CODES or mm is None or mm >= SEEN_MM:
        return code
    return 3 if cloud_pct is None else sky_code(cloud_pct)


def codes_of_block(hourly: dict[str, Any], dry: Sequence[bool] = ()) -> list[Any]:
    """The ``weather_code`` of an Open-Meteo ``hourly`` block, each row through ``code_of``: its code and its amount are those of the
    hour that ENDS at its time, and the clouds of a dry code are the ones of that end too. ``dry``: the rows known dry without an amount."""
    codes = hourly.get("weather_code") or []
    rain, clouds = hourly.get("precipitation") or [], hourly.get("cloud_cover") or []
    out: list[Any] = []
    for i, value in enumerate(codes):
        code = optional_float(value)
        mm = optional_float(rain[i]) if i < len(rain) else None
        if mm is not None and mm < -0.5:  # ``ROUNDING`` of weather.py: it cannot be true, the amount is unknown
            mm = None
        if mm is None and i < len(dry) and dry[i]:
            mm = 0.0
        cloud = optional_float(clouds[i]) if i < len(clouds) else None
        out.append(value if code is None else code_of(int(code), mm, cloud))
    return out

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
from app.collectors.meteofrance_overseas import weather_code

RAIN_CODES = frozenset({51, 53, 55, 61, 63, 65, 80, 81, 82})
SEEN_MM = 0.1


def code_of(code: Optional[int], mm: Optional[float], cloud_pct: Optional[float]) -> Optional[int]:
    """``code``, or that of the clouds (overcast when they are unknown) when it tells rain in an hour known dry."""
    if code not in RAIN_CODES or mm is None or mm >= SEEN_MM:
        return code
    clouds = weather_code(0.0, cloud_pct)
    return 3 if clouds is None else clouds


def codes_of_block(hourly: dict[str, Any], dry: Sequence[bool] = ()) -> list[Any]:
    """The ``weather_code`` of an Open-Meteo ``hourly`` block, each row through ``code_of``. A code and an amount are those of the hour
    that ENDS at the time of the row, the clouds those of its start: the row before. ``dry``: the rows known dry without an amount."""
    codes = hourly.get("weather_code") or []
    rain, clouds = hourly.get("precipitation") or [], hourly.get("cloud_cover") or []
    out: list[Any] = []
    for i, value in enumerate(codes):
        code = optional_float(value)
        mm = optional_float(rain[i]) if i < len(rain) else None
        if mm is None and i < len(dry) and dry[i]:
            mm = 0.0
        cloud = optional_float(clouds[i - 1]) if 0 < i <= len(clouds) else None
        out.append(value if code is None else code_of(int(code), mm, cloud))
    return out

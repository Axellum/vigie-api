"""Today against the normals of the month: the gap of the day's forecast maximum to the normal maximum, and a record beaten.

The same judgement as the pill of the Meridien screen (its ADR-0029), so that the screens fed by Vigie say the same thing: a heat
record beaten (forecast maximum above the record of the month) or a cold record beaten (forecast minimum below it), only for a
station that still measures; otherwise the gap of the forecast maximum to the normal maximum of the month, "near the normal" under
1 °C. Météo-France's climate sheets give the normals and records of a MONTH (1991-2020), never of a day.

Nothing rather than a wrong answer: no gap when the normals are not available (outside France and its overseas territories), when
they are not of the month of the forecast day, or when a value is missing or past ±60 °C. A missing value is unknown, never 0.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# Under this many degrees from the normal maximum the day is "near the normal" (a rule of the screens, not of Météo-France).
NEAR_NORMAL_C = 1.0
_PLAUSIBLE_C = 60.0

VERDICTS = ("heat_record", "cold_record", "above_normal", "below_normal", "near_normal")


@dataclass(frozen=True, slots=True)
class NormalGap:
    """``gap_c``: forecast maximum minus normal maximum, rounded to a tenth (``None`` when it cannot be told)."""

    gap_c: float | None
    attributes: dict[str, Any]


def _celsius(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if -_PLAUSIBLE_C <= value <= _PLAUSIBLE_C else None


def _value(block: Any, key: str) -> dict[str, Any] | None:
    item = block.get(key) if isinstance(block, dict) else None
    return item if isinstance(item, dict) else None


def _month_of(day: dict[str, Any]) -> int | None:
    date = day.get("date")
    if not isinstance(date, str) or len(date) < 7 or not date[5:7].isdigit():
        return None
    return int(date[5:7])


def _tenth(value: float | None) -> float | None:
    return round(value, 1) if value is not None else None


def normal_gap(point: Any, normals: Any) -> NormalGap | None:
    """The gap and its attributes, or ``None`` when the normals are not there (outside their coverage, or not read yet)."""
    if not isinstance(normals, dict) or normals.get("status") != "available":
        return None
    daily = point.get("daily") if isinstance(point, dict) else None
    day = daily[0] if isinstance(daily, list) and daily and isinstance(daily[0], dict) else {}
    month = normals.get("month")
    # The normals are read twice a day: the day the month changes, the answer kept may still be of the month before.
    same_month = isinstance(month, int) and not isinstance(month, bool) and _month_of(day) == month

    station_raw = normals.get("station")
    station: dict[str, Any] = station_raw if isinstance(station_raw, dict) else {}
    active = station.get("active") is not False
    nmax = _celsius((_value(normals.get("normals"), "tmax_mean_c") or {}).get("value"))
    nmin = _celsius((_value(normals.get("normals"), "tmin_mean_c") or {}).get("value"))
    hot = _value(normals.get("records"), "tmax_c") or {}
    cold = _value(normals.get("records"), "tmin_c") or {}
    hot_c, cold_c = _celsius(hot.get("value")), _celsius(cold.get("value"))
    rain = _value(normals.get("records"), "rain_day_mm") or {}
    dmax = _celsius(day.get("tmax")) if same_month else None
    dmin = _celsius(day.get("tmin")) if same_month else None

    exact = dmax - nmax if dmax is not None and nmax is not None else None
    min_gap = dmin - nmin if dmin is not None and nmin is not None else None
    gaps = [g for g in (exact, min_gap) if g is not None]
    # Judged on the tenth that is shown: 16.4 - 15.4 is 0.99999... in floating point, and the screen says "+1.0".
    gap = _tenth(exact)

    verdict: str | None = None
    if active and dmax is not None and hot_c is not None and dmax > hot_c:
        verdict = "heat_record"
    elif active and dmin is not None and cold_c is not None and dmin < cold_c:
        verdict = "cold_record"
    elif gap is not None:
        verdict = "near_normal" if abs(gap) < NEAR_NORMAL_C else "above_normal" if gap > 0 else "below_normal"

    return NormalGap(
        gap_c=gap,
        attributes={
            "verdict": verdict,
            "month": month if isinstance(month, int) and not isinstance(month, bool) else None,
            "forecast_max_c": dmax,
            "forecast_min_c": dmin,
            "normal_max_c": nmax,
            "normal_min_c": nmin,
            "min_gap_c": _tenth(min_gap),
            # The mean of the two gaps, the rule of the Normal? page of the card ("milder" / "cooler" past 1 °C).
            "mean_gap_c": _tenth(sum(gaps) / len(gaps)) if gaps else None,
            "heat_record_c": hot_c,
            "heat_record_date": hot.get("date") if isinstance(hot.get("date"), str) else None,
            "cold_record_c": cold_c,
            "cold_record_date": cold.get("date") if isinstance(cold.get("date"), str) else None,
            # The rain of the day against the record of rain in one day of the month (the Normal? pages of the card and the Tab5).
            "forecast_rain_mm": _rain(day.get("rain_mm")) if same_month else None,
            "rain_record_mm": _rain(rain.get("value")),
            "rain_record_date": rain.get("date") if isinstance(rain.get("date"), str) else None,
            "station": station.get("name") if isinstance(station.get("name"), str) else None,
            "station_distance_km": _number(station.get("distance_km")),
            "station_altitude_m": _number(station.get("altitude_m")),
            "station_active": active,
            "sheet_edited": station.get("sheet_edited") if isinstance(station.get("sheet_edited"), str) else None,
        },
    )


def _rain(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if 0 <= value <= 2000 else None


def _number(value: Any) -> float | int | None:
    return value if isinstance(value, int | float) and not isinstance(value, bool) else None

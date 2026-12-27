"""No rain drawn on a dry hour, nor on a dry day (ADR 0127, amended on 2026-12-27)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Optional

import pytest

from app.collectors.dry_code import code_of
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import CurrentWeather, HourlyWeatherPoint, RainNowcast
from app.services.aggregator import _with_rain_in_progress

DAY = "2026-12-27"
TIMES = [(datetime.fromisoformat(DAY) + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(25)]


@pytest.mark.parametrize(
    ("code", "mm", "cloud", "expected"),
    [
        (51, 0.0, 100, 3),  # seen on 2026-12-27: drizzle drawn beside "dry"
        (51, 0.09, 78, 2),
        (51, 0.0, 49, 1),
        (61, 0.0, 10, 0),
        (80, 0.0, None, 3),
        (51, 0.1, 100, 51),
        (55, 0.85, 100, 55),
        (51, None, 100, 51),  # an unknown amount is not a dry hour
        (71, 0.0, 100, 71),  # snow, freezing rain and thunder keep theirs
        (56, 0.0, 100, 56),
        (66, 0.0, 100, 66),
        (95, 0.0, 100, 95),
        (45, 0.0, 100, 45),
        (0, 0.0, 0, 0),
        (None, 0.0, 100, None),
    ],
)
def test_the_amount_decides_whether_an_hour_is_told_wet(code: Optional[int], mm: Optional[float], cloud: Optional[int], expected: Optional[int]) -> None:
    assert code_of(code, mm, cloud) == expected


def payload(hour: int, mm: Optional[float], total: Optional[float], code: int = 51) -> dict[str, Any]:
    """Drizzle in the hour that starts at ``hour``: Open-Meteo writes its code and its amount at the time it ends."""
    hourly: dict[str, Any] = {
        "time": TIMES,
        "weather_code": [code if i == hour + 1 else 1 for i in range(25)],
        "cloud_cover": [60 if i == hour + 1 else 100 for i in range(25)],  # a dry code tells the clouds of the end of the hour
    }
    if mm is not None:
        hourly["precipitation"] = [mm if i == hour + 1 else 0.0 for i in range(25)]
    return {"utc_offset_seconds": 3600, "daily": {"time": [DAY], "precipitation_sum": [total]}, "hourly": hourly}


@pytest.mark.parametrize(("mm", "hour_code"), [(0.0, 2), (0.05, 2), (0.1, 51)])
def test_an_hour_served_has_one_story(mm: float, hour_code: int) -> None:
    points = OpenMeteoCollector.parse_hourly(payload(14, mm, mm))["hourly_all"]
    assert (points[14].weather_code, points[14].precipitation_mm) == (hour_code, mm)
    assert points[13].weather_code == points[15].weather_code == 1


@pytest.mark.parametrize(
    ("mm", "total", "code", "expected"),
    [
        (0.05, 0.0, 51, 2),  # the day of Lesquin: drizzle drawn, "dry", 7 hours of sun
        (0.2, 0.2, 51, 51),
        (None, 0.0, 51, 2),  # the hours come without their rain: the total of the day tells they are dry
        (None, 0.2, 51, 51),
        (None, None, 51, 51),
        (-5.0, -5.0, 51, 51),  # cannot be true: unknown
        (0.0, 0.0, 71, 71),
    ],
)
def test_a_dry_day_draws_no_rain(mm: Optional[float], total: Optional[float], code: int, expected: int) -> None:
    [day] = OpenMeteoCollector.parse_daily(payload(14, mm, total, code))["daily_10d"]
    assert day.code == expected


@pytest.mark.parametrize(("total", "expected"), [(0.0, 3), (0.2, 51), (None, 51)])
def test_a_dry_day_whose_daytime_is_not_all_known(total: Optional[float], expected: int) -> None:
    answer = {"daily": {"time": [DAY], "precipitation_sum": [total], "weather_code": [51]}, "hourly": {}}
    assert OpenMeteoCollector.parse_daily(answer)["daily_10d"][0].code == expected


@pytest.mark.parametrize(
    ("wet", "now_code", "hour_code", "expected"),
    [(True, 61, 3, 61), (True, 61, 55, 55), (False, 61, 3, 3), (None, 61, 3, 3), (True, 3, 2, 2), (True, None, 2, 2), (True, 61, None, None)],
)
def test_the_hour_in_progress_is_rainy_when_it_rains_now(wet: Optional[bool], now_code: Optional[int], hour_code: Optional[int], expected: Optional[int]) -> None:
    hours = [HourlyWeatherPoint(time_utc=7200 * 500 + 3600 * i, weather_code=hour_code, precipitation_mm=0.0) for i in range(3)]
    bundle = {"hourly_all": hours}
    out = _with_rain_in_progress(bundle, CurrentWeather(weather_code=now_code), RainNowcast(wet_now=wet), hours[1].time_utc + 2400)
    assert [h.weather_code for h in out["hourly_all"]] == [hour_code, expected, hour_code]
    assert [h.weather_code for h in hours] == [hour_code] * 3  # the caches keep theirs

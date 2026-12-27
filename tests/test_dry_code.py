"""No rain drawn on a dry hour, nor on a dry day (ADR 0127, amended on 2026-12-27)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import pytest

from app.collectors.dry_code import code_of, daytime_of_block, told_dry, with_dry_days
from app.collectors.meteofrance_overseas import OverseasHour, OverseasRaw, merge_overseas_bundle
from app.collectors.named_models import with_named_daily
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import CurrentWeather, DailyForecast, HourlyWeatherPoint, RainNowcast
from app.services.aggregator import _with_rain_in_progress

DAY = "2026-12-27"
#: The cases shared with the website, the Android app and the card, which read the word there (``e2e/fixtures/rain-word.json`` of vigie-web).
CASES = json.loads((Path(__file__).parent / "fixtures" / "rain-word.json").read_text(encoding="utf-8"))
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


@pytest.mark.parametrize(
    ("code", "mm", "chance", "expected"),
    [
        (51, 0.4, 49, 2),
        (61, 0.4, None, 2),
        (51, 0.4, 50, 51),  # one chance in two: the clients do not say it dry
        (51, 0.5, 10, 51),
        (51, None, 10, 51),
        (71, 0.4, 10, 71),
        (95, 0.0, 0, 95),
    ],
)
def test_a_day_said_dry_draws_no_rain(code: int, mm: Optional[float], chance: Optional[int], expected: int) -> None:
    day = told_dry(DailyForecast(date=DAY, code=code, rain_mm=mm, rain_probability_pct=chance), [1, 51, 2, None, 1])
    assert with_dry_days({"daily_10d": [day]})["daily_10d"][0].code == expected
    assert day.code == code  # the caches keep theirs
    assert "_code_if_dry" not in day.model_dump()
    bare = DailyForecast(date=DAY, code=code, rain_mm=mm, rain_probability_pct=chance)
    assert with_dry_days({"daily_10d": [bare]})["daily_10d"][0].code == (3 if expected == 2 else expected)


@pytest.mark.parametrize(("codes", "expected"), [([1, 56, 61], 56), ([3, 66, 80], 66), ([71, 80, 2], 71), ([45, 51], 45), ([61, 61], 3)])
def test_freezing_rain_and_snow_stay_under_a_rain_said_more_severe(codes: list[int], expected: int) -> None:
    day = told_dry(DailyForecast(date=DAY, code=max(codes), rain_mm=0.4, rain_probability_pct=40), codes)
    assert with_dry_days({"daily_10d": [day]})["daily_10d"][0].code == expected


def test_the_daytime_of_a_block_is_read_by_the_start_of_the_hours() -> None:
    codes = [99] * 9 + [1, 2] + [None] * 9 + [51] + [99] * 4  # 0:00 to 24:00, each the hour that ends there: 8:00 to 20:00 is 9 to 20
    assert daytime_of_block(TIMES, codes) == {DAY: [1, 2, 51]}


@pytest.mark.parametrize("case", CASES["hours"], ids=lambda case: case["name"])
def test_an_hour_of_the_shared_cases_is_served_with_its_sky(case: dict[str, Any]) -> None:
    hour = HourlyWeatherPoint(time_utc=0, weather_code=code_of(case["sourceCode"], case["mm"], 100))
    current = CurrentWeather(temp_c=8.0, weather_code=case.get("currentCode", 3))
    rain = RainNowcast(mm_per_step=[], rain_expected_60m=case["radarWet"], wet_now=case["radarWet"])
    served = _with_rain_in_progress({"hourly_all": [hour]}, current, rain, 60.0)["hourly_all"][0].weather_code
    assert served == case["servedCode"]
    if case["word"] in ("dry", "chance"):
        assert served < 51
    if case["word"] in ("amount", "raining"):
        assert served >= 51


@pytest.mark.parametrize("case", CASES["days"], ids=lambda case: case["name"])
def test_a_day_of_the_shared_cases_is_served_with_its_sky(case: dict[str, Any]) -> None:
    day = DailyForecast(date=DAY, code=case["sourceCode"], rain_mm=case["mm"], rain_probability_pct=case["chancePct"])
    served = with_dry_days({"daily_10d": [day]})["daily_10d"][0].code
    assert served == case["servedCode"]
    if case["word"] == "dry":
        assert served < 51


def _days(day: str, code_at: dict[int, int], other: int) -> dict[str, Any]:
    """A day of 0.3 mm and 30 % by Open-Meteo, its hours drawn ``other`` but those of ``code_at``."""
    first = datetime.fromisoformat(day)
    return OpenMeteoCollector.parse_daily(
        {
            "utc_offset_seconds": 0,
            "daily": {"time": [day], "precipitation_sum": [0.3], "precipitation_probability_max": [30], "temperature_2m_min": [1], "temperature_2m_max": [9]},
            "hourly": {
                "time": [(first + timedelta(hours=i + 1)).strftime("%Y-%m-%dT%H:%M") for i in range(24)],
                "weather_code": [code_at.get(i, other) for i in range(24)],
            },
        }
    )


def test_overseas_a_day_taken_from_open_meteo_keeps_the_sky_of_its_whole_day() -> None:
    """In the evening the model has only the end of today, clear here, and no day of it: the day and its sky are both Open-Meteo's."""
    now = datetime(2026, 12, 27, 22, tzinfo=timezone.utc)
    hours = tuple(OverseasHour(int((now + timedelta(hours=i)).timestamp()), 27.0, 80, 10, 20, 90, 1015, 5.0, 0.0) for i in range(30))
    bundle = merge_overseas_bundle(OverseasRaw(0, -14400, hours), _days("2026-12-27", {15: 51}, 3), now.timestamp())
    assert bundle is not None and [day.code for day in with_dry_days(bundle)["daily_10d"]][0] == 3


def test_a_day_of_a_model_asked_by_name_has_the_sky_of_that_model() -> None:
    bundle = with_named_daily(_days(DAY, {15: 51}, 45), _days(DAY, {15: 51}, 1))
    assert with_dry_days(bundle)["daily_10d"][0].code == 1

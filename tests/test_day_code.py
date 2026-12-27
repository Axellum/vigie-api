"""The weather code of a day is the most severe of its daytime, 8:00 to 20:00 local time (ADR 0127)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import pytest

from app.collectors.day_code import daytime_codes
from app.collectors.meteofrance_overseas import OverseasHour, OverseasRaw, daily_forecasts
from app.collectors.weather import MetNorwayCollector, OpenMeteoCollector
from tests.helpers import SimClock

DAY = "2026-10-20"


def labels(days: int = 1, first: int = 0) -> list[str]:
    """The times Open-Meteo writes: each one ENDS its hour for the weather code."""
    start = datetime.fromisoformat(DAY)
    return [(start + timedelta(hours=first + i)).strftime("%Y-%m-%dT%H:%M") for i in range(24 * days - first)]


def codes_with(worst: int, hour: int, days: int = 1) -> list[Optional[int]]:
    """``worst`` in the hour that starts at ``hour``, code 2 elsewhere."""
    return [worst if i == hour + 1 else 2 for i in range(24 * days)]


@pytest.mark.parametrize(
    ("hour", "expected"),
    [(3, 2), (7, 2), (8, 63), (13, 63), (19, 63), (20, 2), (22, 2)],
)
def test_only_the_daytime_counts(hour: int, expected: int) -> None:
    assert daytime_codes(labels(), codes_with(63, hour)) == {DAY: expected}


def test_a_day_without_one_of_its_daytime_hours_is_left_out() -> None:
    codes = codes_with(2, 0, days=2)
    codes[24 + 15] = None
    assert daytime_codes(labels(2), codes) == {DAY: 2}
    assert daytime_codes(labels(first=10), codes_with(2, 0)[10:]) == {}
    assert daytime_codes(["", None, *labels()], [95, 95, *codes_with(2, 0)]) == {DAY: 2}


def answer(hourly: Any, **daily: Any) -> dict[str, Any]:
    return {"utc_offset_seconds": 7200, "daily": {"time": [DAY], "precipitation_sum": [6.0], **daily}, "hourly": hourly}


def test_the_day_keeps_the_rain_of_its_night_in_its_total() -> None:
    [day] = OpenMeteoCollector.parse_daily(answer({"time": labels(), "weather_code": codes_with(63, 3)}, weather_code=[63]))["daily_10d"]
    assert (day.code, day.rain_mm) == (2, 6.0)


@pytest.mark.parametrize("hourly", [None, [], {}, {"time": labels()}, {"time": labels(first=12), "weather_code": [2] * 12}])
def test_a_daytime_not_all_known_takes_the_code_of_the_source_else_none(hourly: Any) -> None:
    [with_code] = OpenMeteoCollector.parse_daily(answer(hourly, weather_code=[63]))["daily_10d"]
    [without] = OpenMeteoCollector.parse_daily(answer(hourly))["daily_10d"]
    assert (with_code.code, without.code) == (63, None)


def test_the_clouds_kept_are_the_48_hours_from_the_one_in_progress(sim_clock: SimClock) -> None:
    now = int(sim_clock.time())
    first = now // 86400 * 86400
    times = [datetime.fromtimestamp(first + 3600 * i, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M") for i in range(14 * 24)]
    clouds = OpenMeteoCollector.parse_hourly_clouds({"utc_offset_seconds": 0, "hourly": {"time": times, "cloud_cover": [50] * len(times)}})
    assert [t for t, _ in clouds] == [now // 3600 * 3600 + 3600 * i for i in range(48)]


def overseas(wet_hour: int) -> OverseasRaw:
    offset = -4 * 3600
    midnight = int(datetime(2026, 11, 28, tzinfo=timezone.utc).timestamp()) - offset
    # the step that ends the hour ``h`` is one hour after its start; the first one, at midnight, opens the day
    steps = tuple(
        OverseasHour(midnight + (h + 1) * 3600, 28.0, 70.0, 10.0, 20.0, 90.0, 1013.0, 40.0, 3.0 if h == wet_hour else 0.0) for h in range(-1, 24)
    )
    return OverseasRaw(midnight, offset, steps)


@pytest.mark.parametrize(("hour", "rainy"), [(7, False), (8, True), (19, True), (20, False)])
def test_the_daytime_of_the_overseas_territories(hour: int, rainy: bool) -> None:
    [day] = daily_forecasts(overseas(hour))
    assert day.rain_mm == 3.0 and (day.code == 63) is rainy


def met_norway(*steps: tuple[str, int, str]) -> dict[str, Any]:
    """Steps of MET Norway: (time, length in hours, symbol)."""
    series = [
        {"time": time, "data": {"instant": {"details": {"air_temperature": 10.0}}, f"next_{hours}_hours": {"summary": {"symbol_code": symbol}}}}
        for time, hours, symbol in steps
    ]
    return {"properties": {"timeseries": series}}


def code_of(payload: dict[str, Any]) -> Optional[int]:
    return MetNorwayCollector.parse_response(payload, utc_offset_s=3600)["daily_10d"][0].code


def test_the_daytime_of_met_norway() -> None:
    sun = ("2026-11-20T12:00:00Z", 6, "clearsky_day")
    assert code_of(met_norway(("2026-11-20T02:00:00Z", 1, "heavyrain"), sun, ("2026-11-20T18:00:00Z", 6, "heavyrain"))) == 0
    assert code_of(met_norway(("2026-11-20T06:00:00Z", 6, "heavyrain"), sun)) == 65  # 7:00 to 13:00 local time
    # In the evening, today is what is left of it.
    assert code_of(met_norway(("2026-11-20T21:00:00Z", 1, "heavyrain"))) == 65

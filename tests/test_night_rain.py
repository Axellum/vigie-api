"""The heavy rain of the night after a day, 20:00 to 8:00 local time (ADR 0128)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import pytest

from app import clock
from app.collectors.night_rain import _night_rain, with_night_rain
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import CodeHourly, DailyForecast, DeviceType, RainHourly
from tests import samples
from tests.helpers import SimClock, make_service
from tests.test_point_hourly import _open_meteo_hourly_payload, _open_meteo_router

H = 3600
OFFSET = 2 * H
MIDNIGHT = int(datetime(2026, 10, 10, tzinfo=timezone.utc).timestamp()) - OFFSET
DAYS = [DailyForecast(date=f"2026-10-{10 + n}", code=3, rain_mm=0.0) for n in range(14)]


def nights(wet: Mapping[int, Optional[float]], first: int = 9, hours: int = 14 * 24, codes: Optional[Mapping[int, int]] = None) -> list[Any]:
    """The nights of an answer read at the local hour ``first``; ``wet``: the rain by the local hour it starts, from the first midnight."""
    start = MIDNIGHT + first * H
    rain = RainHourly(start_utc=start, mm_per_step=[wet.get(first + i, 0.0) for i in range(hours)])
    sky = CodeHourly(start_utc=start, code=[(codes or {}).get(first + i, 3) for i in range(hours)])
    return [day.night_rain for day in with_night_rain(DAYS, OFFSET, start + 600, rain, sky)]


@pytest.mark.parametrize(
    ("hour", "night"),
    [(19, None), (20, 0), (23, 0), (24, 0), (31, 0), (32, None), (43, None), (44, 1), (55, 1)],
)
def test_a_night_goes_from_20_to_8_and_belongs_to_the_day_before(hour: int, night: Optional[int]) -> None:
    heavy = [n for n, told in enumerate(nights({hour: 3.0})) if told is not None and told.heavy]
    assert heavy == ([] if night is None else [night])


@pytest.mark.parametrize(
    ("amounts", "heavy"),
    [([2.4], False), ([2.5], True), ([1.0] * 9, False), ([1.0] * 10, True), ([0.1] * 5 + [2.0] * 4, False), ([0.0], False)],
)
def test_heavy_is_a_wet_hour_or_a_wet_night(amounts: list[float], heavy: bool) -> None:
    told = nights({21 + i: mm for i, mm in enumerate(amounts)})[0]
    assert (told.heavy, told.rain_mm, told.peak_mm_h) == (heavy, round(sum(amounts), 1), max(amounts))


@pytest.mark.parametrize("snow", [71, 73, 75, 77, 85, 86])
def test_snow_is_not_rain(snow: int) -> None:
    told = nights({22: 6.0, 23: 1.0}, codes={22: snow, 23: 61})[0]
    assert (told.heavy, told.rain_mm) == (False, 1.0)


def test_an_unknown_hour_makes_the_night_unknown_not_dry() -> None:
    assert nights({22: 6.0, 23: None})[0] is None
    assert nights({}, hours=20)[:2] == [None, None]  # the series ends at 5:00
    assert with_night_rain(DAYS, None, float(MIDNIGHT), None, None) == DAYS


def test_once_the_night_has_begun_only_what_is_left_of_it_is_told() -> None:
    assert nights({21: 9.0, 25: 1.0}, first=23)[0].rain_mm == 1.0


def test_no_night_beyond_the_fifth_day_the_rule_was_scored_on() -> None:
    assert [told is not None for told in nights({})] == [True] * 6 + [False] * 8


def test_the_days_are_counted_from_the_local_today() -> None:
    # 00:30 on the 11th at home, still the 10th in UTC: the nights are those of the 11th to the 16th.
    told = nights({}, first=24)
    assert [n for n, night in enumerate(told) if night is not None] == [1, 2, 3, 4, 5, 6]


def test_a_night_is_over_at_8_on_the_second() -> None:
    end = MIDNIGHT + 32 * H
    rain = RainHourly(start_utc=end - H, mm_per_step=[1.0] * 100)
    assert _night_rain("2026-10-10", OFFSET, end - 1, rain, None) is not None
    assert _night_rain("2026-10-10", OFFSET, end, rain, None) is None
    later = RainHourly(start_utc=end, mm_per_step=[1.0] * 100)
    assert _night_rain("2026-10-10", OFFSET, end, later, None) is None


def test_a_hole_at_the_start_of_the_series_is_not_a_dry_hour() -> None:
    now = MIDNIGHT + 21 * H + 600
    late = RainHourly(start_utc=MIDNIGHT + 24 * H, mm_per_step=[0.0] * 100)
    assert with_night_rain(DAYS, OFFSET, now, late, None)[0].night_rain is None
    on_time = RainHourly(start_utc=MIDNIGHT + 21 * H, mm_per_step=[0.0] * 100)
    assert with_night_rain(DAYS, OFFSET, now, on_time, None)[0].night_rain is not None


@pytest.mark.parametrize(("amounts", "told"), [([2.46], (2.5, 2.5, True)), ([2.44], (2.4, 2.4, False)), ([1.66] * 6, (10.0, 1.7, True))])
def test_the_word_agrees_with_the_figures_told(amounts: list[float], told: tuple[float, float, bool]) -> None:
    night = nights({21 + i: mm for i, mm in enumerate(amounts)})[0]
    assert (night.rain_mm, night.peak_mm_h, night.heavy) == told


@pytest.mark.parametrize("compact", [False, True])
async def test_the_answer_tells_the_nights_of_its_hours(
    compact: bool, sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sample = samples.open_meteo_payload()
    today = datetime.fromtimestamp(clock.wall() + sample["utc_offset_seconds"], tz=timezone.utc).date()
    sample["daily"]["time"] = [(today + timedelta(days=n)).isoformat() for n in range(len(sample["daily"]["time"]))]
    monkeypatch.setattr(samples, "open_meteo_payload", lambda: sample)
    payload = _open_meteo_hourly_payload(forecast_hours=336, offset_s=sample["utc_offset_seconds"])
    # Each hour has a rain of its own, so that a night read one hour off has another total. A label ENDS its hour.
    ends = [datetime.fromisoformat(label) for label in payload["hourly"]["time"]]
    rain = {end - timedelta(hours=1): round(0.01 * (i % 37), 2) for i, end in enumerate(ends)}
    payload["hourly"]["precipitation"] = list(rain.values())
    payload["hourly"]["weather_code"] = [73 if start.hour == 23 else 61 for start in rain]  # it snows at 23:00
    payload["hourly"]["temperature_2m"] = [1.0] * len(rain)  # in air cold enough for it (ADR 0136)
    service = make_service(tmp_path / "night.db", open_meteo=OpenMeteoCollector(http_client=_open_meteo_router(payload).client()))
    point = await service.build_point_response(40.71, -74.01, device_type=DeviceType.WEB, compact=compact)
    written = point.model_dump(mode="json")["daily"]
    if compact:
        assert written and not any("night_rain" in day for day in written)
        return
    assert point.utc_offset_s == payload["utc_offset_seconds"]
    assert len(point.daily) >= 5
    for day in point.daily[1:6]:  # the nights that have not begun
        evening = datetime.fromisoformat(day.date) + timedelta(hours=20)
        hours = [evening + timedelta(hours=i) for i in range(12)]
        assert day.night_rain is not None
        fell = [0.0 if hour.hour == 23 else rain[hour] for hour in hours]
        assert (day.night_rain.rain_mm, day.night_rain.peak_mm_h) == (round(sum(fell), 1), round(max(fell), 1))

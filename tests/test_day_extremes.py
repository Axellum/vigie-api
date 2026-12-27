"""One low a night and one high a day, with their hour (ADR 0142)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import pytest

from app import clock
from app.collectors.day_extremes import sunrise_and_sunset, with_day_extremes
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import DailyForecast, DeviceType, TempHourly
from tests import samples
from tests.helpers import SimClock, make_service
from tests.test_point_hourly import _open_meteo_hourly_payload, _open_meteo_router

H = 3600
OFFSET = H
DAX = (43.71, -1.05)
MIDNIGHT = int(datetime(2026, 12, 8, tzinfo=timezone.utc).timestamp()) - OFFSET  # sunrise about 8:22, sunset about 17:29
DAYS = [DailyForecast(date=f"2026-12-{8 + n:02d}", tmin=0.0, tmax=9.0) for n in range(3)]


def told(temps: Mapping[int, Optional[float]], first: int = 0, hours: int = 72, place: tuple[float, float] = DAX) -> list[Any]:
    """The days of an answer whose series starts at the local hour ``first``; ``temps``: by the local hour from the first midnight, else 5."""
    curve = TempHourly(start_utc=MIDNIGHT + first * H, temp_c=[temps.get(first + i, 5.0) for i in range(hours)], seams_utc=[])
    return with_day_extremes(DAYS, *place, OFFSET, curve)


def at(extreme: Any) -> Optional[tuple[float, int]]:
    return None if extreme is None else (extreme.temp_c, (extreme.time_utc - MIDNIGHT) // H)


def test_a_night_cold_before_and_after_midnight_has_one_low() -> None:
    days = told({23: 2.0, 27: 0.0})
    assert [at(day.night_low) for day in days[1:]] == [(0.0, 27), (5.0, 42)]
    assert (days[0].tmin, days[1].tmin) == (0.0, 0.0)  # the lows of the dates stay as they were


@pytest.mark.parametrize(("hour", "day"), [(17, None), (18, 1), (24, 1), (32, 1), (33, 1), (34, None), (41, None), (42, 2)])
def test_a_night_goes_from_the_sunset_to_an_hour_after_the_sunrise(hour: int, day: Optional[int]) -> None:
    cold = [n for n, d in enumerate(told({hour: -3.0})) if n and d.night_low is not None and d.night_low.temp_c == -3.0]
    assert cold == ([] if day is None else [day])


@pytest.mark.parametrize(("hour", "day"), [(8, None), (9, 0), (17, 0), (18, None), (23, None), (33, 1)])
def test_the_high_is_that_of_the_daylight(hour: int, day: Optional[int]) -> None:
    warm = [n for n, d in enumerate(told({hour: 15.0})) if d.day_high is not None and d.day_high.temp_c == 15.0]
    assert warm == ([] if day is None else [day])


def test_the_first_of_the_hours_that_reach_it() -> None:
    assert at(told({26: 1.0, 27: 1.0})[1].night_low) == (1.0, 26)


def test_once_it_has_begun_what_is_left_is_told_and_said() -> None:
    days = told({22: -2.0, 26: 1.0}, first=25, hours=47)
    assert at(days[1].night_low) == (1.0, 26) and days[1].night_low.whole is False
    assert days[1].day_high.whole and days[2].night_low.whole
    assert (days[0].night_low, days[0].day_high) == (None, None)  # both are over


def test_an_unknown_hour_or_a_short_series_makes_it_unknown() -> None:
    assert told({27: None})[1].night_low is None
    assert told({27: None})[1].day_high is not None
    assert told({}, hours=33)[1].night_low is None  # 9:00, the last hour of the night, is missing
    assert told({}, hours=34)[1].night_low is not None
    assert with_day_extremes(DAYS, *DAX, None, None) == DAYS


@pytest.mark.parametrize("lat", [78.2, -78.2])
def test_without_a_sunrise_the_day_goes_from_8_to_20(lat: float) -> None:
    assert sunrise_and_sunset(lat, 15.0, MIDNIGHT) == (MIDNIGHT + 8 * H, MIDNIGHT + 20 * H)


# Tromso, 28 November 2026 and 18 January 2027: 15 minutes then 1 h 40 of daylight. The high was missing, then that of noon alone.
@pytest.mark.parametrize("day", [datetime(2026, 11, 28), datetime(2027, 1, 18)])
def test_a_day_of_less_than_four_hours_goes_from_8_to_20(day: datetime) -> None:
    midnight = int(day.replace(tzinfo=timezone.utc).timestamp()) - OFFSET
    assert sunrise_and_sunset(69.65, 18.96, midnight) == (midnight + 8 * H, midnight + 20 * H)


# Checked against astronomy-engine, to 3 minutes.
@pytest.mark.parametrize("place", [DAX, (48.86, 2.35), (-21.1, 55.5), (-17.5, -149.5)])
def test_the_sun_is_on_the_horizon_at_both(place: tuple[float, float]) -> None:
    astronomy = pytest.importorskip("astronomy")
    offset = round(place[1] / 15) * H
    midnight = MIDNIGHT + OFFSET - offset
    observer = astronomy.Observer(*place, 0.0)
    start = astronomy.Time.Make(1970, 1, 1, 0, 0, 0).AddDays(midnight / 86400)
    for direction, ours in zip((astronomy.Direction.Rise, astronomy.Direction.Set), sunrise_and_sunset(*place, midnight), strict=True):
        almanac = astronomy.SearchRiseSet(astronomy.Body.Sun, observer, direction, start, 1.0)
        assert abs(almanac.Utc().replace(tzinfo=timezone.utc).timestamp() - ours) < 180


@pytest.mark.parametrize("compact", [False, True])
async def test_the_answer_tells_those_of_its_hours(
    compact: bool, sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sample = samples.open_meteo_payload()
    today = datetime.fromtimestamp(clock.wall() + sample["utc_offset_seconds"], tz=timezone.utc).date()
    sample["daily"]["time"] = [(today + timedelta(days=n)).isoformat() for n in range(len(sample["daily"]["time"]))]
    monkeypatch.setattr(samples, "open_meteo_payload", lambda: sample)
    payload = _open_meteo_hourly_payload(forecast_hours=336, offset_s=sample["utc_offset_seconds"])
    service = make_service(tmp_path / "night.db", open_meteo=OpenMeteoCollector(http_client=_open_meteo_router(payload).client()))
    point = await service.build_point_response(40.71, -74.01, device_type=DeviceType.WEB, compact=compact)
    written = point.model_dump(mode="json")["daily"]
    if compact:
        assert written and not any("night_low" in day or "day_high" in day for day in written)
        return
    curve = point.temp_hourly
    served = {curve.start_utc + H * i: c for i, c in enumerate(curve.temp_c)}
    for day in point.daily[1:6]:
        for extreme in (day.night_low, day.day_high):
            assert extreme is not None and served[extreme.time_utc] == extreme.temp_c
        assert day.night_low.time_utc < day.day_high.time_utc
    # A town of a map (`/v1/points`) says the same.
    town = (await service.build_points_response([(40.71, -74.01)], days=5)).places[0]
    assert [(d.night_low, d.day_high) for d in town.daily] == [(d.night_low, d.day_high) for d in point.daily[:5]]

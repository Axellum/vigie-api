"""A gust is never told below the wind of its time (``app/collectors/gust_floor.py``, amendment of ADR 0080).

The wind of an hour is that of the instant it starts, its gust the strongest of the hour that follows: when the wind drops at once, the source has
the second below the first. The numbers are those of a beach on 2026-12-31: a wind of 49.4 km/h at 17:00, gusts of 38.9 until 18:00."""

from __future__ import annotations

import copy
from types import SimpleNamespace
from typing import Any, Optional

import pytest

from app.collectors.day_winds import MIN_HOURS
from app.collectors.gust_floor import gust_over_wind
from app.collectors.meteofrance_overseas import current_weather, daily_forecasts, hourly_points, parse_gateway_overseas
from app.collectors.surf import parse_wind
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import DailyForecast, HourlyWeatherPoint
from app.services import surf
from app.services import towns_weather as tw
from app.services.gust_mean import DAYS, with_mean_gusts
from app.services.wind_direction_mean import hours_of_days
from tests.test_hour_labels import T13, T14, open_meteo_hours
from tests.test_meteofrance_overseas import NOW, hour, iso, local_midnight_hour, payload
from tests.test_surf import NOW as SURF_NOW
from tests.test_surf import SPOT_FILE, SWELL, WIND, parse_swell
from tests.test_towns_weather import GATEWAY_ITEMS

WIND_KMH, GUST_KMH = 49.4, 38.9


@pytest.mark.parametrize(
    ("gust", "wind", "told"),
    [(38.9, 49.4, 49.4), (60.0, 49.4, 60.0), (49.4, 49.4, 49.4), (None, 49.4, None), (38.9, None, 38.9), (None, None, None), (0.0, 0.0, 0.0)],
)
def test_the_stronger_of_the_two_and_an_unknown_gust_stays_unknown(gust: Optional[float], wind: Optional[float], told: Optional[float]) -> None:
    assert gust_over_wind(gust, wind) == told


def test_the_hours_of_open_meteo_and_of_the_gateway() -> None:
    answer = open_meteo_hours(["2026-12-09T14:00", "2026-12-09T15:00", "2026-12-09T16:00"])
    answer["hourly"].update(wind_speed_10m=[WIND_KMH, 20.0, 18.0], wind_gusts_10m=[83.2, GUST_KMH, 31.0])
    first, second, last = OpenMeteoCollector.parse_hourly(answer)["hourly_all"]
    assert (first.time_utc, first.wind_kmh, first.wind_gust_kmh) == (T13, WIND_KMH, WIND_KMH)  # not 38.9, nor the 83.2 of the hour before
    assert (second.time_utc, second.wind_kmh, second.wind_gust_kmh) == (T14, 20.0, 31.0)
    assert (last.wind_kmh, last.wind_gust_kmh) == (18.0, None)  # the hour whose gust the answer does not have


def test_the_strongest_gust_of_a_day_is_not_below_the_wind_of_its_hours() -> None:
    hours = [f"2026-12-09T{h:02d}:00" for h in range(24)]
    speeds = [30.0] * 24
    speeds[17] = 70.0
    answer = {"utc_offset_seconds": 0, "hourly": {"time": hours, "wind_speed_10m": speeds, "wind_gusts_10m": [45.0] * 24, "wind_direction_10m": [270.0] * 24}}
    assert len(hours) > MIN_HOURS
    assert OpenMeteoCollector.parse_hourly(answer)["wind_days"] == [("2026-12-09", 270, 70.0)]


def test_the_conditions_now() -> None:
    now: dict[str, Any] = {"temperature_2m": 11.0, "wind_speed_10m": WIND_KMH, "wind_gusts_10m": GUST_KMH}
    told = OpenMeteoCollector.parse_now({"current": now})["current"]
    assert (told.wind_kmh, told.gust_kmh) == (WIND_KMH, WIND_KMH)
    del now["wind_gusts_10m"]
    assert OpenMeteoCollector.parse_now({"current": now})["current"].gust_kmh is None


def test_overseas() -> None:
    raw = parse_gateway_overseas(payload([hour(0, gust=12.0), hour(1, gust=11.0), hour(2, gust=40.0)]))  # a wind of 18 km/h
    now = current_weather(raw, NOW)
    assert now is not None and (now.wind_kmh, now.gust_kmh) == (18.0, 18.0)
    assert [p.wind_gust_kmh for p in hourly_points(raw)] == [18.0, 40.0, None]


def test_an_overseas_day_whose_strongest_wind_is_at_the_last_step() -> None:
    midnight = local_midnight_hour() - 1
    steps = [hour(midnight + k, gust=30.0) for k in range(24)]
    steps[23]["wind_kmh"] = 70.0  # 23:00: the series stops there, so the gust of that hour is not known
    (day,) = daily_forecasts(parse_gateway_overseas(payload(steps)))
    assert (day.wind_max, day.gust_max) == (70.0, 70.0)


def test_a_day_told_by_several_models() -> None:
    hours = hours_of_days(NOW, 0)[: DAYS * 24]
    points = [HourlyWeatherPoint(time_utc=t, wind_kmh=10.0, wind_gust_kmh=20.0) for t in hours]
    dates = [iso(t)[:10] for t in (hours[0], hours[24])]
    days = [DailyForecast(date=dates[0], wind_max=70.0), DailyForecast(date=dates[1], wind_max=10.0)]
    said: Any = SimpleNamespace(gusts_of=lambda model, asked: [20.0] * len(asked))
    told = with_mean_gusts({"utc_offset_s": 0, "daily_10d": days, "hourly_all": points}, said, points, NOW, counted=False)["daily_10d"]
    assert told[0].gust_max == 70.0 and 10.0 < told[1].gust_max < 40.0


def test_a_town() -> None:
    item = copy.deepcopy(GATEWAY_ITEMS[0])
    item["current"].update(wind_speed_10m=WIND_KMH, wind_gusts_10m=GUST_KMH)
    reading = tw.parse_location(item, tw.SOURCE_METEOFRANCE)
    assert reading is not None and (reading.wind_kmh, reading.gust_kmh) == (WIND_KMH, WIND_KMH)


def test_a_beach(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(surf, "spot_file", lambda: SPOT_FILE)
    hourly = WIND["hourly"]
    air = {**WIND, "hourly": {**hourly, "wind_speed_10m": [WIND_KMH] * len(hourly["time"]), "wind_gusts_10m": [GUST_KMH] * len(hourly["time"])}}
    spot = surf.find_spot("hossegor-plage-centrale")
    told = [h.wind for h in surf.build_forecast(spot, parse_swell(SWELL), parse_wind(air), 1, SURF_NOW).hours]
    assert told and {(w.speed_kmh, w.gust_kmh) for w in told if w.gust_kmh is not None} == {(WIND_KMH, WIND_KMH)}

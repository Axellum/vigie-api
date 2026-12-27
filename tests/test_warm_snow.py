"""The snow a source says in warm air is told as rain (ADR 0136)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import pytest

from app import clock
from app.collectors.dry_code import told_dry, with_dry_days
from app.collectors.warm_snow import without_warm_snow
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import CurrentWeather, DailyForecast, DeviceType, HourlyWeatherPoint
from app.services.towns_weather import parse_location
from tests import samples
from tests.helpers import SimClock, make_service
from tests.test_point_hourly import _open_meteo_hourly_payload, _open_meteo_router

DAY = "2027-01-01"
MIDNIGHT = int(datetime(2027, 1, 1, tzinfo=timezone.utc).timestamp()) - 3600  # Paris


def _bundle(tmin: float, code: Optional[int], snow: Optional[float], temps: list[float], codes: list[int], whole: bool = False) -> dict[str, Any]:
    at = [MIDNIGHT + 3600 * h for h in range(24)]
    points = [HourlyWeatherPoint(time_utc=t, temp_c=c, weather_code=k) for t, c, k in zip(at, temps, codes, strict=True)]
    return {
        "utc_offset_s": 3600,
        "daily_10d": [DailyForecast(date=DAY, code=code, tmin=tmin, tmax=8.6, rain_mm=10.0, snowfall_cm=snow)],
        "hourly_all": points if whole else [],
        "code_hours": list(zip(at, codes, strict=True)),
        "temp_hours": list(zip(at, temps, strict=True)),
        "medium_hours": points[::3],
    }


def _snowy(first: int, last: int, code: int = 85) -> list[int]:
    return [code if first <= h < last else 3 for h in range(24)]


def test_saint_malo_has_showers_of_rain_not_of_snow_between_6_and_9_degrees() -> None:
    """Served on 2026-12-26 for 2027-01-01: code 85, 0.2 cm of snow in 10 mm of water, 5.5 to 8.6 °C."""
    for whole in (False, True):
        out = without_warm_snow(_bundle(5.5, 85, 0.2, [5.7] * 24, _snowy(10, 13), whole))
        day = out["daily_10d"][0]
        assert (day.code, day.snowfall_cm, day.rain_mm) == (80, 0.0, 10.0)
        assert [code for _, code in out["code_hours"]] == _snowy(10, 13, 80)
        assert [p.weather_code for p in out["hourly_all"]] == (_snowy(10, 13, 80) if whole else [])
        assert out["medium_hours"][4].weather_code == 80  # 12:00


def test_the_compact_answer_has_no_hours_and_goes_by_the_minimum_of_the_day() -> None:
    bundle = {key: value for key, value in _bundle(5.5, 85, 0.2, [5.7] * 24, _snowy(10, 13)).items() if not key.endswith("hours")}
    assert without_warm_snow(bundle)["daily_10d"][0].code == 80
    bundle["daily_10d"] = [bundle["daily_10d"][0].model_copy(update={"tmin": 3.9})]
    assert without_warm_snow(bundle)["daily_10d"][0].code == 85


def test_after_a_cold_night_the_icon_follows_the_hours_and_the_snow_goes_with_its_last_hour() -> None:
    temps = [1.8] * 8 + [4.1] * 16
    out = without_warm_snow(_bundle(1.8, 85, 1.3, temps, _snowy(10, 13)))
    assert (out["daily_10d"][0].code, out["daily_10d"][0].snowfall_cm) == (80, 0.0)
    night = without_warm_snow(_bundle(1.8, 85, 1.3, temps, _snowy(5, 13)))
    assert (night["daily_10d"][0].code, night["daily_10d"][0].snowfall_cm) == (80, 1.3)  # it snowed at 5:00
    other_source = without_warm_snow(_bundle(1.8, 3, 1.3, temps, [3] * 24))
    assert other_source["daily_10d"][0].snowfall_cm == 1.3  # no hour said snow: they do not judge the amount


def test_a_cold_day_of_snow_keeps_it_when_its_hours_come_from_a_run_without_snow() -> None:
    day = without_warm_snow(_bundle(-2.0, 73, 5.0, [-2.0] * 24, [3] * 24))["daily_10d"][0]
    assert (day.code, day.snowfall_cm) == (73, 5.0)


def test_the_rain_the_snow_hid_is_told_at_its_own_strength() -> None:
    """The codes of snow come before those of heavy rain: a day never cold is not made lighter than its hours."""
    for tmin in (3.5, 5.5):
        heavy = [65 if 9 <= h < 15 else 71 if h == 15 else 3 for h in range(24)]
        assert without_warm_snow(_bundle(tmin, 71, 0.2, [5.7] * 24, heavy))["daily_10d"][0].code == 65
        showers = [82 if h == 9 else 85 if h == 10 else 3 for h in range(24)]
        assert without_warm_snow(_bundle(tmin, 85, 0.2, [5.7] * 24, showers))["daily_10d"][0].code == 82


def test_the_weather_of_now_says_no_snow_in_warm_air() -> None:
    for temp, code in ((7.0, 80), (3.9, 85), (None, 85)):
        bundle = {"current": CurrentWeather(temp_c=temp, weather_code=85), "daily_10d": []}
        assert without_warm_snow(bundle)["current"].weather_code == code
        assert bundle["current"].weather_code == 85  # the cached object is not changed


def test_snow_stays_snow_near_zero_and_where_one_end_of_the_hour_is_cold() -> None:
    cold = _bundle(-1.0, 73, 3.0, [0.5] * 24, _snowy(8, 20, 73))
    assert without_warm_snow(cold) == cold
    cooling = without_warm_snow(_bundle(1.0, 85, 0.5, [6.0] * 12 + [3.9] + [1.0] * 11, _snowy(10, 13)))
    assert [code for _, code in cooling["code_hours"]][10:13] == [80, 85, 85]
    assert cooling["daily_10d"][0].code == 85


@pytest.mark.parametrize(("snow_codes", "code", "snow"), [([3] * 24, 80, 0.0), ([73] * 24, 85, 0.2)])
def test_a_warm_day_and_hours_of_another_run_do_not_contradict_each_other(snow_codes: list[int], code: int, snow: float) -> None:
    """Dry hours do not make a day of 10 mm overcast; hours still of snow, at 3.6 °C, are not denied by a minimum of 4.1 °C."""
    day = without_warm_snow(_bundle(4.1, 85, 0.2, [3.6] * 24, snow_codes))["daily_10d"][0]
    assert (day.code, day.snowfall_cm) == (code, snow)


def test_the_days_of_met_norway_are_read_at_the_offset_it_was_asked_with() -> None:
    """MET Norway gives no offset back: its days are local with the one it was given, in UTC without. Snow at 8:00 by 1 °C stays."""
    codes = [73 if h == 8 else 85 if h == 14 else 3 for h in range(24)]
    local = {**_bundle(1.0, 85, None, [1.0] * 10 + [6.0] * 14, codes), "utc_offset_s": None, "medium_hours": []}
    assert without_warm_snow(local, 3600)["daily_10d"][0].code == 85
    for shift, offset in ((0, 3600), (3600, None)):
        bundle = {**_bundle(1.8, 85, None, [1.8] * 6 + [6.0] * 18, _snowy(10, 13)), "utc_offset_s": None, "medium_hours": []}
        for key in ("code_hours", "temp_hours"):
            bundle[key] = [(t + shift, value) for t, value in bundle[key]]
        assert without_warm_snow(bundle, offset)["daily_10d"][0].code == 80


def test_a_medium_range_hour_follows_its_own_amount() -> None:
    hours = [HourlyWeatherPoint(time_utc=MIDNIGHT, temp_c=6.0, weather_code=85, precipitation_mm=mm) for mm in (0.0, 1.0)]
    assert [p.weather_code for p in without_warm_snow({"medium_hours": hours})["medium_hours"]] == [3, 80]


def test_an_unknown_temperature_proves_nothing_and_weather_without_snow_is_the_same_object() -> None:
    unknown = {**_bundle(1.0, 85, 0.2, [5.0] * 24, _snowy(10, 13)), "temp_hours": [], "medium_hours": []}
    assert without_warm_snow(unknown) == unknown
    plain = _bundle(5.0, 63, 0.0, [6.0] * 24, [63] * 24)
    assert without_warm_snow(plain) is plain


def _with_rain(bundle: dict[str, Any], mm: float, cloud: int = 60) -> dict[str, Any]:
    bundle["rain_hours"] = [(MIDNIGHT + 3600 * h, mm) for h in range(24)]
    bundle["hourly_all"] = [p.model_copy(update={"precipitation_mm": mm, "cloud_cover_pct": cloud}) for p in bundle["hourly_all"]]
    return bundle


def test_warm_snow_in_an_hour_without_water_is_the_clouds_and_not_rain_on_a_dry_hour() -> None:
    out = without_warm_snow(_with_rain(_bundle(5.5, 85, 0.1, [5.7] * 24, _snowy(10, 13), whole=True), 0.05))
    assert [p.weather_code for p in out["hourly_all"]] == _snowy(10, 13, 2)
    assert [code for _, code in out["code_hours"]] == _snowy(10, 13, 2)
    later = without_warm_snow(_with_rain(_bundle(5.5, 85, 0.1, [5.7] * 24, _snowy(10, 13)), 0.05))
    assert [code for _, code in later["code_hours"]] == [3] * 24  # the clouds of these hours are unknown: overcast
    wet = without_warm_snow(_with_rain(_bundle(5.5, 85, 0.1, [5.7] * 24, _snowy(10, 13), whole=True), 0.1))
    assert [p.weather_code for p in wet["hourly_all"]] == _snowy(10, 13, 80)
    cold = _with_rain(_bundle(0.0, 85, 0.1, [0.5] * 24, _snowy(10, 13), whole=True), 0.0)
    assert without_warm_snow(cold) == cold  # a trace of snow in cold air stays snow


@pytest.mark.parametrize("code", [85, 82])  # the snow is the icon of the day, or hidden under a heavier rain
@pytest.mark.parametrize(
    ("tmin", "temps", "hours", "expected"),
    [
        (5.5, 5.7, True, 3),
        (5.5, 5.7, False, 3),  # the compact answer: no hour, the minimum alone
        (1.8, 5.7, True, 3),  # a cold night, and hours of snow all warm
        (0.0, 0.5, True, 85),  # a trace of snow in cold air stays snow
    ],
)
def test_a_dry_day_of_warm_air_draws_neither_rain_nor_snow(code: int, tmin: float, temps: float, hours: bool, expected: int) -> None:
    bundle = _bundle(tmin, code, 0.1, [temps] * 24, _snowy(10, 13))
    if not hours:
        bundle.update(code_hours=[], temp_hours=[], medium_hours=[])
    given = told_dry(bundle["daily_10d"][0].model_copy(update={"rain_mm": 0.2, "rain_probability_pct": 10}), [3, 85, code])
    bundle["daily_10d"] = [given]
    assert with_dry_days(without_warm_snow(bundle))["daily_10d"][0].code == expected
    assert (given.code, given._code_if_dry) == (code, 85)  # the cached object is not changed
    given.rain_mm = 9.0
    wet = with_dry_days(without_warm_snow(bundle))["daily_10d"][0].code
    assert wet == (code if expected == 85 or code == 82 else 80)


def test_a_day_that_lacks_an_hour_keeps_its_code() -> None:
    bundle = _bundle(1.8, 85, 0.2, [5.0] * 24, _snowy(10, 13))
    bundle["code_hours"] = bundle["code_hours"][:19]
    assert without_warm_snow(bundle)["daily_10d"][0].code == 85


@pytest.mark.parametrize("compact", [False, True])
@pytest.mark.parametrize(("air", "mm", "code", "snow"), [(6.0, 4.0, 80, 0.0), (6.0, 0.2, 3, 0.0), (1.0, 4.0, 85, 0.4), (1.0, 0.2, 85, 0.4)])
async def test_the_answer_of_a_point_goes_through_the_rule(
    compact: bool, air: float, mm: float, code: int, snow: float, sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sample = samples.open_meteo_payload()
    offset = sample["utc_offset_seconds"]
    today = datetime.fromtimestamp(clock.wall() + offset, tz=timezone.utc).date()
    size = len(sample["daily"]["time"])
    sample["daily"]["time"] = [(today + timedelta(days=n)).isoformat() for n in range(size)]
    sample["daily"].update(weather_code=[85] * size, temperature_2m_min=[air] * size, snowfall_sum=[0.4] * size, precipitation_sum=[mm] * size)
    sample["daily"]["precipitation_probability_max"] = [10] * size
    monkeypatch.setattr(samples, "open_meteo_payload", lambda: sample)
    payload = _open_meteo_hourly_payload(forecast_hours=336, offset_s=offset)
    hours = len(payload["hourly"]["time"])
    payload["hourly"].update(weather_code=[85] * hours, temperature_2m=[air] * hours)
    service = make_service(tmp_path / "snow.db", open_meteo=OpenMeteoCollector(http_client=_open_meteo_router(payload).client()))
    point = await service.build_point_response(40.71, -74.01, device_type=DeviceType.WEB, compact=compact)
    assert {(day.code, day.snowfall_cm) for day in point.daily[1:5]} == {(code, snow)}


def test_a_town_of_the_map_follows_it_too() -> None:
    def item(temp: float) -> dict[str, Any]:
        return {"current_units": {"temperature_2m": "°C"}, "current": {"time": "2027-01-01T12:00", "temperature_2m": temp, "weather_code": 85}}

    readings = [parse_location(item(temp), "open_meteo") for temp in (6.0, 1.0)]
    assert [r.weather_code for r in readings if r is not None] == [80, 85]

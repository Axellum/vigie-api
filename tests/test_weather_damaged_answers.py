"""Damaged weather answers of Open-Meteo, the gateway (same format) and MET Norway: a value that cannot be true is unknown, never "calm,
dry, clear sky", and an answer in another unit is refused."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from app.collectors.weather import MetNorwayCollector, OpenMeteoCollector
from tests import samples

FILLER = -9999.0

CURRENT = {
    "apparent_temperature": "feels_like_c",
    "relative_humidity_2m": "humidity_pct",
    "pressure_msl": "pressure_hpa",
    "wind_speed_10m": "wind_kmh",
    "wind_gusts_10m": "gust_kmh",
    "wind_direction_10m": "wind_deg",
    "precipitation": "rain_1h_mm",
    "weather_code": "weather_code",
    "uv_index": "uv_index",
}
DAILY = {
    "temperature_2m_min": "tmin",
    "temperature_2m_max": "tmax",
    "precipitation_sum": "rain_mm",
    "precipitation_probability_max": "rain_probability_pct",
    "wind_speed_10m_max": "wind_max",
    "uv_index_max": "uv_max",
    "sunshine_duration": "sunshine_h",
    "snowfall_sum": "snowfall_cm",
    "weather_code": "code",
}
HOURLY = {
    "temperature_2m": ("temp_c", 12.3),
    "apparent_temperature": ("feels_like_c", 11.0),
    "dew_point_2m": ("dew_point_c", 8.0),
    "precipitation": ("precipitation_mm", 1.2),
    "precipitation_probability": ("precipitation_probability_pct", 40),
    "wind_speed_10m": ("wind_kmh", 20.0),
    "wind_gusts_10m": ("wind_gust_kmh", 40.0),
    "wind_direction_10m": ("wind_deg", 270),
    "cloud_cover": ("cloud_cover_pct", 50),
    "cloud_cover_low": ("cloud_low_pct", 10),
    "cloud_cover_mid": ("cloud_mid_pct", 20),
    "cloud_cover_high": ("cloud_high_pct", 30),
    "pressure_msl": ("pressure_hpa", 1013.2),
    "uv_index": ("uv_index", 3.0),
    "shortwave_radiation": ("shortwave_wm2", 300.0),
    "weather_code": ("weather_code", 61),
    "freezing_level_height": ("freezing_level_m", 1500),
}


def _hourly_payload() -> dict[str, Any]:
    return {
        "utc_offset_seconds": 0,
        "hourly": {
            "time": ["2026-12-27T10:00", "2026-12-27T11:00", "2026-12-27T12:00"],
            **{name: [good] * 3 for name, (_, good) in HOURLY.items()},
        },
    }


@pytest.mark.parametrize(("name", "field"), CURRENT.items())
@pytest.mark.parametrize("bad", [FILLER, 9999999.0])
def test_a_current_value_that_cannot_be_true_is_unknown(name: str, field: str, bad: float) -> None:
    payload = samples.open_meteo_payload()
    payload["current"][name] = bad
    current = OpenMeteoCollector.parse_now(payload)["current"]
    assert getattr(current, field) is None
    assert current.temp_c is not None


def test_a_current_temperature_that_cannot_be_true_is_no_weather() -> None:
    payload = samples.open_meteo_payload()
    payload["current"]["temperature_2m"] = FILLER
    with pytest.raises(ValueError, match="no current temperature"):
        OpenMeteoCollector.parse_now(payload)


def test_a_rain_of_the_next_hour_with_a_filler_is_unknown_not_dry() -> None:
    payload = samples.open_meteo_payload()
    payload["minutely_15"]["precipitation"][1] = FILLER
    assert OpenMeteoCollector.parse_now(payload)["rain_next_60m"] is None


@pytest.mark.parametrize(("name", "field"), DAILY.items())
@pytest.mark.parametrize("bad", [FILLER, 9999999.0])
def test_a_value_of_a_day_that_cannot_be_true_is_unknown(name: str, field: str, bad: float) -> None:
    payload = samples.open_meteo_payload()
    payload.pop("hourly", None)
    payload["daily"][name] = [bad] * len(payload["daily"]["time"])
    days = OpenMeteoCollector.parse_daily(payload)["daily_10d"]
    assert days and all(getattr(day, field) is None for day in days)


@pytest.mark.parametrize("name", HOURLY)
@pytest.mark.parametrize("bad", [FILLER, 9999999.0])
def test_a_value_of_an_hour_that_cannot_be_true_is_unknown(name: str, bad: float) -> None:
    field, good = HOURLY[name]
    payload = _hourly_payload()
    assert getattr(OpenMeteoCollector.parse_hourly(payload)["hourly_all"][0], field) == good
    payload["hourly"][name] = [bad] * 3
    assert getattr(OpenMeteoCollector.parse_hourly(payload)["hourly_all"][0], field) is None


def test_a_freezing_level_that_cannot_be_true_is_left_out() -> None:
    payload = _hourly_payload()
    payload["hourly"]["freezing_level_height"][1] = FILLER
    assert [level for _, level in OpenMeteoCollector.parse_freezing_levels(payload)["levels"]] == [1500, 1500]


@pytest.mark.parametrize(
    ("block", "name", "unit"),
    [
        ("current_units", "temperature_2m", "°F"),
        ("current_units", "wind_speed_10m", "m/s"),
        ("minutely_15_units", "precipitation", "inch"),
        ("daily_units", "temperature_2m_max", "°F"),
        ("daily_units", "wind_speed_10m_max", "mp/h"),
        ("hourly_units", "temperature_2m", "°F"),
    ],
)
def test_an_open_meteo_answer_in_another_unit_is_refused(block: str, name: str, unit: str) -> None:
    payload = {**samples.open_meteo_payload(), **_hourly_payload(), block: {name: unit}}
    parse = {"daily_units": OpenMeteoCollector.parse_daily, "hourly_units": OpenMeteoCollector.parse_hourly}.get(
        block, OpenMeteoCollector.parse_now
    )
    with pytest.raises(ValueError, match="is in"):
        parse(payload)


def test_the_units_open_meteo_gives_today_are_read() -> None:
    payload = {**samples.open_meteo_payload(), "current_units": {"temperature_2m": "°C", "wind_speed_10m": "km/h", "uv_index": ""}}
    payload["daily_units"] = {"temperature_2m_max": "°C", "snowfall_sum": "undefined"}  # a model without the variable
    OpenMeteoCollector.parse_response(payload)


def test_the_extremes_measured_on_earth_and_a_rounding_under_zero_are_kept() -> None:
    payload = samples.open_meteo_payload()
    payload["current"].update(temperature_2m=-89.2, pressure_msl=870.0, wind_gusts_10m=408.0, precipitation=-0.01, wind_direction_10m=360.2)
    payload["current"]["relative_humidity_2m"] = 101
    current = OpenMeteoCollector.parse_now(payload)["current"]
    assert (current.temp_c, current.pressure_hpa, current.gust_kmh, current.rain_1h_mm, current.wind_deg) == (-89.2, 870.0, 408.0, 0.0, 0)
    assert current.humidity_pct == 100


def _met(change: dict[str, Any]) -> dict[str, Any]:
    payload = copy.deepcopy(samples.metno_payload())
    for item in payload["properties"]["timeseries"]:
        item["data"]["instant"]["details"].update(change)
    return payload


@pytest.mark.parametrize(
    ("name", "now", "hour"),
    [
        ("wind_speed", "wind_kmh", "wind_kmh"),
        ("wind_from_direction", "wind_deg", "wind_deg"),
        ("air_pressure_at_sea_level", "pressure_hpa", "pressure_hpa"),
        ("relative_humidity", "humidity_pct", None),
        ("cloud_area_fraction", None, "cloud_cover_pct"),
    ],
)
def test_a_value_of_met_norway_that_cannot_be_true_is_unknown(name: str, now: str | None, hour: str | None) -> None:
    out = MetNorwayCollector.parse_response(_met({name: FILLER}))
    if now is not None:
        assert getattr(out["current"], now) is None
    if hour is not None:
        assert all(getattr(point, hour) is None for point in out["hourly_all"])
    if name == "wind_speed":
        assert all(day.wind_max is None for day in out["daily_10d"])


def test_one_impossible_hour_of_met_norway_makes_the_extremes_of_its_day_unknown() -> None:
    """The maximum of the hours left would pass for that of the day."""
    whole = MetNorwayCollector.parse_response(samples.metno_payload())["daily_10d"]
    payload = copy.deepcopy(samples.metno_payload())
    payload["properties"]["timeseries"][1]["data"]["instant"]["details"].update(air_temperature=FILLER, wind_speed=FILLER)
    first, *others = MetNorwayCollector.parse_response(payload)["daily_10d"]
    assert whole[0].tmax is not None and whole[0].wind_max is not None
    assert (first.tmin, first.tmax, first.wind_max) == (None, None, None)
    assert others == whole[1:]


def test_one_impossible_hour_of_rain_makes_the_day_of_met_norway_unknown_not_wetter() -> None:
    def step(hour: int, amount: float) -> dict[str, Any]:
        rain = {"next_1_hours": {"details": {"precipitation_amount": amount}}, "next_6_hours": {"details": {"precipitation_amount": 12.0}}}
        return {"time": f"2026-12-27T{hour:02d}:00:00Z", "data": {"instant": {"details": {"air_temperature": 5.0}}, **rain}}

    def day(*amounts: float) -> Any:
        return MetNorwayCollector.parse_response({"properties": {"timeseries": [step(h, a) for h, a in enumerate(amounts)]}})["daily_10d"][0]

    assert day(*[2.0] * 24).rain_mm == 48.0
    assert day(*[2.0] * 10, FILLER, *[2.0] * 13).rain_mm is None


@pytest.mark.parametrize(("bad", "level"), [(-99.0, FILLER), (-99.9, FILLER), (-999.0, -999.0), (9999.0, 9999.0)])
def test_the_usual_fillers_are_no_temperature_and_those_of_thousands_no_freezing_level(bad: float, level: float) -> None:
    payload = _hourly_payload()
    payload["hourly"]["temperature_2m"] = [bad] * 3
    payload["hourly"]["freezing_level_height"] = [level] * 3
    hour = OpenMeteoCollector.parse_hourly(payload)["hourly_all"][0]
    assert hour.temp_c is None and hour.freezing_level_m is None
    assert OpenMeteoCollector.parse_freezing_levels(payload)["levels"] == []


def test_met_norway_in_another_unit_is_refused() -> None:
    payload = copy.deepcopy(samples.metno_payload())
    payload["properties"]["meta"] = {"units": {"air_temperature": "fahrenheit"}}
    with pytest.raises(ValueError, match="air_temperature is in"):
        MetNorwayCollector.parse_response(payload)

"""The weather of the place (option "Weather and card", on by default): the weather entity and its three sensors.

The answers are real ones of the public instance for Biarritz (2026-11-22, around 13:11 UTC), so the clock is frozen just after
them: a gust or a high water "of the next hours" is read relative to now.
"""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.weather import DOMAIN as WEATHER_DOMAIN
from homeassistant.components.weather import SERVICE_GET_FORECASTS
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.vigie.const import CONF_WEATHER_AND_CARD, DOMAIN
from custom_components.vigie.weather_data import (
    condition_of,
    measured_rate_now,
    nearby_spots,
    rain_next_hour,
    rain_slots,
    strongest_gust,
)

from .conftest import BIARRITZ, POINT, SPOTS, recorded, setup_entry
from .payloads import URL, hourly

NOW = "2026-11-22T13:12:00+00:00"  # just after the recorded answers
WEATHER = "weather.vigie_test"
RAIN = "sensor.vigie_test_rain_in_the_next_hour"
GUST = "sensor.vigie_test_strongest_gust_next_hours"
TIDE = "sensor.vigie_test_next_high_tide"


@pytest.fixture(autouse=True)
def _frozen(freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(NOW)


def point_calls(aioclient_mock: AiohttpClientMocker, path: str = "/v1/point") -> list[Any]:
    return [call[1] for call in aioclient_mock.mock_calls if call[1].path == path]


async def forecasts(hass: HomeAssistant, kind: str) -> list[dict[str, Any]]:
    answer = await hass.services.async_call(
        WEATHER_DOMAIN, SERVICE_GET_FORECASTS, {"entity_id": WEATHER, "type": kind}, blocking=True, return_response=True
    )
    return answer[WEATHER]["forecast"]  # type: ignore[index]


async def test_the_weather_entity_shows_the_current_weather_of_the_answer(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker, no_stream: None
) -> None:
    mock_instance()
    await setup_entry(hass, mock_entry)
    state = hass.states.get(WEATHER)
    assert state is not None
    assert state.state == "sunny"  # WMO code 1, by day at the place (not at the home of the test Home Assistant, in California)
    attributes = state.attributes
    assert attributes["temperature"] == 15.1 and attributes["apparent_temperature"] == 6.9 and attributes["humidity"] == 73
    assert attributes["pressure"] == 1022.5 and attributes["wind_speed"] == 52.6 and attributes["wind_gust_speed"] == 81.4
    assert attributes["wind_bearing"] == 270 and attributes["uv_index"] == 0.4
    assert attributes["attribution"].startswith("Source: Météo-France")
    query = point_calls(aioclient_mock)[-1].query
    assert query["compact"] == "false" and query["marine"] == "true" and query["lat"] == "45.00000"


async def test_the_days_are_the_days_of_the_answer_and_no_hours_when_the_instance_gives_none(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None
) -> None:
    await hass.config.async_set_time_zone("Europe/Paris")
    mock_instance()
    await setup_entry(hass, mock_entry)
    days = await forecasts(hass, "daily")
    assert len(days) == 10
    first = days[0]
    assert first["datetime"] == "2026-11-22T00:00:00+01:00"  # the day of the answer, at midnight on Home Assistant's clocks
    assert first["condition"] == "rainy" and first["temperature"] == 18.1 and first["templow"] == 13.3
    assert first["precipitation"] == 28.9 and first["precipitation_probability"] == 100 and first["wind_speed"] == 58.0
    with pytest.raises(HomeAssistantError):
        await forecasts(hass, "hourly")  # the instance gave no hour: the entity does not offer them


@pytest.mark.parametrize(
    ("now", "offset_s", "dates"),
    [
        ("2026-10-20T10:00:00+00:00", 7200, [f"2026-10-{day}" for day in range(20, 30)]),  # summer time ends on the 25th
        ("2027-03-24T10:00:00+00:00", 3600, [f"2027-03-{day}" for day in range(24, 32)]),  # and starts on the 28th
    ],
)
async def test_the_days_after_a_change_of_time_keep_their_date(
    hass: HomeAssistant,
    mock_instance: Callable[..., None],
    mock_entry: MockConfigEntry,
    no_stream: None,
    freezer: FrozenDateTimeFactory,
    now: str,
    offset_s: int,
    dates: list[str],
) -> None:
    """The answer gives today's offset only: a day after the change starts at midnight on the new clocks. At today's offset, Monday
    26 October 2026 started at 23:00 on Sunday, and Home Assistant wrote "Sunday" twice."""
    freezer.move_to(now)
    await hass.config.async_set_time_zone("Europe/Paris")
    point = recorded(POINT)
    point["server_utc"], point["utc_offset_s"] = int(datetime.fromisoformat(now).timestamp()), offset_s
    point["daily"] = [{**point["daily"][0], "date": day} for day in dates]
    mock_instance(point=point)
    await setup_entry(hass, mock_entry)
    starts = [datetime.fromisoformat(day["datetime"]).astimezone(ZoneInfo("Europe/Paris")) for day in await forecasts(hass, "daily")]
    assert [start.strftime("%Y-%m-%d %H:%M") for start in starts] == [f"{day} 00:00" for day in dates]


@pytest.mark.parametrize(
    ("home", "place", "now"),
    [
        ("Europe/Paris", "Indian/Reunion", "2026-12-31T21:30:00+00:00"),  # already the 1st of January there
        ("Europe/Paris", "Pacific/Noumea", "2028-02-28T22:00:00+00:00"),  # the 29th of February there
        ("Europe/Paris", "America/Martinique", "2026-10-20T10:00:00+00:00"),
        ("Pacific/Tahiti", "Europe/Paris", "2027-03-24T10:00:00+00:00"),
    ],
)
async def test_the_days_of_a_place_with_other_clocks_keep_their_date(
    hass: HomeAssistant,
    mock_instance: Callable[..., None],
    mock_entry: MockConfigEntry,
    no_stream: None,
    freezer: FrozenDateTimeFactory,
    home: str,
    place: str,
    now: str,
) -> None:
    """Home Assistant names a day on its own clocks: midnight in Réunion is 21:00 the day before in Paris, and every day of the place
    had the name of the one before."""
    freezer.move_to(now)
    await hass.config.async_set_time_zone(home)
    moment = datetime.fromisoformat(now)
    there = moment.astimezone(ZoneInfo(place))
    dates = [(there.date() + timedelta(days=i)).isoformat() for i in range(10)]
    point = recorded(POINT)
    point["server_utc"], point["utc_offset_s"] = int(moment.timestamp()), int(there.utcoffset().total_seconds())
    point["daily"] = [{**point["daily"][0], "date": day} for day in dates]
    mock_instance(point=point)
    await setup_entry(hass, mock_entry)
    starts = [datetime.fromisoformat(day["datetime"]).astimezone(ZoneInfo(home)) for day in await forecasts(hass, "daily")]
    assert [start.date().isoformat() for start in starts] == dates


async def test_a_day_has_its_direction_and_its_gust_when_the_instance_gives_them(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None
) -> None:
    point = recorded(POINT)
    point["daily"][0]["wind_deg"], point["daily"][0]["gust_max"] = 225, 91.4
    mock_instance(point=point)
    await setup_entry(hass, mock_entry)
    days = await forecasts(hass, "daily")
    assert days[0]["wind_bearing"] == 225 and days[0]["wind_gust_speed"] == 91.4
    assert days[1].get("wind_bearing") is None and days[1].get("wind_gust_speed") is None  # an answer without them: unknown, not 0


async def test_the_hours_when_the_instance_gives_them(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None
) -> None:
    point = recorded(POINT)
    point["hourly"] = hourly(point["server_utc"], [(14.9, 70.0, 0.4, 61, True), (14.2, 85.0, 1.2, 63, True), (12.0, None, None, 3, False)])
    mock_instance(point=point)
    await setup_entry(hass, mock_entry)
    hours = await forecasts(hass, "hourly")
    assert [hour["temperature"] for hour in hours] == [14.9, 14.2, 12.0]
    assert hours[0]["datetime"] == "2026-11-22T13:00:00+00:00" and hours[0]["condition"] == "rainy"
    assert hours[1]["wind_gust_speed"] == 85.0 and hours[2].get("wind_gust_speed") is None
    assert hours[2]["condition"] == "cloudy"
    # the gust sensor reads the hours first (6 hours), not the short-term forecast
    gust = hass.states.get(GUST)
    assert float(gust.state) == 85.0 and gust.attributes["forecast"] == "hourly" and gust.attributes["horizon_minutes"] == 360


SKY = ("cloud_coverage_low", "cloud_coverage_mid", "cloud_coverage_high", "solar_irradiance")


async def test_the_hours_have_the_clouds_by_level_and_the_light(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None, freezer: FrozenDateTimeFactory
) -> None:
    """A real answer (Lorient, 2026-12-11, 07:15 UTC): every hour has the four keys, each the value of its own hour."""
    point = recorded("point_lorient_2026-12-11.json")
    freezer.move_to(datetime.fromtimestamp(point["server_utc"], tz=UTC))
    mock_instance(point=point)
    await setup_entry(hass, mock_entry)
    hours = await forecasts(hass, "hourly")
    assert len(hours) > len(point["hourly"]) > 24
    sky = point["sky_hourly"]
    for hour, given in zip(hours, point["hourly"], strict=False):  # then the hours of the series (the test after)
        assert [hour[key] for key in SKY[:3]] == [given["cloud_low_pct"], given["cloud_mid_pct"], given["cloud_high_pct"]]
        assert hour[SKY[3]] == sky["shortwave_wm2"][(given["time_utc"] - sky["start_utc"]) // 3600]
    light = [hour["solar_irradiance"] for hour in hours[: len(point["hourly"])]]
    assert max(light) > 0 == min(light)  # the night is a 0 the API gives


async def test_the_hours_go_on_past_three_days_with_what_the_series_know(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None, freezer: FrozenDateTimeFactory
) -> None:
    """The same answer: no hour missing nor twice, each value that of its own hour, and no key the series do not give."""
    point = recorded("point_lorient_2026-12-11.json")
    freezer.move_to(datetime.fromtimestamp(point["server_utc"], tz=UTC))
    mock_instance(point=point)
    await setup_entry(hass, mock_entry)
    hours = await forecasts(hass, "hourly")
    times = [int(datetime.fromisoformat(hour["datetime"]).timestamp()) for hour in hours]
    assert times == list(range(times[0], times[0] + 3600 * len(times), 3600)) and len(times) > 5 * 24
    later = hours[len(point["hourly"]) :]
    fields = {"temperature": ("temp_hourly", "temp_c"), "precipitation": ("rain_hourly", "mm_per_step"), "cloud_coverage_low": ("sky_hourly", "cloud_low_pct"),
              "cloud_coverage_mid": ("sky_hourly", "cloud_mid_pct"), "cloud_coverage_high": ("sky_hourly", "cloud_high_pct"), "solar_irradiance": ("sky_hourly", "shortwave_wm2")}
    for start, hour in zip(times[len(point["hourly"]) :], later, strict=True):
        assert set(hour) <= {"datetime", "condition", *fields}
        for key, (name, field) in fields.items():
            index, values = (start - point[name]["start_utc"]) // 3600, point[name][field]
            assert hour.get(key) == (values[index] if index < len(values) else None), (hour["datetime"], key)
    codes, first = point["code_hourly"]["code"], point["code_hourly"]["start_utc"]
    assert all((hour["condition"] in ("sunny", "clear-night")) == (codes[(start - first) // 3600] in (0, 1))
               for start, hour in zip(times[len(point["hourly"]) :], later, strict=True) if "condition" in hour)


async def test_an_hour_past_three_days_says_only_what_is_known(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None
) -> None:
    """No hour without a temperature, no 0 for a rain or clouds not known; day and night by the sun at the place."""
    point = recorded(POINT)
    point["hourly"] = hourly(point["server_utc"], [(14.0, None, 0.0, 3, True)] * 2)  # 13:00 and 14:00 UTC
    first = point["hourly"][0]["time_utc"]
    point["temp_hourly"] = {"start_utc": first, "interval_minutes": 60, "temp_c": [99.0, 99.0, 12.5, None, 11.0, 10.0], "seams_utc": []}
    point["rain_hourly"] = {"start_utc": first, "interval_minutes": 60, "mm_per_step": [9.0, 9.0, 0.0, 1.0, None]}
    point["code_hourly"] = {"start_utc": first, "interval_minutes": 60, "code": [61, 61, 0, 61, 42, 0]}  # 42: a code without a condition
    point["sky_hourly"] = {"start_utc": first, "interval_minutes": 60, "cloud_low_pct": [9, 9, 0, 50, None, 30], "shortwave_wm2": [9, 9, 200]}
    mock_instance(point=point)
    await setup_entry(hass, mock_entry)
    hours = await forecasts(hass, "hourly")
    assert [hour["temperature"] for hour in hours] == [14.0, 14.0, 12.5, 11.0, 10.0]  # the first two are still those of `hourly`
    assert hours[2:] == [
        {"datetime": "2026-11-22T15:00:00+00:00", "temperature": 12.5, "precipitation": 0.0, "condition": "sunny", "cloud_coverage_low": 0, "solar_irradiance": 200},
        {"datetime": "2026-11-22T17:00:00+00:00", "temperature": 11.0},
        {"datetime": "2026-11-22T18:00:00+00:00", "temperature": 10.0, "condition": "clear-night", "cloud_coverage_low": 30},
    ]


async def test_an_hour_without_the_clouds_by_level_or_the_light_has_no_such_key(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None
) -> None:
    """Not 0, which would be a clear sky or the night; and a 0 the API gives stays one."""
    point = recorded(POINT)
    point["hourly"] = hourly(point["server_utc"], [(14.0, None, 0.0, 3, True)] * 4)
    first = point["hourly"][0]["time_utc"]
    point["hourly"][0].update(cloud_low_pct=0, cloud_mid_pct=40, shortwave_wm2=999.0)
    # The light starts an hour later than the hours, and one of its steps is unknown.
    point["sky_hourly"] = {"start_utc": first + 3600, "interval_minutes": 60, "shortwave_wm2": [312, None, 0]}
    mock_instance(point=point)
    await setup_entry(hass, mock_entry)
    hours = await forecasts(hass, "hourly")
    assert [{key: hour[key] for key in SKY if key in hour} for hour in hours] == [
        {"cloud_coverage_low": 0, "cloud_coverage_mid": 40},
        {"solar_irradiance": 312},
        {},
        {"solar_irradiance": 0},
    ]


@pytest.mark.parametrize("sky", [None, {"interval_minutes": 30, "shortwave_wm2": [312, 280, 250, 200]}])
async def test_without_a_light_series_by_the_hour_there_is_no_light(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None, sky: dict[str, Any] | None
) -> None:
    """An instance from before the series labels the radiation of ``hourly`` by the end of the hour (ADR 0080 of the API): left out rather
    than an hour late. So is a series whose steps are not hours."""
    point = recorded(POINT)
    point["hourly"] = hourly(point["server_utc"], [(14.0, None, 0.0, 3, True)] * 2)
    for hour in point["hourly"]:
        hour.update(shortwave_wm2=300.0, cloud_low_pct=70)
    point["sky_hourly"] = sky and {"start_utc": point["hourly"][0]["time_utc"], **sky}
    mock_instance(point=point)
    await setup_entry(hass, mock_entry)
    hours = await forecasts(hass, "hourly")
    assert all("solar_irradiance" not in hour and hour["cloud_coverage_low"] == 70 for hour in hours)


async def test_the_three_sensors(hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None) -> None:
    mock_instance()
    await setup_entry(hass, mock_entry)
    rain = hass.states.get(RAIN)
    assert float(rain.state) == pytest.approx(0.07) and rain.attributes["unit_of_measurement"] == "mm"
    assert rain.attributes["mm_per_step"] == [0.0, 0.0, 0.03, 0.04] and rain.attributes["interval_minutes"] == 15
    assert rain.attributes["rate_5m_mm_h"] == recorded(POINT)["rain_nowcast"]["rate_5m_mm_h"]
    assert [slot["mm_h"] for slot in rain.attributes["slots"]] == [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.36, 0.48]
    gust = hass.states.get(GUST)
    # no hourly forecast in this answer: the short-term forecast (AROME-PI), 85 km/h at 15:00 UTC
    assert float(gust.state) == 85.0
    assert gust.attributes["forecast"] == "short_term" and gust.attributes["at"] == "2026-11-22T15:00:00+00:00"
    assert gust.attributes["horizon_minutes"] == recorded(POINT)["short_term"]["horizon_minutes"] == 289
    assert "AROME-PI" in gust.attributes["attribution"]
    tide = hass.states.get(TIDE)
    assert tide.state == "2026-11-22T13:24:00+00:00"
    assert tide.attributes["height_m"] == 1.5 and tide.attributes["next_low_tide"] == "2026-11-22T19:32:00+00:00"
    assert "EOT20" in tide.attributes["attribution"]


async def test_inland_the_tide_is_unknown_and_not_asked_again_for_hours(
    hass: HomeAssistant,
    mock_instance: Callable[..., None],
    mock_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    no_stream: None,
) -> None:
    mock_instance(tides={"detail": "No tide here"}, tides_status=404)
    await setup_entry(hass, mock_entry)
    assert hass.states.get(TIDE).state == STATE_UNKNOWN
    assert len(point_calls(aioclient_mock, "/v1/tides")) == 1
    freezer.tick(timedelta(minutes=11))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(point_calls(aioclient_mock)) == 2 and len(point_calls(aioclient_mock, "/v1/tides")) == 1  # the weather again, not the tide


async def test_the_tide_is_asked_from_before_now_for_the_coefficient_of_the_tide_under_way(
    hass: HomeAssistant,
    mock_instance: Callable[..., None],
    mock_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    """The API gives the coefficients of the window asked, which began at the hour under way: that of the tide that falls was never
    there. Eighteen hours before the hour, and the end of the window as it was, two days after it."""
    mock_instance()
    await setup_entry(hass, mock_entry)
    query = point_calls(aioclient_mock, "/v1/tides")[-1].query
    start = datetime.fromisoformat(query["start"]).replace(tzinfo=UTC)
    hour = datetime.fromisoformat(NOW).replace(minute=0, second=0, microsecond=0)
    assert hour - start == timedelta(hours=18)
    assert start + timedelta(days=float(query["days"])) == hour + timedelta(days=2)
    assert query["lat"] == "45.00000"


async def test_an_instance_without_weather_leaves_the_warnings_alone(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None
) -> None:
    mock_instance(point={"detail": "boom"}, point_status=500)
    await setup_entry(hass, mock_entry)
    assert hass.states.get(WEATHER).state == STATE_UNAVAILABLE
    assert hass.states.get(RAIN).state == STATE_UNAVAILABLE
    assert hass.states.get("sensor.vigie_test_maximum_level").state == "none"  # read as usual


async def test_unticking_the_option_keeps_the_warnings_only(
    hass: HomeAssistant, mock_instance: Callable[..., None], aioclient_mock: AiohttpClientMocker, no_stream: None
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Vigie Test",
        unique_id=f"{URL}|45.0000|5.0000",
        data={"url": URL, "latitude": 45.0, "longitude": 5.0},
        options={CONF_WEATHER_AND_CARD: False},
    )
    mock_instance()
    await setup_entry(hass, entry)
    assert hass.states.get(WEATHER) is None and hass.states.get(RAIN) is None
    assert hass.states.get("sensor.vigie_test_maximum_level") is not None
    assert point_calls(aioclient_mock) == [] and point_calls(aioclient_mock, "/v1/tides") == []


async def test_outside_france_no_measured_wind_is_asked(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker, no_stream: None
) -> None:
    mock_instance(point=recorded("point_tokyo_2026-11-22.json"), normals=recorded("normals_tokyo_2026-11-22.json"))
    await setup_entry(hass, mock_entry)
    assert point_calls(aioclient_mock, "/v1/climate/normals") and point_calls(aioclient_mock, "/v1/stations/wind") == []
    assert mock_entry.runtime_data.weather.data.station_wind is None
    assert hass.states.get(WEATHER).attributes["attribution"].startswith("Weather data by Open-Meteo")


async def test_in_france_the_nearest_station_is_kept(
    hass: HomeAssistant, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker, no_stream: None
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    station = biarritz_entry.runtime_data.weather.data.station_wind
    assert station["name"] == "BIARRITZ-PAYS-BASQUE" and station["distance_km"] == pytest.approx(2.4, abs=0.1)
    assert station["wind_speed_kmh"] == 43.6 and "Météo-France" in station["attribution"]
    bbox = point_calls(aioclient_mock, "/v1/stations/wind")[-1].query["bbox"]
    assert bbox == "-1.860,43.180,-1.260,43.780"


def test_the_conditions_of_the_codes() -> None:
    assert condition_of(0, True) == "sunny" and condition_of(0, False) == "clear-night" and condition_of(1, None) == "sunny"
    assert condition_of(65, True) == "pouring" and condition_of(95, False) == "lightning-rainy" and condition_of(45, True) == "fog"
    assert condition_of(4, True) is None and condition_of(None, True) is None and condition_of(True, True) is None


def test_a_missing_step_makes_the_rain_unknown_never_zero() -> None:
    point = deepcopy(recorded(POINT))
    point["rain_nowcast"]["mm_per_step"] = [0.0, None, 0.1, 0.0]
    assert rain_next_hour(point) is None
    point["rain_nowcast"]["mm_per_step"] = None
    assert rain_next_hour(point) is None
    assert rain_next_hour({"rain_nowcast": None}) is None


def test_a_half_hour_is_not_the_rain_of_the_hour() -> None:
    """In Martinique and Guadeloupe the API gives only the next half hour (Météo-France's radar extended by Vigie, ADR 0050 of
    the API): the rain of the hour stays unknown, never the half hour counted as an hour, and no slots are made of six rates."""
    point = deepcopy(recorded(POINT))
    point["rain_nowcast"].update({"horizon_minutes": 30, "interval_minutes": 15, "mm_per_step": [0.65, 0.42], "rate_5m_mm_h": [0.0, 2.8, 5.04, 5.04, 0.0, 0.0]})
    assert rain_next_hour(point) is None
    assert rain_slots(point) is None
    point["rain_nowcast"]["horizon_minutes"] = 60
    point["rain_nowcast"]["mm_per_step"] = [0.65, 0.42, 0.0, 0.0]
    assert rain_next_hour(point) == 1.07


def test_no_gust_is_made_from_the_mean_wind() -> None:
    point = deepcopy(recorded(POINT))
    point["short_term"] = None
    assert strongest_gust(point, 1_795_353_120) is None


def test_the_spots_near_a_place_nearest_first() -> None:
    spots = nearby_spots(recorded(SPOTS), BIARRITZ["latitude"], BIARRITZ["longitude"])
    assert spots[0]["id"] == "biarritz-grande-plage" and spots[0]["distance_km"] == 0.5
    assert len(spots) == 12 and all(a["distance_km"] <= b["distance_km"] for a, b in zip(spots, spots[1:], strict=False))
    assert nearby_spots(recorded(SPOTS), 45.76, 4.84) == []  # Lyon: no spot within 60 km


def test_the_nine_slots_of_the_former_meteo_france_api() -> None:
    """Twelve 5-minute rates (PIAF, recorded in Biarritz) give 5-minute slots for the first half hour, then 10-minute slots
    that keep the stronger of their two rates; the first slot starts at the current 5 minutes of the answer's clock."""
    point = deepcopy(recorded(POINT))
    point["rain_nowcast"]["rate_5m_mm_h"] = [0.0, 1.2, 0.0, 0.0, 0.0, 0.0, 0.5, 2.0, 0.36, 0.0, 0.0, 0.48]
    slots = rain_slots(point)
    assert slots is not None and [(slot["minutes"], slot["mm_h"]) for slot in slots] == [
        (5, 0.0), (5, 1.2), (5, 0.0), (5, 0.0), (5, 0.0), (5, 0.0), (10, 2.0), (10, 0.36), (10, 0.48)
    ]
    first = point["server_utc"] // 300 * 300
    assert slots[0]["start"] == datetime.fromtimestamp(first, tz=UTC).isoformat()
    assert slots[6]["start"] == datetime.fromtimestamp(first + 1800, tz=UTC).isoformat()


def test_the_slots_start_at_the_start_the_api_gives() -> None:
    """With ``rain_nowcast.start_utc`` (the 5-minute boundary at which the API read the rain) the first slot starts there, even
    when ``server_utc`` has passed the next boundary since."""
    point = deepcopy(recorded(POINT))
    start = point["server_utc"] // 300 * 300 - 300
    point["rain_nowcast"]["start_utc"] = start
    slots = rain_slots(point)
    assert slots is not None
    assert slots[0]["start"] == datetime.fromtimestamp(start, tz=UTC).isoformat()
    assert slots[8]["start"] == datetime.fromtimestamp(start + 3000, tz=UTC).isoformat()


def _with_radar(point: dict[str, Any], wet: bool, at_mm_h: float, near_mm_h: float) -> dict[str, Any]:
    """The answer with the rain of now the API read on the radar (ADR 0082 of the API), at the time of the answer."""
    point["rain_nowcast"]["start_utc"] = point["server_utc"] // 300 * 300
    point["rain_nowcast"].update(
        wet_now=wet, wet_now_source="radar", radar_utc=point["server_utc"] // 300 * 300, radar_mm_h=at_mm_h, radar_near_mm_h=near_mm_h
    )
    return point


def test_the_rain_the_radar_measures_now_is_the_first_slot() -> None:
    """The shower of 2026-12-13: PIAF, a forecast made a quarter of an hour before, says dry now; the radar measures 0.5 mm/h on
    the place and 1 mm/h within 1 km. The first slot (the 5 minutes of now) is the radar's, the strongest class of the place
    and of 1 km around it, as the API reads it for the weather of now (ADR 0101 of the API); the others stay PIAF's."""
    point = deepcopy(recorded(POINT))
    point["rain_nowcast"]["rate_5m_mm_h"] = [0.0] * 6 + [0.24] + [0.0] * 5
    slots = rain_slots(_with_radar(point, True, 0.5, 1.0))
    assert slots is not None and [slot["mm_h"] for slot in slots] == [1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.24, 0.0, 0.0]
    # A trace on the place beside a heavy shower within 1 km is the shower, as the code of now says it (it was 0.2, light rain).
    assert rain_slots(_with_radar(deepcopy(point), True, 0.1, 16.0))[0]["mm_h"] == 16.0  # type: ignore[index]
    assert rain_slots(_with_radar(deepcopy(point), True, 2.0, 0.5))[0]["mm_h"] == 2.0  # type: ignore[index]  # the place, when stronger
    # Rain only within 1 km: the strongest there; the lightest class alone (0.1) is still "Pluie faible" (0.2), never "Temps sec".
    assert rain_slots(_with_radar(deepcopy(point), True, 0.0, 0.5))[0]["mm_h"] == 0.5  # type: ignore[index]
    assert rain_slots(_with_radar(deepcopy(point), True, 0.1, 0.1))[0]["mm_h"] == 0.2  # type: ignore[index]


def test_a_shower_close_by_leaves_the_forecasts_first_slot() -> None:
    """It rains by the forecast's step of now with a shower measured within 5 km, not on the place (ADR 0100 of the API): the
    radar measured no rain there, so the first slot stays the forecast's step."""
    point = deepcopy(recorded(POINT))
    point["rain_nowcast"]["rate_5m_mm_h"] = [3.0] + [0.0] * 11
    point = _with_radar(point, True, 0.0, 0.0)
    point["rain_nowcast"]["radar_far_mm_h"] = 2.0
    assert measured_rate_now(point["rain_nowcast"]) is None
    slots = rain_slots(point)
    assert slots is not None and slots[0]["mm_h"] == 3.0
    assert rain_slots(_with_radar(deepcopy(point), True, 0.0, 0.1))[0]["mm_h"] == 3.0  # type: ignore[index]  # under 0.5 within 1 km


def test_no_rain_measured_now_makes_the_first_slot_dry() -> None:
    point = deepcopy(recorded(POINT))
    point["rain_nowcast"]["rate_5m_mm_h"] = [1.2] * 12
    slots = rain_slots(_with_radar(point, False, 0.0, 0.1))
    assert slots is not None and slots[0]["mm_h"] == 0.0 and slots[1]["mm_h"] == 1.2


def test_the_radar_is_left_out_when_the_first_slot_is_not_now_or_was_not_read() -> None:
    point = _with_radar(deepcopy(recorded(POINT)), True, 2.0, 2.0)
    point["rain_nowcast"]["rate_5m_mm_h"] = [0.0] * 12
    point["rain_nowcast"]["start_utc"] -= 300  # the answer was made after the first slot: that slot is not now
    assert rain_slots(point)[0]["mm_h"] == 0.0  # type: ignore[index]
    assert measured_rate_now({"wet_now": True, "wet_now_source": "forecast"}) is None  # the forecast's own step stands
    assert measured_rate_now({"wet_now": None, "wet_now_source": None}) is None
    assert measured_rate_now(None) is None


def test_no_slots_without_the_twelve_rates() -> None:
    """Outside metropolitan France (Tokyo) the API gives no 5-minute rates: no slots, never a dry hour made up."""
    assert rain_slots(recorded("point_tokyo_2026-11-22.json")) is None
    point = deepcopy(recorded(POINT))
    point["rain_nowcast"]["rate_5m_mm_h"][3] = None
    assert rain_slots(point) is None
    point["rain_nowcast"]["rate_5m_mm_h"] = [0.0] * 11
    assert rain_slots(point) is None
    assert rain_slots(None) is None

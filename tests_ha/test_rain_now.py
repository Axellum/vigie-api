"""The rain of now, read again every 5 minutes between two reads of the weather (``with_rain_of_now``).

The API says whether it rains now from its latest radar image (its ADR 0082), a new one every 5 minutes. Read with the weather
every 10 minutes at any minute, a shower of 5 to 10 minutes was shown after it had passed (2026-12-20). ``/v1/rain/soon`` is now
read at 3 min 30 s past each 5-minute boundary, just after the image of those 5 minutes is out, without moving the reads of
``/v1/point``. The weather is the recorded answer for Biarritz (served at 13:11:09 UTC on 2026-11-22); the clock is frozen just
after it.
"""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.vigie.rain_now import weather_code_of_now
from custom_components.vigie.weather_data import reads_rain_every_5_minutes, with_rain_of_now

from .conftest import POINT, recorded, setup_entry
from .payloads import rain_soon, rain_soon_place


@pytest.fixture(autouse=True)
def at_the_first_second(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without the second drawn for each installation (`test_retry_later.py`): the reads are at 3 min 30 s."""
    monkeypatch.setattr("custom_components.vigie.weather_data.RAIN_NOW_SPREAD_S", 0)


NOW = "2026-11-22T13:12:00+00:00"  # just after the recorded answer
RAIN_READ = "2026-11-22T13:13:30+00:00"  # the first time the rain of now is due: 3 min 30 s past 13:10
RAIN_READ_UTC = 1795353210  # the same, in UTC epoch seconds
WEATHER = "weather.vigie_test"
RAIN = "sensor.vigie_test_rain_in_the_next_hour"


@pytest.fixture(autouse=True)
def _frozen(freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to(NOW)


def calls(aioclient_mock: AiohttpClientMocker, path: str) -> list[Any]:
    return [call[1] for call in aioclient_mock.mock_calls if call[1].path == path]


def place(at: int = RAIN_READ_UTC, **kwargs: Any) -> dict[str, Any]:
    return rain_soon_place(at, **kwargs)


def answer(at: int = RAIN_READ_UTC, **kwargs: Any) -> dict[str, Any]:
    return rain_soon(at, **kwargs)


async def at(hass: HomeAssistant, freezer: FrozenDateTimeFactory, when: str) -> None:
    freezer.move_to(when)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_the_rain_of_now_is_read_every_5_minutes_just_after_each_radar_image(
    hass: HomeAssistant,
    mock_instance: Callable[..., None],
    mock_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    no_stream: None,
) -> None:
    mock_instance(rain_soon=answer())
    await setup_entry(hass, mock_entry)
    assert not calls(aioclient_mock, "/v1/rain/soon")
    await at(hass, freezer, "2026-11-22T13:13:29+00:00")
    assert not calls(aioclient_mock, "/v1/rain/soon")  # the image of 13:05-13:10 may not be out yet
    await at(hass, freezer, RAIN_READ)
    assert len(calls(aioclient_mock, "/v1/rain/soon")) == 1
    assert calls(aioclient_mock, "/v1/rain/soon")[0].query["at"] == "45.00000,5.00000"
    await at(hass, freezer, "2026-11-22T13:16:00+00:00")
    assert len(calls(aioclient_mock, "/v1/rain/soon")) == 1
    await at(hass, freezer, "2026-11-22T13:18:30+00:00")  # the next image, 5 minutes later
    assert len(calls(aioclient_mock, "/v1/rain/soon")) == 2


async def test_the_sensor_and_the_weather_take_the_rain_of_now(
    hass: HomeAssistant,
    mock_instance: Callable[..., None],
    mock_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    no_stream: None,
) -> None:
    mock_instance(rain_soon=answer())
    await setup_entry(hass, mock_entry)
    assert hass.states.get(WEATHER).state == "sunny" and hass.states.get(RAIN).attributes["wet_now"] is None
    before = hass.states.get(RAIN).attributes["mm_per_step"]
    await at(hass, freezer, RAIN_READ)
    rain = hass.states.get(RAIN)
    assert rain.attributes["wet_now"] is True and rain.attributes["wet_now_source"] == "radar" and rain.attributes["radar_mm_h"] == 4.0
    assert rain.attributes["start_utc"] == RAIN_READ_UTC // 300 * 300 and rain.attributes["rate_5m_mm_h"] == [0.0] * 12
    assert rain.attributes["slots"][0]["mm_h"] == 4.0  # the first slot is the radar's, as with a read of the weather
    assert rain.attributes["mm_per_step"] == before  # the quarter hours stay the weather's read
    weather = hass.states.get(WEATHER)
    assert weather.state == "rainy"  # the code the radar sets: 63, moderate rain
    assert weather.attributes["temperature"] == 15.1  # the rest is the weather's read


async def test_the_reads_of_the_weather_keep_their_10_minutes(
    hass: HomeAssistant,
    mock_instance: Callable[..., None],
    mock_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    no_stream: None,
) -> None:
    mock_instance(rain_soon=answer())
    await setup_entry(hass, mock_entry)
    await at(hass, freezer, RAIN_READ)
    await at(hass, freezer, "2026-11-22T13:18:31+00:00")
    assert len(calls(aioclient_mock, "/v1/rain/soon")) == 2 and len(calls(aioclient_mock, "/v1/point")) == 1
    # 10 minutes after the first read of the weather, not 10 minutes after the last read of the rain
    await at(hass, freezer, "2026-11-22T13:22:10+00:00")
    assert len(calls(aioclient_mock, "/v1/point")) == 2


async def test_where_the_rain_is_not_given_by_5_minutes_nothing_more_is_asked(
    hass: HomeAssistant,
    mock_instance: Callable[..., None],
    mock_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    no_stream: None,
) -> None:
    point = recorded(POINT)
    del point["rain_nowcast"]["rate_5m_mm_h"]  # rain by the quarter hour (Open-Meteo, outside France)
    mock_instance(point=point, rain_soon=answer())
    await setup_entry(hass, mock_entry)
    await at(hass, freezer, RAIN_READ)
    assert not calls(aioclient_mock, "/v1/rain/soon")


async def test_a_rain_of_now_that_fails_changes_nothing(
    hass: HomeAssistant,
    mock_instance: Callable[..., None],
    mock_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    no_stream: None,
) -> None:
    mock_instance(rain_soon={"detail": "busy"}, rain_soon_status=503)
    await setup_entry(hass, mock_entry)
    before = hass.states.get(RAIN)
    await at(hass, freezer, RAIN_READ)
    assert len(calls(aioclient_mock, "/v1/rain/soon")) == 1
    after = hass.states.get(RAIN)
    assert after.state == before.state and after.attributes == before.attributes
    assert hass.states.get(WEATHER).state == "sunny"


def test_the_steps_of_now_and_the_time_are_taken_from_a_later_answer_and_nothing_else() -> None:
    point = recorded(POINT)
    kept = deepcopy(point)
    newer = with_rain_of_now(point, answer())
    assert newer is not None
    nowcast = newer["rain_nowcast"]
    assert nowcast["wet_now"] is True and nowcast["wet_now_source"] == "radar" and nowcast["radar_utc"] == RAIN_READ_UTC // 300 * 300
    assert nowcast["start_utc"] == RAIN_READ_UTC // 300 * 300 and nowcast["rate_5m_mm_h"] == [0.0] * 12
    assert nowcast["mm_per_step"] == point["rain_nowcast"]["mm_per_step"] and nowcast["max_mm_h"] == point["rain_nowcast"]["max_mm_h"]
    assert newer["server_utc"] == RAIN_READ_UTC
    assert newer["current"]["weather_code"] == 63 and newer["current"]["model_weather_code"] == 1
    assert newer["current"]["temp_c"] == point["current"]["temp_c"] and newer["daily"] == point["daily"]
    assert point == kept  # the read of the weather is not changed in place


def test_an_answer_not_later_not_read_or_not_of_the_route_is_not_taken() -> None:
    point = recorded(POINT)
    assert with_rain_of_now(point, answer(point["server_utc"])) is None  # the same time
    assert with_rain_of_now(point, answer(point["server_utc"] - 300)) is None  # older
    assert with_rain_of_now(point, answer(status="unknown")) is None
    assert with_rain_of_now(point, {"detail": "busy"}) is None
    assert with_rain_of_now(point, ["not", "an", "answer"]) is None
    del point["rain_nowcast"]
    assert with_rain_of_now(point, answer()) is None


@pytest.mark.parametrize(
    ("current", "now", "expected"),
    [
        ({"weather_code": 1, "temp_c": 15.1}, place(), (63, 1)),  # rain measured where the model had none
        ({"weather_code": 2, "temp_c": 15.1}, place(at_mm_h=0.0, near_mm_h=1.0), (61, 2)),  # measured within 1 km only: its rate
        ({"weather_code": 3, "temp_c": 15.1}, place(at_mm_h=8.0), (65, 3)),
        ({"weather_code": 3, "temp_c": 0.2}, place(), (73, 3)),  # snow below 0.5 deg C
        ({"weather_code": 80, "temp_c": 15.1}, place(), (81, 80)),  # the model's showers, at the intensity measured (ADR 0101)
        ({"weather_code": 95, "temp_c": 15.1}, place(), (95, None)),  # the model's thunderstorm is kept
        ({"weather_code": 61, "temp_c": 15.1}, place(wet=False, at_mm_h=0.0, near_mm_h=0.0), (3, 61)),  # nothing within 1 km
        ({"weather_code": 61, "temp_c": 15.1}, place(wet=False, at_mm_h=0.0, near_mm_h=0.2), (61, None)),  # a trace near: kept
        ({"weather_code": 63, "model_weather_code": 1, "temp_c": 15.1}, place(wet=False, at_mm_h=0.0, near_mm_h=0.0), (1, None)),  # the model's again
        ({"weather_code": 61, "temp_c": 15.1}, place(source="forecast"), (61, None)),  # no radar: the model's
        ({"weather_code": None, "temp_c": 15.1}, place(), (None, None)),
    ],
)
def test_the_weather_code_of_now_is_set_as_the_api_sets_it(
    current: dict[str, Any], now: dict[str, Any], expected: tuple[int | None, int | None]
) -> None:
    assert weather_code_of_now(current, now) == expected


# A shower measured within 5 km, not on the place, with the forecast's step of now wet: the API says it rains (ADR 0100 of the API).
CLOSE_BY = {"wet": True, "at_mm_h": 0.0, "near_mm_h": 0.0, "far_mm_h": 4.0}


@pytest.mark.parametrize(
    ("current", "now", "expected"),
    [
        ({"weather_code": 3, "temp_c": 15.1}, place(**CLOSE_BY, rates=[0.36] + [0.0] * 11), (61, 3)),  # the forecast's rate
        ({"weather_code": 3, "temp_c": 15.1}, place(**CLOSE_BY, rates=[3.0] + [0.0] * 11), (63, 3)),
        ({"weather_code": 61, "temp_c": 15.1}, place(**CLOSE_BY, rates=[0.36] + [0.0] * 11), (61, None)),  # rain now: not overcast
        ({"weather_code": 61, "temp_c": 15.1}, place(wet=False, at_mm_h=0.0, near_mm_h=0.0, far_mm_h=4.0), (3, 61)),  # forecast dry
    ],
)
def test_the_weather_code_of_a_shower_close_by_is_the_forecasts_rain(
    current: dict[str, Any], now: dict[str, Any], expected: tuple[int | None, int | None]
) -> None:
    assert weather_code_of_now(current, now, RAIN_READ_UTC) == expected
    newer = with_rain_of_now(recorded(POINT), {**answer(), "places": [now]})
    assert newer is not None and newer["rain_nowcast"]["radar_far_mm_h"] == now["radar_far_mm_h"]


def test_the_forecasts_step_of_now_is_the_one_that_holds_the_time_of_the_answer() -> None:
    """The steps start at the boundary the API read them at: an answer made 10 minutes later has its now in the third step."""
    later = {**place(**CLOSE_BY, rates=[0.0, 0.0, 3.0] + [0.0] * 9), "start_utc": RAIN_READ_UTC // 300 * 300 - 600}
    assert weather_code_of_now({"weather_code": 3, "temp_c": 15.1}, later, RAIN_READ_UTC) == (63, 3)
    assert weather_code_of_now({"weather_code": 3, "temp_c": 15.1}, later, RAIN_READ_UTC + 300) == (61, 3)  # past the steps' wet one
    assert weather_code_of_now({"weather_code": 3, "temp_c": 15.1}, later) == (61, 3)  # without the time: the lightest rain


def test_a_shower_close_by_read_between_two_reads_of_the_weather_takes_the_forecasts_rain() -> None:
    newer = with_rain_of_now(recorded(POINT), answer(**CLOSE_BY, rates=[3.0] + [0.0] * 11))
    assert newer is not None
    assert newer["current"]["weather_code"] == 63 and newer["current"]["model_weather_code"] == 1  # the step of the answer's time


# A heavy shower measured on the place (the class of 16 to 32 mm/h), as on 2026-12-20 at 16:45 (Paris time), where the model said a
# slight rain: the intensity is the radar's (ADR 0101 of the API).
HEAVY = {"wet": True, "at_mm_h": 16.0, "near_mm_h": 16.0, "far_mm_h": 16.0}


@pytest.mark.parametrize(
    ("current", "now", "expected"),
    [
        ({"weather_code": 61, "temp_c": 9.0}, place(**HEAVY, rates=[2.0] + [0.0] * 11), (65, 61)),
        ({"weather_code": 80, "temp_c": 9.0}, place(**HEAVY), (82, 80)),  # showers stay showers
        ({"weather_code": 65, "temp_c": 9.0}, place(at_mm_h=0.5, near_mm_h=1.0), (61, 65)),  # a slight rain measured
        ({"weather_code": 61, "temp_c": 9.0}, place(), (63, 61)),  # 4 mm/h: moderate
        ({"weather_code": 61, "temp_c": 9.0}, place(at_mm_h=2.0, near_mm_h=2.0), (63, 61)),  # moderate from 2 mm/h
        ({"weather_code": 63, "temp_c": 9.0}, place(at_mm_h=1.0, near_mm_h=1.0), (61, 63)),  # slight below
        ({"weather_code": 81, "temp_c": 9.0}, place(at_mm_h=8.0, near_mm_h=8.0), (82, 81)),  # heavy from 8 mm/h
        ({"weather_code": 65, "temp_c": 9.0}, place(at_mm_h=0.1, near_mm_h=16.0), (65, None)),  # the strongest within 1 km
        ({"weather_code": 61, "temp_c": 9.0}, place(at_mm_h=0.1, near_mm_h=16.0), (65, 61)),
        ({"weather_code": 53, "temp_c": 9.0}, place(**HEAVY), (65, 53)),  # a heavy rate is not drizzle
        ({"weather_code": 53, "temp_c": 9.0}, place(at_mm_h=0.5, near_mm_h=1.0), (53, None)),  # a slight one may be: kept
        ({"weather_code": 95, "temp_c": 9.0}, place(**HEAVY), (95, None)),  # a thunderstorm stays the model's
        ({"weather_code": 75, "temp_c": -2.0}, place(**HEAVY), (75, None)),  # and snow
        ({"weather_code": 66, "temp_c": 0.2}, place(**HEAVY), (66, None)),  # and freezing rain
        ({"weather_code": 61, "temp_c": 9.0}, place(**CLOSE_BY, rates=[2.0] + [0.0] * 11), (61, None)),  # nothing within 1 km
        ({"weather_code": 65, "temp_c": 9.0}, place(**CLOSE_BY, rates=[0.36] + [0.0] * 11), (65, None)),
    ],
)
def test_the_intensity_of_the_models_rain_is_the_radars_where_it_measures_rain(
    current: dict[str, Any], now: dict[str, Any], expected: tuple[int | None, int | None]
) -> None:
    assert weather_code_of_now(current, now, RAIN_READ_UTC) == expected


async def test_the_weather_says_pouring_under_a_heavy_shower_the_model_has_as_slight(
    hass: HomeAssistant,
    mock_instance: Callable[..., None],
    mock_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    no_stream: None,
) -> None:
    point = recorded(POINT)
    point["current"] = {**point["current"], "weather_code": 61}
    mock_instance(point=point, rain_soon=answer(**HEAVY, rates=[2.0] + [0.0] * 11))
    await setup_entry(hass, mock_entry)
    assert hass.states.get(WEATHER).state == "rainy"  # the model's slight rain
    await at(hass, freezer, RAIN_READ)
    assert hass.states.get(RAIN).attributes["radar_mm_h"] == 16.0
    assert hass.states.get(WEATHER).state == "pouring"  # 65, heavy rain


def test_the_rain_is_read_again_only_where_it_is_given_by_5_minutes() -> None:
    point = recorded(POINT)
    assert reads_rain_every_5_minutes(point)
    del point["rain_nowcast"]["rate_5m_mm_h"]
    assert not reads_rain_every_5_minutes(point)
    assert not reads_rain_every_5_minutes(None)

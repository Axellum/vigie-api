"""The commands the dashboard card asks its data with (``vigie/card/entries``, ``vigie/card/data``, ``vigie/card/spots``)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.vigie.const import CONF_WEATHER_AND_CARD, DOMAIN

from .conftest import SPOT, recorded, setup_entry
from .payloads import URL, forest_fire, response, vigilance


@pytest.fixture(autouse=True)
def _frozen(freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-11-22T13:12:00+00:00")


async def ask(hass_ws_client: WebSocketGenerator, hass: HomeAssistant, message: dict[str, Any]) -> dict[str, Any]:
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(message)
    return await client.receive_json()


async def test_the_entries_for_the_editor(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/entries"})
    assert answer["success"] and answer["result"] == [{"entry_id": biarritz_entry.entry_id, "title": "Vigie Biarritz", "weather_and_card": True}]


async def test_the_data_of_the_card(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    mock_instance(response([vigilance("meteofrance:64:wind", source="meteofrance", phenomenon="wind", level="YELLOW", area="Pyrénées-Atlantiques")]))
    await setup_entry(hass, biarritz_entry)
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/data", "spot": SPOT})
    assert answer["success"]
    data = answer["result"]
    assert data["entry_id"] == biarritz_entry.entry_id and data["title"] == "Vigie Biarritz"
    assert data["point"]["current"]["temp_c"] == 15.1 and data["tides"]["model"] == "EOT20"
    assert data["normals"]["status"] == "available" and data["station_wind"]["name"] == "BIARRITZ-PAYS-BASQUE"
    warnings = data["warnings"]
    assert warnings["max_level"] == "yellow" and [v["phenomenon"] for v in warnings["vigilances"]] == ["wind"]
    assert warnings["vigilances"][0]["area"] == "Pyrénées-Atlantiques" and "onset" in warnings["vigilances"][0]
    assert data["earthquakes"]["count"] == 0 and data["earthquakes"]["earthquakes"] == []
    assert data["spot"]["id"] == SPOT and data["activities"]["spot"]["id"] == SPOT
    assert data["activities"] == recorded(f"activities_{SPOT}_2026-11-22.json")
    # a second ask within 30 minutes does not read the verdicts again
    await ask(hass_ws_client, hass, {"type": "vigie/card/data", "spot": SPOT})
    assert len([call for call in aioclient_mock.mock_calls if call[1].path == f"/v1/activities/{SPOT}"]) == 1


async def test_the_forest_fire_danger_goes_to_the_card_and_is_read_once_an_hour(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/data"}))["result"]
    assert data["forest_fire"] == recorded("forestfire_biarritz_2026-11-22.json")  # November: out of season, as it came
    assert data["forest_fire"]["status"] == "out_of_season"
    # In season: the next reads of the weather keep the answer for an hour, then read it again.
    mock_instance(forest_fire=forest_fire(2, 1))
    weather = biarritz_entry.runtime_data.weather
    for _ in range(5):
        await weather.async_refresh()
    assert not [call for call in aioclient_mock.mock_calls if call[1].path == "/v1/forest-fire"]
    weather._forest_fire.read_at -= 3601  # an hour later
    await weather.async_refresh()
    assert len([call for call in aioclient_mock.mock_calls if call[1].path == "/v1/forest-fire"]) == 1
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/data"}))["result"]
    assert data["forest_fire"]["day1"] == {"level": 2, "label": "moderate"} and data["forest_fire"]["department"]["name"] == "Aude"


async def test_an_instance_without_the_forest_fire_route_gives_none(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None
) -> None:
    mock_instance(forest_fire={"detail": "Not Found"}, forest_fire_status=404)
    await setup_entry(hass, biarritz_entry)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/data"}))["result"]
    assert data["forest_fire"] is None and data["point"]["current"]["temp_c"] == 15.1  # the rest of the card is there


async def test_no_forest_fire_is_asked_outside_france(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker, no_stream: None,
) -> None:
    mock_instance(normals=recorded("normals_tokyo_2026-11-22.json"))
    await setup_entry(hass, biarritz_entry)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/data"}))["result"]
    assert data["forest_fire"] is None
    assert not [call for call in aioclient_mock.mock_calls if call[1].path == "/v1/forest-fire"]


async def test_the_pollen_index_and_the_soil_go_to_the_card_each_at_its_pace(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/data"}))["result"]
    assert data["pollen_index"] == recorded("pollenindex_biarritz_2026-11-29.json") and data["pollen_index"]["commune"]["code"] == "64122"
    assert data["soil_moisture"] == recorded("soilmoisture_biarritz_2026-11-29.json") and data["soil_moisture"]["sswi_class"] == "very_dry"
    assert data["sargassum_gases"] == recorded("sargassumgases_le-robert_2026-11-28.json")
    mock_instance()
    weather = biarritz_entry.runtime_data.weather
    weather._pollen_index.read_at -= 3601  # an hour later: the pollens again, not the soil (every 3 hours)
    await weather.async_refresh()
    paths = [call[1].path for call in aioclient_mock.mock_calls]
    assert paths.count("/v1/pollen-index") == 1 and "/v1/soil-moisture" not in paths


async def test_an_instance_without_the_pollen_and_soil_routes_gives_none(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None
) -> None:
    mock_instance(
        pollen_index={"detail": "Not Found"}, pollen_index_status=404, soil_moisture={"detail": "Not Found"}, soil_moisture_status=404,
        sargassum_gases={"detail": "Not Found"}, sargassum_gases_status=404,
    )
    await setup_entry(hass, biarritz_entry)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/data"}))["result"]
    assert data["pollen_index"] is None and data["soil_moisture"] is None and data["forest_fire"] is not None
    assert data["sargassum_gases"] is None


async def test_what_the_station_measured_yesterday_goes_to_the_card(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    """Asked with one day, every 3 hours, where the normals cover the place; an instance without the route gives none."""
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/data"}))["result"]
    assert data["climate_recent"] == recorded("climaterecent_biarritz_2026-11-29.json")
    asked = [call for call in aioclient_mock.mock_calls if call[1].path == "/v1/climate/recent"]
    assert len(asked) == 1 and asked[0][1].query.get("days") == "1"
    mock_instance()
    weather = biarritz_entry.runtime_data.weather
    weather._pollen_index.read_at -= 3601  # an hour later: not yet the station again
    await weather.async_refresh()
    assert "/v1/climate/recent" not in [call[1].path for call in aioclient_mock.mock_calls]


async def test_an_instance_without_the_station_days_gives_none(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None
) -> None:
    mock_instance(climate_recent={"detail": "Not Found"}, climate_recent_status=404)
    await setup_entry(hass, biarritz_entry)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/data"}))["result"]
    assert data["climate_recent"] is None and data["soil_moisture"] is not None


async def test_auto_takes_the_nearest_spot_and_a_far_spot_is_refused(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    mock_instance()
    aioclient_mock.get(f"{URL}/v1/activities/biarritz-grande-plage", status=404, json={"detail": "not found"})
    await setup_entry(hass, biarritz_entry)
    auto = (await ask(hass_ws_client, hass, {"type": "vigie/card/data", "spot": "auto"}))["result"]
    assert auto["spot"]["id"] == "biarritz-grande-plage" and auto["activities"] is None  # the instance had nothing for it
    far = (await ask(hass_ws_client, hass, {"type": "vigie/card/data", "spot": "trevou-treguignec-plage-de-trestel"}))["result"]
    assert far["spot"] is None and far["activities"] is None  # in Brittany: not a spot of this place, not read
    assert not [call for call in aioclient_mock.mock_calls if "trestel" in call[1].path]


async def test_no_spot_inland(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None
) -> None:
    mock_instance()
    await setup_entry(hass, mock_entry)
    assert (await ask(hass_ws_client, hass, {"type": "vigie/card/spots", "entry_id": mock_entry.entry_id}))["result"] == []
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/data", "spot": "auto"}))["result"]
    assert data["spot"] is None and data["activities"] is None


async def test_the_spots_for_the_editor(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    spots = (await ask(hass_ws_client, hass, {"type": "vigie/card/spots"}))["result"]
    assert spots[0] == {"id": "biarritz-grande-plage", "name": spots[0]["name"], "place": "Biarritz", "distance_km": 0.5}
    assert SPOT in [spot["id"] for spot in spots]


async def test_an_entry_without_the_option_says_so(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], no_stream: None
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
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/data", "entry_id": entry.entry_id})
    assert not answer["success"] and answer["error"]["code"] == "weather_off"
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/data", "entry_id": "nope"})
    assert not answer["success"] and said(answer) == ("not_found", "entry_gone")
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/data"})  # the card as the picker adds it, without an entry
    assert not answer["success"] and answer["error"]["code"] == "weather_off"
    entries = (await ask(hass_ws_client, hass, {"type": "vigie/card/entries"}))["result"]
    assert entries == [{"entry_id": entry.entry_id, "title": "Vigie Test", "weather_and_card": False}]


def said(answer: dict[str, Any]) -> tuple[str, str | None]:
    """The code of a refusal, that every card knows, and the reason beside it."""
    return answer["error"]["code"], answer["error"].get("translation_key")


async def test_an_entry_not_loaded_yet_is_not_said_missing(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None
) -> None:
    """The instance does not answer when Home Assistant starts: the entry is there, Home Assistant tries again."""
    mock_instance(status=500)
    await setup_entry(hass, biarritz_entry)
    assert biarritz_entry.state is ConfigEntryState.SETUP_RETRY
    for chosen in ({}, {"entry_id": biarritz_entry.entry_id}):
        answer = await ask(hass_ws_client, hass, {"type": "vigie/card/data", **chosen})
        assert not answer["success"] and said(answer) == ("not_found", "entry_waiting")
        answer = await ask(hass_ws_client, hass, {"type": "vigie/card/data_at", "lat": 43.5, "lon": -1.5, **chosen})
        assert not answer["success"] and said(answer) == ("not_found", "entry_waiting")
    await hass.config_entries.async_set_disabled_by(biarritz_entry.entry_id, ConfigEntryDisabler.USER)
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/data", "entry_id": biarritz_entry.entry_id})
    assert not answer["success"] and said(answer) == ("not_found", "entry_off")
    await hass.config_entries.async_remove(biarritz_entry.entry_id)
    for chosen in ({}, {"entry_id": biarritz_entry.entry_id}):  # no place left to choose
        answer = await ask(hass_ws_client, hass, {"type": "vigie/card/data", **chosen})
        assert not answer["success"] and said(answer) == ("not_found", None)

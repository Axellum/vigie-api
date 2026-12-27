"""The places kept from the card's Map page (ADR 0081): written, read and followed by every open card like the beaches kept with
a star (``vigie/card/saved_places``), and the card's data for another point than the place (``vigie/card/data_at``).

The weather is the answer of the public instance recorded for Biarritz; the instance of the tests gives it for every position, so
what is checked is the position asked, what is read and what is kept, not the figures."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.vigie import async_remove_entry
from custom_components.vigie.const import (
    CONF_WEATHER_AND_CARD,
    DOMAIN,
    MAX_ELSEWHERE,
    MAX_SAVED_PLACES,
    SAVED_PLACE_NAME_MAX,
    SAVED_PLACES_STORAGE_KEY,
)
from custom_components.vigie.saved_places import clean_place

from .conftest import POINT, recorded, setup_entry
from .payloads import URL, response, vigilance

FISHING = {"id": "a1b2c3", "name": "Coin de pêche", "lat": 43.527, "lon": -1.523, "icon": "fish"}
COUNTRY = {"id": "d4e5f6", "name": "Maison de campagne", "lat": 43.425, "lon": -1.505, "icon": "home"}


async def ask(hass_ws_client: WebSocketGenerator, hass: HomeAssistant, message: dict[str, Any]) -> dict[str, Any]:
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(message)
    return await client.receive_json()


def asked(aioclient_mock: AiohttpClientMocker, path: str) -> list[tuple[float, float]]:
    """The positions asked on a route of the instance, in their order."""
    return [
        (float(call[1].query["lat"]), float(call[1].query["lon"]))
        for call in aioclient_mock.mock_calls
        if call[1].path == path and "lat" in call[1].query
    ]


@pytest.fixture
async def biarritz(hass: HomeAssistant, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None) -> MockConfigEntry:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    return biarritz_entry


# ---------------------------------------------------------------------------------------------------------- the places kept
async def test_the_kept_places_are_written_read_and_sent_to_every_open_card(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, hass_storage: dict[str, Any], biarritz: MockConfigEntry
) -> None:
    # None kept yet: an empty list (the place of Home Assistant is never in it).
    assert (await ask(hass_ws_client, hass, {"type": "vigie/card/saved_places"}))["result"] == {"entry_id": biarritz.entry_id, "places": []}
    follower = await hass_ws_client(hass)
    await follower.send_json_auto_id({"type": "vigie/card/saved_places/subscribe"})
    assert (await follower.receive_json())["success"]
    assert (await follower.receive_json())["event"] == {"entry_id": biarritz.entry_id, "places": []}
    # A place kept on another screen, with a name typed with spaces around it: kept trimmed, and written to the storage.
    typed = {**FISHING, "name": "  Coin de pêche  "}
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/saved_places/set", "places": [typed, COUNTRY]})
    assert answer["success"] and answer["result"] == {"entry_id": biarritz.entry_id, "places": [FISHING, COUNTRY]}
    assert (await follower.receive_json())["event"] == {"entry_id": biarritz.entry_id, "places": [FISHING, COUNTRY]}
    await hass.async_block_till_done()
    assert hass_storage[SAVED_PLACES_STORAGE_KEY]["data"] == {"entries": {biarritz.entry_id: [FISHING, COUNTRY]}}
    assert (await ask(hass_ws_client, hass, {"type": "vigie/card/saved_places"}))["result"]["places"] == [FISHING, COUNTRY]
    # Renamed, moved first, the other taken away.
    renamed = {**COUNTRY, "name": "Chalet", "icon": "mountain"}
    assert (await ask(hass_ws_client, hass, {"type": "vigie/card/saved_places/set", "places": [renamed]}))["result"]["places"] == [renamed]
    assert (await follower.receive_json())["event"] == {"entry_id": biarritz.entry_id, "places": [renamed]}


async def test_a_place_without_an_icon_has_the_pin_and_its_position_is_kept_at_four_decimals(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, biarritz: MockConfigEntry
) -> None:
    place = {"id": "x", "name": "Point", "lat": 43.123456789, "lon": -1.987654321}
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/saved_places/set", "places": [place]})
    assert answer["result"]["places"] == [{"id": "x", "name": "Point", "lat": 43.1235, "lon": -1.9877, "icon": "pin"}]


@pytest.mark.parametrize(
    "places",
    [
        [FISHING, {**COUNTRY, "id": FISHING["id"]}],  # one identifier twice
        [{**FISHING, "name": "   "}],  # no name
        [{**FISHING, "name": "x" * (SAVED_PLACE_NAME_MAX + 1)}],
        [{**FISHING, "lat": 91}],
        [{**FISHING, "lon": "far"}],
        [{**FISHING, "icon": "boat"}],  # not one of the icons the card draws
        [{**FISHING, "id": "a b"}],
        [{**FISHING, "id": f"p{n}"} for n in range(MAX_SAVED_PLACES + 1)],
    ],
)
async def test_a_list_that_cannot_be_kept_is_refused_and_nothing_changes(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, biarritz: MockConfigEntry, places: list[dict[str, Any]]
) -> None:
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/saved_places/set", "places": places})
    assert not answer["success"] and answer["error"]["code"] == "invalid_format"
    assert (await ask(hass_ws_client, hass, {"type": "vigie/card/saved_places"}))["result"]["places"] == []


async def test_the_kept_places_are_read_back_after_a_restart_without_what_is_not_a_place(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, hass_storage: dict[str, Any], mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None
) -> None:
    stored = [FISHING, {"id": "bad", "name": "No position"}, "a word", {**COUNTRY, "icon": "boat"}]
    hass_storage[SAVED_PLACES_STORAGE_KEY] = {
        "version": 1, "minor_version": 1, "key": SAVED_PLACES_STORAGE_KEY, "data": {"entries": {biarritz_entry.entry_id: stored, "gone": [COUNTRY]}},
    }  # fmt: skip
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    # The one without a position is left out; an icon the card does not draw becomes the pin.
    assert (await ask(hass_ws_client, hass, {"type": "vigie/card/saved_places"}))["result"]["places"] == [FISHING, {**COUNTRY, "icon": "pin"}]


def test_what_is_not_a_place_is_left_out() -> None:
    assert clean_place({**FISHING, "lat": True}) is None
    assert clean_place({**FISHING, "id": ""}) is None
    assert clean_place({**FISHING, "lon": 181}) is None
    assert clean_place(FISHING) == FISHING


async def test_a_removed_entry_takes_its_places_with_it(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, hass_storage: dict[str, Any], biarritz: MockConfigEntry
) -> None:
    await ask(hass_ws_client, hass, {"type": "vigie/card/saved_places/set", "places": [FISHING]})
    await async_remove_entry(hass, biarritz)
    await hass.async_block_till_done()
    assert hass_storage[SAVED_PLACES_STORAGE_KEY]["data"] == {"entries": {}}


async def test_without_the_weather_option_there_are_no_places(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], no_stream: None
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, title="Vigie Test", unique_id=f"{URL}|45.0000|5.0000", data={"url": URL, "latitude": 45.0, "longitude": 5.0},
        options={CONF_WEATHER_AND_CARD: False},
    )  # fmt: skip
    mock_instance()
    await setup_entry(hass, entry)
    for message in (
        {"type": "vigie/card/saved_places"},
        {"type": "vigie/card/saved_places/subscribe"},
        {"type": "vigie/card/saved_places/set", "places": [FISHING]},
        {"type": "vigie/card/data_at", "lat": 43.5, "lon": -1.5},
    ):
        answer = await ask(hass_ws_client, hass, {**message, "entry_id": entry.entry_id})
        # The card draws the answer to `data_at`: it says that the option is unticked.
        code = "weather_off" if message["type"] == "vigie/card/data_at" else "not_found"
        assert not answer["success"] and answer["error"]["code"] == code, message["type"]


# ---------------------------------------------------------------------------------------------- the card shown elsewhere
async def test_another_point_gives_its_weather_its_tide_its_normals_and_its_warnings_and_nothing_of_the_place(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, aioclient_mock: AiohttpClientMocker, mock_instance: Callable[..., None], biarritz: MockConfigEntry
) -> None:
    mock_instance(response([vigilance(level="ORANGE", phenomenon="wind")]))
    before = {path: len(asked(aioclient_mock, path)) for path in ("/v1/point", "/v1/vigilances", "/v1/stations/wind", "/v1/forest-fire")}
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/data_at", "lat": FISHING["lat"], "lon": FISHING["lon"]})
    assert answer["success"], answer
    data = answer["result"]
    assert data["entry_id"] == biarritz.entry_id and data["at"] == {"lat": FISHING["lat"], "lon": FISHING["lon"]}
    assert data["point"] == recorded(POINT)
    assert isinstance(data["read_utc"], int)
    assert data["tides"] is not None and data["normals"] is not None
    assert data["warnings"]["max_level"] == "orange" and len(data["warnings"]["vigilances"]) == 1
    # Read at the point, not at the place.
    for path in ("/v1/point", "/v1/vigilances", "/v1/tides", "/v1/climate/normals"):
        assert (FISHING["lat"], FISHING["lon"]) in asked(aioclient_mock, path), path
    # What is read only for the place is not read for the point, and says it was not read.
    for path in ("/v1/stations/wind", "/v1/forest-fire"):
        assert len(asked(aioclient_mock, path)) == before[path], path
    for part in ("title", "station_wind", "forest_fire", "pollen_index", "soil_moisture", "climate_recent", "sargassum_gases", "eclipse", "earthquakes", "spot", "activities"):
        assert data[part] is None, part


async def test_another_point_asked_again_is_not_read_again_and_the_oldest_asked_goes_first(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, aioclient_mock: AiohttpClientMocker, biarritz: MockConfigEntry
) -> None:
    await ask(hass_ws_client, hass, {"type": "vigie/card/data_at", "lat": 43.527, "lon": -1.523})
    await ask(hass_ws_client, hass, {"type": "vigie/card/data_at", "lat": 43.5271, "lon": -1.5231})  # the same point, 15 m away
    assert asked(aioclient_mock, "/v1/point").count((43.527, -1.523)) == 1
    assert (43.5271, -1.5231) not in asked(aioclient_mock, "/v1/point")
    for n in range(MAX_ELSEWHERE):
        await ask(hass_ws_client, hass, {"type": "vigie/card/data_at", "lat": 44.0 + n / 10, "lon": 0.0})
    await ask(hass_ws_client, hass, {"type": "vigie/card/data_at", "lat": 43.527, "lon": -1.523})
    assert asked(aioclient_mock, "/v1/point").count((43.527, -1.523)) == 2  # dropped, read again


async def test_a_point_whose_weather_cannot_be_read_says_so(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], biarritz: MockConfigEntry
) -> None:
    mock_instance(point={"detail": "boom"}, point_status=503)
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/data_at", "lat": 10.0, "lon": 10.0})
    assert not answer["success"] and answer["error"]["code"] == "unavailable"


async def test_a_point_without_tide_nor_normals_nor_readable_warnings_has_them_unknown(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], biarritz: MockConfigEntry
) -> None:
    mock_instance({"no": "warnings"}, tides={"detail": "Not Found"}, tides_status=404)
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/data_at", "lat": 45.9, "lon": 6.8})
    assert answer["success"]
    assert answer["result"]["tides"] is None and answer["result"]["warnings"] is None


@pytest.mark.parametrize("message", [{"lat": 91, "lon": 0}, {"lat": 0, "lon": -181}, {"lat": "here", "lon": 0}, {"lat": 0}])
async def test_a_point_off_the_earth_is_refused(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, biarritz: MockConfigEntry, message: dict[str, Any]
) -> None:
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/data_at", **message})
    assert not answer["success"] and answer["error"]["code"] == "invalid_format"

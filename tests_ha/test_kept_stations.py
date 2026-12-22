"""The stations of the Mountain page, kept for the entry (``vigie/card/stations``): written, read and followed by every open card,
on the model of the beaches kept with a star (``test_map.py``)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.vigie import async_remove_entry
from custom_components.vigie.const import (
    CONF_WEATHER_AND_CARD,
    DOMAIN,
    MAX_ELEVATION_M,
    MAX_STATIONS,
    MIN_ELEVATION_M,
    STATIONS_STORAGE_KEY,
)
from custom_components.vigie.kept_stations import clean_station

from .conftest import setup_entry
from .payloads import URL
from .test_saved_places import ask

CHAMONIX = {"latitude": 45.92, "longitude": 6.87, "name": "Chamonix", "base_m": 1350, "top_m": 2400}
CAUTERETS = {"latitude": 42.889, "longitude": -0.114, "name": "Cauterets", "ski_area": "ski-cauterets-1a2b"}


@pytest.fixture
async def biarritz(hass: HomeAssistant, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None) -> MockConfigEntry:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    return biarritz_entry


async def test_the_kept_stations_are_written_read_and_sent_to_every_open_card(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, hass_storage: dict[str, Any], biarritz: MockConfigEntry
) -> None:
    # None written yet: the card keeps the stations of its own configuration.
    assert (await ask(hass_ws_client, hass, {"type": "vigie/card/stations"}))["result"] == {"entry_id": biarritz.entry_id, "stations": None}
    follower = await hass_ws_client(hass)
    await follower.send_json_auto_id({"type": "vigie/card/stations/subscribe"})
    assert (await follower.receive_json())["success"]
    assert (await follower.receive_json())["event"] == {"entry_id": biarritz.entry_id, "stations": None}
    # Written by the editor on another screen, what was not typed given as null: left out, never filled in.
    typed = [{**CHAMONIX, "ski_area": None}, {**CAUTERETS, "name": "  Cauterets ", "base_m": None, "top_m": None}]
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/stations/set", "stations": typed})
    assert answer["success"] and answer["result"] == {"entry_id": biarritz.entry_id, "stations": [CHAMONIX, CAUTERETS]}
    assert (await follower.receive_json())["event"] == {"entry_id": biarritz.entry_id, "stations": [CHAMONIX, CAUTERETS]}
    await hass.async_block_till_done()
    assert hass_storage[STATIONS_STORAGE_KEY]["data"] == {"entries": {biarritz.entry_id: [CHAMONIX, CAUTERETS]}}
    assert (await ask(hass_ws_client, hass, {"type": "vigie/card/stations"}))["result"]["stations"] == [CHAMONIX, CAUTERETS]
    # Every station taken away: an empty list, not "none written" (the card's configuration does not come back).
    assert (await ask(hass_ws_client, hass, {"type": "vigie/card/stations/set", "stations": []}))["result"]["stations"] == []
    assert (await follower.receive_json())["event"] == {"entry_id": biarritz.entry_id, "stations": []}


@pytest.mark.parametrize(
    "stations",
    [
        [CHAMONIX] * (MAX_STATIONS + 1),
        [{"name": "No position"}],
        [{**CHAMONIX, "latitude": 91}],
        [{**CHAMONIX, "longitude": "6.87"}],
        [{**CHAMONIX, "top_m": MAX_ELEVATION_M + 1}],
        [{**CHAMONIX, "base_m": MIN_ELEVATION_M - 1}],
        [{**CHAMONIX, "name": "x" * 81}],
        [{**CHAMONIX, "colour": "red"}],
    ],
)
async def test_a_list_of_stations_that_cannot_be_kept_is_refused_and_nothing_changes(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, biarritz: MockConfigEntry, stations: list[dict[str, Any]]
) -> None:
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/stations/set", "stations": stations})
    assert not answer["success"] and answer["error"]["code"] == "invalid_format"
    assert (await ask(hass_ws_client, hass, {"type": "vigie/card/stations"}))["result"]["stations"] is None


async def test_the_kept_stations_are_read_back_after_a_restart_without_what_is_not_a_station(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, hass_storage: dict[str, Any], mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None
) -> None:
    stored = [CHAMONIX, {"name": "No position"}, "a word", {**CAUTERETS, "top_m": 99_999}]
    hass_storage[STATIONS_STORAGE_KEY] = {
        "version": 1, "minor_version": 1, "key": STATIONS_STORAGE_KEY, "data": {"entries": {biarritz_entry.entry_id: stored, "gone": [CHAMONIX]}},
    }  # fmt: skip
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    assert (await ask(hass_ws_client, hass, {"type": "vigie/card/stations"}))["result"]["stations"] == [CHAMONIX, CAUTERETS]


def test_what_has_no_position_is_not_a_station() -> None:
    assert clean_station({**CHAMONIX, "latitude": True}) is None
    assert clean_station({**CHAMONIX, "longitude": 181}) is None
    assert clean_station(CHAMONIX) == CHAMONIX


async def test_a_removed_entry_takes_its_stations_with_it(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, hass_storage: dict[str, Any], biarritz: MockConfigEntry
) -> None:
    await ask(hass_ws_client, hass, {"type": "vigie/card/stations/set", "stations": [CHAMONIX]})
    await async_remove_entry(hass, biarritz)
    await hass.async_block_till_done()
    assert hass_storage[STATIONS_STORAGE_KEY]["data"] == {"entries": {}}


async def test_without_the_weather_option_there_are_no_stations(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], no_stream: None
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, title="Vigie Test", unique_id=f"{URL}|45.0000|5.0000", data={"url": URL, "latitude": 45.0, "longitude": 5.0},
        options={CONF_WEATHER_AND_CARD: False},
    )  # fmt: skip
    mock_instance()
    await setup_entry(hass, entry)
    for message in (
        {"type": "vigie/card/stations"}, {"type": "vigie/card/stations/subscribe"}, {"type": "vigie/card/stations/set", "stations": [CHAMONIX]},
    ):  # fmt: skip
        answer = await ask(hass_ws_client, hass, {**message, "entry_id": entry.entry_id})
        assert not answer["success"] and answer["error"]["code"] == "not_found", message["type"]

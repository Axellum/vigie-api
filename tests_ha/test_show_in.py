"""Where a beach, a place or a station kept is shown (``show``): written with it, read back after a restart, sent to the open cards, and
left as it was by a card that does not know it."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.vigie.const import FAVORITES_STORAGE_KEY, MAX_BEACHES, MAX_KEPT_BEACHES
from custom_components.vigie.favorites import VigieFavorites, favorites_of
from custom_components.vigie.kept_stations import VigieStations
from custom_components.vigie.saved_places import VigieSavedPlaces

from .test_map import FAR, SPOT
from .test_saved_places import FISHING, ask, biarritz  # noqa: F401 - a fixture

STATION = {"latitude": 45.92, "longitude": 6.87, "top_m": 2400}


async def test_where_a_surf_spot_is_shown_is_kept_beside_the_list(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, hass_storage: dict[str, Any], biarritz: MockConfigEntry  # noqa: F811
) -> None:
    follower = await hass_ws_client(hass)
    await follower.send_json_auto_id({"type": "vigie/card/favorites/subscribe"})
    await follower.receive_json()
    assert (await follower.receive_json())["event"]["show"] == {}
    set_ = {"type": "vigie/card/favorites/set", "spots": [SPOT, FAR]}
    told = {"entry_id": biarritz.entry_id, "spots": [SPOT, FAR], "show": {SPOT: "home"}}
    assert (await ask(hass_ws_client, hass, {**set_, "show": {SPOT: "home", FAR: "both"}}))["result"] == told
    assert (await follower.receive_json())["event"] == told
    assert (await ask(hass_ws_client, hass, set_))["result"] == told  # a card of before says nothing of it
    assert hass_storage[FAVORITES_STORAGE_KEY]["data"] == {"entries": {biarritz.entry_id: [SPOT, FAR]}, "show": {biarritz.entry_id: {SPOT: "home"}}}
    assert await VigieFavorites(hass).async_kept(biarritz.entry_id) == {"spots": [SPOT, FAR], "show": {SPOT: "home"}}  # after a restart
    assert (await ask(hass_ws_client, hass, {**set_, "show": {SPOT: "sea"}}))["error"]["code"] == "invalid_format"
    # Taken away, then kept again: both, nothing of before is left.
    await ask(hass_ws_client, hass, {**set_, "spots": [FAR], "show": {}})
    assert (await ask(hass_ws_client, hass, {**set_, "show": {}}))["result"]["show"] == {}


async def test_a_list_of_before_is_read_and_a_card_of_before_does_not_lose_the_beaches_past_the_sixth(hass: HomeAssistant, hass_storage: dict[str, Any]) -> None:
    hass_storage[FAVORITES_STORAGE_KEY] = {"version": 1, "minor_version": 1, "key": FAVORITES_STORAGE_KEY, "data": {"entries": {"e": ["a", "b"]}}}
    store = favorites_of(hass)
    assert await store.async_kept("e") == {"spots": ["a", "b"], "show": {}}
    many = [f"s{n}" for n in range(MAX_BEACHES + 2)]
    await store.async_set("e", many, {many[-1]: "home"})
    # It knows the first six only: one of them taken away takes no other.
    assert await store.async_set("e", many[1:MAX_BEACHES]) == many[1:]
    assert (await store.async_kept("e"))["show"] == {many[-1]: "home"}
    assert await store.async_set("e", many[1:MAX_BEACHES], {}) == many[1:MAX_BEACHES]  # a card of now takes away what it says


async def test_no_more_beaches_than_the_places(hass: HomeAssistant, hass_ws_client: WebSocketGenerator, biarritz: MockConfigEntry) -> None:  # noqa: F811
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/favorites/set", "spots": [f"s{n}" for n in range(MAX_KEPT_BEACHES + 1)]})
    assert answer["error"]["code"] == "invalid_format"


@pytest.mark.parametrize(
    ("command", "key", "one", "store"), [("saved_places", "places", FISHING, VigieSavedPlaces), ("stations", "stations", STATION, VigieStations)]
)
async def test_a_place_and_a_station_say_where_they_are_shown(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, biarritz: MockConfigEntry, command: str, key: str, one: dict[str, Any], store: Callable[..., Any]  # noqa: F811
) -> None:
    async def keep(**more: Any) -> Any:
        return (await ask(hass_ws_client, hass, {"type": f"vigie/card/{command}/set", key: [{**one, **more}]}))["result"][key]

    assert await keep() == [one]
    assert await keep(show="page") == [{**one, "show": "page"}]
    assert await keep(name="Other") == [{**one, "name": "Other", "show": "page"}]  # renamed by a card of before
    assert await store(hass).async_get(biarritz.entry_id) == [{**one, "name": "Other", "show": "page"}]
    assert await keep(show="both") == [one]

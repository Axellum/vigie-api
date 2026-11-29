"""What the card shows, kept on disk (``kept.py``, speed audit of 2026-11-29): written a minute after a read, read back at the
start, and served before the instance answers. A restart is played by unloading the entry and setting it up again on the same
storage, with every weather route of the instance made to hang: the card must answer all the same, from what was kept."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from homeassistant.const import EVENT_HOMEASSISTANT_FINAL_WRITE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.json import prepare_save_json
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.vigie import async_remove_entry
from custom_components.vigie.kept import CARD_PARTS, Kept, cache_key, part_key, places_key
from custom_components.vigie.weather_data import _Slow, weather_from_disk

from .conftest import POINT, SPOT, recorded, setup_entry
from .payloads import URL

OVERVIEW = recorded("activitiesoverview_2026-11-28.json")
SURF = recorded("surfoverview_2026-11-28.json")
PLACES = recorded("seaplaces_catalogue_basque_2026-11-28.json")
WEATHER_ROUTES = (
    "/v1/point", "/v1/tides", "/v1/climate/normals", "/v1/stations/wind", "/v1/surf/spots", f"/v1/activities/{SPOT}",
    "/v1/forest-fire", "/v1/activities/overview", "/v1/surf/overview", "/v1/sea/places",
)  # fmt: skip


async def ask(hass_ws_client: WebSocketGenerator, hass: HomeAssistant, message: dict[str, Any]) -> dict[str, Any]:
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(message)
    reply = await asyncio.wait_for(client.receive_json(), 5)
    assert reply["success"], reply
    return reply["result"]


def weather_calls(aioclient_mock: AiohttpClientMocker) -> list[str]:
    return [call[1].path for call in aioclient_mock.mock_calls if call[1].path in WEATHER_ROUTES]


async def flush(hass: HomeAssistant) -> None:
    """What is due to be written within the minute, written now (as when Home Assistant stops)."""
    hass.bus.async_fire(EVENT_HOMEASSISTANT_FINAL_WRITE)
    await hass.async_block_till_done()


@pytest.fixture
async def first_life(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, hass_storage: dict[str, Any], aioclient_mock: AiohttpClientMocker,
    mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None,
) -> dict[str, Any]:  # fmt: skip
    """A Home Assistant that read everything once and wrote it; what the card got then."""
    mock_instance()
    aioclient_mock.get(f"{URL}/v1/activities/overview", json=OVERVIEW)
    aioclient_mock.get(f"{URL}/v1/surf/overview", json=SURF)
    aioclient_mock.get(f"{URL}/v1/sea/places", json=PLACES)
    await setup_entry(hass, biarritz_entry)
    seen = {
        "data": await ask(hass_ws_client, hass, {"type": "vigie/card/data", "spot": SPOT}),
        "map": await ask(hass_ws_client, hass, {"type": "vigie/card/map"}),
        "places": await ask(hass_ws_client, hass, {"type": "vigie/card/places"}),
    }
    await flush(hass)
    return seen


async def restart_without_weather(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_instance: Callable[..., None], entry: MockConfigEntry) -> asyncio.Event:
    """Unload the entry and set it up again: the warnings answer, every weather route hangs until the event is set."""
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    never = asyncio.Event()

    async def hang(method: str, url: Any, data: Any) -> Any:
        await never.wait()
        raise AssertionError("not reached")

    mock_instance()  # every route again, its calls forgotten
    for path in WEATHER_ROUTES:
        aioclient_mock.get(f"{URL}{path}", side_effect=hang)
        aioclient_mock._mocks.insert(0, aioclient_mock._mocks.pop())  # the first match wins
    assert await hass.config_entries.async_setup(entry.entry_id)
    return never


async def test_what_the_card_shows_is_written_with_the_time_it_was_read(
    hass: HomeAssistant, hass_storage: dict[str, Any], biarritz_entry: MockConfigEntry, first_life: dict[str, Any]
) -> None:
    cache = hass_storage[cache_key(biarritz_entry.entry_id)]["data"]
    assert cache["weather"]["point"] == recorded(POINT) and abs(cache["weather"]["read_utc"] - time.time()) < 120
    # The small parts read with the weather, and the two of the Place page (read when a card asks: not yet here).
    assert set(cache["parts"]) == {"tides", "normals", "forest_fire", "pollen_index", "soil_moisture", "climate_recent", "sargassum_gases", "eclipse", "risks", "water"}
    assert cache["parts"]["risks"] is None and cache["parts"]["water"] is None
    part = {name: hass_storage[part_key(biarritz_entry.entry_id, name)]["data"]["kept"] for name in CARD_PARTS}
    assert part["overview"]["value"] == OVERVIEW and part["surf_overview"]["value"] == SURF and SPOT in part["activities"]
    assert isinstance(part["spots"]["value"], dict) and abs(part["spots"]["read_utc"] - time.time()) < 120
    places = hass_storage[places_key(biarritz_entry.entry_id)]["data"]["places"]
    assert places["value"] == first_life["places"]


async def test_a_read_of_the_weather_writes_its_file_only(
    hass: HomeAssistant, hass_storage: dict[str, Any], biarritz_entry: MockConfigEntry, first_life: dict[str, Any]
) -> None:
    """The weather of every 10 minutes does not write the spots, the verdicts, the overviews nor the places again."""
    others = [part_key(biarritz_entry.entry_id, name) for name in CARD_PARTS] + [places_key(biarritz_entry.entry_id)]
    for key in [cache_key(biarritz_entry.entry_id), *others]:
        del hass_storage[key]
    await biarritz_entry.runtime_data.weather.async_refresh()
    await flush(hass)
    assert cache_key(biarritz_entry.entry_id) in hass_storage
    assert [key for key in others if key in hass_storage] == []


async def test_what_a_file_holds_is_written_without_indentation(hass: HomeAssistant) -> None:
    """Home Assistant indents its storage files; each value of ours is one line, about half the size."""
    kept = Kept(hass, "vigie.test")
    kept.save(lambda: {"kept": {"read_utc": 1, "value": {"spots": [{"id": "a", "lat": 43.5}]}}})
    data = kept._store._data["data_func"]()
    _, raw = prepare_save_json({"version": 1, "data": data})
    assert b'{"read_utc":1,"value":{"spots":[{"id":"a","lat":43.5}]}}' in raw
    await kept.async_remove()


async def test_the_file_of_an_earlier_version_is_read_and_its_parts_written_apart(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, hass_storage: dict[str, Any], aioclient_mock: AiohttpClientMocker,
    mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, first_life: dict[str, Any],
) -> None:  # fmt: skip
    """Before, every part was in the weather's file: after the update the card still answers from it, and each part gets its own."""
    entry_id = biarritz_entry.entry_id
    cache = hass_storage[cache_key(entry_id)]["data"]
    for name in CARD_PARTS:
        cache["parts"][name] = hass_storage.pop(part_key(entry_id, name))["data"]["kept"]
    never = await restart_without_weather(hass, aioclient_mock, mock_instance, biarritz_entry)
    assert await ask(hass_ws_client, hass, {"type": "vigie/card/data", "spot": SPOT}) == first_life["data"]
    assert await ask(hass_ws_client, hass, {"type": "vigie/card/map"}) == first_life["map"]
    await flush(hass)
    assert hass_storage[part_key(entry_id, "overview")]["data"]["kept"]["value"] == OVERVIEW
    assert SPOT in hass_storage[part_key(entry_id, "activities")]["data"]["kept"]
    never.set()


async def test_after_a_restart_the_card_answers_from_the_disk_without_waiting_for_the_instance(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, aioclient_mock: AiohttpClientMocker, mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry, first_life: dict[str, Any],
) -> None:  # fmt: skip
    never = await restart_without_weather(hass, aioclient_mock, mock_instance, biarritz_entry)
    # The entry is set up although no weather route answered: its first read went in the background.
    data = await ask(hass_ws_client, hass, {"type": "vigie/card/data", "spot": SPOT})
    assert data == first_life["data"]  # the same answer, with the time the weather was read (`read_utc`)
    assert await ask(hass_ws_client, hass, {"type": "vigie/card/map"}) == first_life["map"]
    assert await ask(hass_ws_client, hass, {"type": "vigie/card/places"}) == first_life["places"]
    assert hass.states.get("weather.vigie_biarritz") is not None
    # Only the background read of the weather went out (it hangs); nothing the answers waited for.
    assert set(weather_calls(aioclient_mock)) <= {"/v1/point", "/v1/tides", "/v1/climate/normals"}
    never.set()


async def test_a_weather_older_than_an_hour_is_read_again_before_the_entry_is_set_up(
    hass: HomeAssistant, hass_storage: dict[str, Any], aioclient_mock: AiohttpClientMocker, mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry, first_life: dict[str, Any],
) -> None:  # fmt: skip
    assert await hass.config_entries.async_unload(biarritz_entry.entry_id)
    await hass.async_block_till_done()
    hass_storage[cache_key(biarritz_entry.entry_id)]["data"]["weather"]["read_utc"] -= 3601
    aioclient_mock.clear_requests()
    mock_instance()
    assert await hass.config_entries.async_setup(biarritz_entry.entry_id)
    assert "/v1/point" in weather_calls(aioclient_mock)  # waited for, as before
    assert biarritz_entry.runtime_data.weather.data.read_utc > time.time() - 60


async def test_a_removed_entry_takes_its_files_with_it(
    hass: HomeAssistant, hass_storage: dict[str, Any], biarritz_entry: MockConfigEntry, first_life: dict[str, Any]
) -> None:
    await async_remove_entry(hass, biarritz_entry)
    await hass.async_block_till_done()
    assert cache_key(biarritz_entry.entry_id) not in hass_storage and places_key(biarritz_entry.entry_id) not in hass_storage
    assert [name for name in CARD_PARTS if part_key(biarritz_entry.entry_id, name) in hass_storage] == []


def test_a_weather_from_the_disk_only_when_it_is_one_and_young() -> None:
    point = recorded(POINT)
    now = int(time.time())
    kept = {"point": point, "read_utc": now - 60, "tides": None, "normals": {"status": "available"}, "station_wind": "x"}
    weather = weather_from_disk(kept)
    assert weather is not None and weather.point == point and weather.read_utc == now - 60
    assert weather.normals == {"status": "available"} and weather.tides is None and weather.station_wind is None
    assert weather_from_disk({**kept, "read_utc": now - 3600}) is None
    assert weather_from_disk({**kept, "read_utc": now + 600}) is None  # a clock put back: not trusted
    assert weather_from_disk({**kept, "point": {"daily": None}}) is None
    assert weather_from_disk({**kept, "read_utc": True}) is None
    assert weather_from_disk(None) is None


async def test_a_part_past_its_period_is_served_and_read_again_behind_within_its_keep() -> None:
    jobs: list[asyncio.Task[Any]] = []
    slow = _Slow(timedelta(hours=1), timedelta(hours=3), lambda job: jobs.append(asyncio.ensure_future(job)) or jobs[-1])
    reads: list[int] = []

    async def fetch() -> int:
        reads.append(1)
        return len(reads)

    slow.restore({"read_utc": time.time() - 2 * 3600, "value": 0})
    assert await slow.get(fetch) == 0 and len(jobs) == 1  # served at once, read behind
    assert await slow.get(fetch) == 0 and len(jobs) == 1  # one read at a time
    await asyncio.gather(*jobs)
    assert await slow.get(fetch) == 1 and reads == [1]
    old = _Slow(timedelta(hours=1), timedelta(hours=3))
    old.restore({"read_utc": time.time() - 4 * 3600, "value": 0})
    assert old.read_at is None  # past its keep: not used
    assert await old.get(fetch) == 2

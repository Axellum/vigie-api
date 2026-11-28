"""The rain radar of the card's Map page (``map_radar.py``): the last images of an area (``vigie/card/radar``) and their tiles
through ``RadarTileView``, read once for every screen and at a pace a public server accepts.

``radar_france_2026-11-28.json`` is a real answer of the public instance (``GET /v1/radar/france``)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator, WebSocketGenerator

from custom_components.vigie.api import PNG_SIGNATURE, VigieConnectionError, VigieNotFoundError, VigieRateLimitedError
from custom_components.vigie.map_radar import (
    FRAMES_GIVEN,
    LIST_FRESH_S,
    RETRY_S,
    TILE_RATE,
    TILE_WAIT_S,
    MapRadar,
    radar_list,
)

from .conftest import recorded, setup_entry
from .payloads import URL

RADAR = recorded("radar_france_2026-11-28.json")
EPOCHS = [f["epoch"] for f in RADAR["frames"]]
NEWEST = EPOCHS[-1]


def test_the_list_keeps_the_last_images_and_the_legend() -> None:
    answer = radar_list(RADAR)
    assert answer["status"] == "ok" and answer["frames"] == EPOCHS[-FRAMES_GIVEN:] and len(answer["frames"]) == 8
    assert answer["bounds"] == [-9.97, 37.45, 17.57, 53.67] and (answer["min_zoom"], answer["max_zoom"]) == (3, 10)
    assert answer["legend"][0] == {"min_mm_h": 0.1, "color": "#a6cee3", "alpha": 0.67} and len(answer["legend"]) == 9
    assert answer["attribution"].startswith("Source: Météo-France") and answer["interval_minutes"] == 5
    assert "tile_url_template" not in answer  # the address of the tiles is made by the integration, never taken from the answer
    odd = radar_list({**RADAR, "legend": [{"min_mm_h": 1, "color": "red"}, {"min_mm_h": 2, "color": "#00FF00", "alpha": 3}], "min_zoom": 40})
    assert odd["legend"] == [{"min_mm_h": 2.0, "color": "#00ff00", "alpha": 1.0}] and odd["min_zoom"] == 3
    assert radar_list({**RADAR, "frames": []})["status"] == "unavailable"
    assert radar_list({"status": "not_configured", "frames": []})["status"] == "off"


class FakeClient:
    """The instance's radar routes, each request kept."""

    base_url = URL

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.answer: Any = RADAR
        self.error: Exception | None = None
        self.tile_error: Exception | None = None
        self.gate: asyncio.Event | None = None

    async def radar(self, area: str) -> Any:
        self.asked.append(area)
        await asyncio.sleep(0)
        if self.error:
            raise self.error
        return self.answer

    async def radar_tile(self, area: str, epoch: int, z: int, x: int, y: int) -> bytes:
        self.asked.append(f"{area}/{epoch}/{z}/{x}/{y}")
        if self.gate:
            await self.gate.wait()
        if self.tile_error:
            raise self.tile_error
        return PNG_SIGNATURE + f"{epoch}/{z}/{x}/{y}".encode()


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []

    def monotonic(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


@pytest.fixture
def radar() -> tuple[MapRadar, FakeClient, Clock]:
    client, clock = FakeClient(), Clock()
    return MapRadar(client, clock.monotonic, clock.sleep), client, clock  # type: ignore[arg-type]


async def test_the_list_is_kept_two_minutes_and_held_through_a_failure(radar: tuple[MapRadar, FakeClient, Clock]) -> None:
    reader, client, clock = radar
    first = await reader.radar("france")
    assert first["frames"][-1] == NEWEST and client.asked == ["france"]
    clock.now += LIST_FRESH_S - 1
    await reader.radar("france")
    assert client.asked == ["france"]
    clock.now += 1
    client.error = VigieConnectionError("/v1/radar/france: TimeoutError")
    assert await reader.radar("france") == first  # the images held stay drawn
    clock.now += RETRY_S - 1
    await reader.radar("france")
    assert client.asked == ["france"] * 2
    clock.now += 1
    client.error = None
    client.answer = {**RADAR, "frames": [*RADAR["frames"], {"epoch": NEWEST + 300, "time": ""}]}
    assert (await reader.radar("france"))["frames"][-1] == NEWEST + 300
    assert (await reader.radar("antilles"))["frames"] and client.asked[-1] == "antilles"  # each area its own list


async def test_an_instance_without_the_radar_turns_it_off(radar: tuple[MapRadar, FakeClient, Clock]) -> None:
    reader, client, _ = radar
    client.error = VigieNotFoundError("/v1/radar/france: HTTP 404")
    assert (await reader.radar("france"))["status"] == "off"
    client.error = VigieConnectionError("/v1/radar/reunion: TimeoutError")
    assert (await reader.radar("reunion"))["status"] == "unavailable"  # nothing read yet


async def test_only_the_tiles_of_a_listed_image_are_relayed(radar: tuple[MapRadar, FakeClient, Clock]) -> None:
    reader, client, clock = radar
    assert not reader.listed("france", NEWEST, 6, 31, 21)  # nothing given out yet
    await reader.radar("france")
    assert reader.listed("france", NEWEST, 6, 31, 21) and reader.listed("france", EPOCHS[-8], 3, 0, 7)
    assert not reader.listed("france", EPOCHS[-9], 6, 31, 21)  # older than the images given
    assert not reader.listed("france", NEWEST, 2, 1, 1) and not reader.listed("france", NEWEST, 11, 1, 1)  # out of the zooms
    assert not reader.listed("france", NEWEST, 6, 64, 21) and not reader.listed("antilles", NEWEST, 6, 31, 21)
    png = await reader.tile("france", NEWEST, 6, 31, 21)
    assert png == PNG_SIGNATURE + f"{NEWEST}/6/31/21".encode()
    assert await reader.tile("france", NEWEST, 6, 31, 21) == png and client.asked.count(f"france/{NEWEST}/6/31/21") == 1  # kept
    # Two lists later the image is no longer given: its tiles are let go.
    for later in (1, 2):
        clock.now += LIST_FRESH_S
        client.answer = {**RADAR, "frames": [*RADAR["frames"][later * 8 :], *({"epoch": NEWEST + 300 * k, "time": ""} for k in range(1, 8 * later + 1))]}
        await reader.radar("france")
    assert not reader.listed("france", NEWEST, 6, 31, 21)
    assert not any(key[1] == NEWEST for key in reader._tiles)  # noqa: SLF001


async def test_two_screens_asking_a_tile_at_once_share_one_request(radar: tuple[MapRadar, FakeClient, Clock]) -> None:
    reader, client, _ = radar
    await reader.radar("france")
    client.gate = asyncio.Event()
    first = asyncio.ensure_future(reader.tile("france", NEWEST, 5, 15, 11))
    second = asyncio.ensure_future(reader.tile("france", NEWEST, 5, 15, 11))
    await asyncio.sleep(0)
    client.gate.set()
    assert await first == await second and client.asked.count(f"france/{NEWEST}/5/15/11") == 1


async def test_the_tiles_keep_to_the_pace_of_a_public_server(radar: tuple[MapRadar, FakeClient, Clock]) -> None:
    reader, client, clock = radar
    await reader.radar("france")
    tiles = [(x, y) for x in range(32) for y in range(32)][: TILE_RATE + 1]
    for x, y in tiles[:TILE_RATE]:
        assert await reader.tile("france", NEWEST, 5, x, y) is not None
    assert clock.slept == []
    x, y = tiles[TILE_RATE]
    clock.now += 1
    # The 201st of the minute would wait 59 s, longer than a tile is waited for: refused, asked again when the map moves.
    assert await reader.tile("france", NEWEST, 5, x, y) is None and clock.slept == []
    clock.now += 60 - TILE_WAIT_S
    assert await reader.tile("france", NEWEST, 5, x, y) is not None and clock.slept and max(clock.slept) <= TILE_WAIT_S


async def test_a_429_pauses_the_tiles(radar: tuple[MapRadar, FakeClient, Clock]) -> None:
    reader, client, clock = radar
    await reader.radar("france")
    client.tile_error = VigieRateLimitedError("/v1/radar/france/tiles: HTTP 429", 15)
    assert await reader.tile("france", NEWEST, 5, 15, 10) is None
    client.tile_error = None
    asked = len(client.asked)
    assert await reader.tile("france", NEWEST, 5, 15, 11) is not None  # after its Retry-After
    assert clock.slept == [15] and len(client.asked) == asked + 1
    client.tile_error = VigieRateLimitedError("/v1/radar/france/tiles: HTTP 429", 120)
    assert await reader.tile("france", NEWEST, 5, 16, 10) is None
    assert await reader.tile("france", NEWEST, 5, 16, 11) is None  # 120 s is longer than a tile is waited for


@pytest.fixture
async def biarritz(hass: HomeAssistant, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None) -> MockConfigEntry:
    assert await async_setup_component(hass, "http", {})  # before the integration: it gives its view to Home Assistant's server
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    return biarritz_entry


async def test_the_card_asks_the_radar_and_its_tiles_through_home_assistant(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_client: ClientSessionGenerator,
    hass_client_no_auth: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
    biarritz: MockConfigEntry,
) -> None:
    aioclient_mock.get(f"{URL}/v1/radar/france", json=RADAR)
    tile = f"{URL}/v1/radar/france/tiles/{NEWEST}/6/31/21.png"
    aioclient_mock.get(tile, content=PNG_SIGNATURE + b"rain", headers={"Content-Type": "image/png"})
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "vigie/card/radar", "area": "france"})
    reply = await ws.receive_json()
    assert reply["success"], reply
    answer = reply["result"]
    assert answer["status"] == "ok" and answer["frames"][-1] == NEWEST and answer["language"] == hass.config.language
    assert answer["tiles"] == f"/api/vigie/{biarritz.entry_id}/radar/france/{{epoch}}/{{z}}/{{x}}/{{y}}.png"
    client = await hass_client()
    path = answer["tiles"].format(epoch=NEWEST, z=6, x=31, y=21)
    response = await client.get(path)
    assert response.status == 200 and await response.read() == PNG_SIGNATURE + b"rain"
    assert response.headers["Content-Type"] == "image/png" and "immutable" in response.headers["Cache-Control"]
    assert (await client.get(path)).status == 200
    assert len([c for c in aioclient_mock.mock_calls if c[1].path.endswith(".png")]) == 1  # kept
    assert (await client.get(answer["tiles"].format(epoch=EPOCHS[0], z=6, x=31, y=21))).status == 404  # not given out
    assert (await client.get(answer["tiles"].format(epoch=NEWEST, z=12, x=31, y=21))).status == 404  # past its zooms
    assert (await client.get(f"/api/vigie/{biarritz.entry_id}/radar/mars/{NEWEST}/6/31/21.png")).status == 404
    assert (await client.get(f"/api/vigie/nobody/radar/france/{NEWEST}/6/31/21.png")).status == 404
    assert (await (await hass_client_no_auth()).get(path)).status == 401
    await ws.send_json_auto_id({"type": "vigie/card/radar", "area": "mars"})
    reply = await ws.receive_json()
    assert not reply["success"] and reply["error"]["code"] == "invalid_format"

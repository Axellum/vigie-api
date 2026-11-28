"""The wind layers of the card's Map page (``map_weather.py``): the forecast wind of the hour (``vigie/card/wind_field`` and its
images through ``WindFieldImageView``) and the wind measured now (``vigie/card/wind``), read once for every screen.

``windfield_2026-11-28.json`` and ``seabuoys_2026-11-28.json`` are real answers of the public instance;
``stationwind_biarritz_2026-11-22.json`` is the one the weather of the place already reads."""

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

from custom_components.vigie.api import PNG_SIGNATURE, VigieConnectionError, VigieNotFoundError
from custom_components.vigie.map_weather import (
    FIELD_FRESH_S,
    IMAGES_KEPT,
    RETRY_S,
    WIND_FRESH_S,
    MapWeather,
    field_level,
    in_box,
)

from .conftest import recorded, setup_entry
from .payloads import URL

FIELD = recorded("windfield_2026-11-28.json")
BUOYS = recorded("seabuoys_2026-11-28.json")
STATIONS = recorded("stationwind_biarritz_2026-11-22.json")
STAMP = "2026112816-2026112812"
HOUR = FIELD["valid_utc"]  # 16 UTC


def test_a_grid_keeps_what_places_and_reads_its_image() -> None:
    world, europe, france = (field_level(level) for level in FIELD["levels"])
    assert world == {
        "id": "world", "model": "ARPEGE", "run_utc": 1795867200.0, "valid_utc": 1795881600.0, "width": 720, "height": 361,
        "step_deg": 0.5, "scale_ms": 25.0, "bbox": [-180.0, -90.0, 179.5, 90.0], "whole_world": True, "min_zoom": 0.0, "stamp": STAMP,
    }
    assert europe and europe["min_zoom"] == 3 and not europe["whole_world"]
    assert france and france["model"] == "AROME" and france["step_deg"] == 0.05 and france["min_zoom"] == 5
    level = FIELD["levels"][2]
    assert field_level({**level, "image": "/v1/wind/field/france/../../secret.png"}) is None  # only a stamp is taken
    assert field_level({**level, "id": "moon"}) is None
    assert field_level({**level, "width": 1}) is None
    assert field_level({**level, "bbox": [0, 0, 1]}) is None


def test_a_box_may_cross_the_antimeridian() -> None:
    assert in_box((-6, 41, 10, 52), 43.5, -1.5) and not in_box((-6, 41, 10, 52), 40.9, 0)
    assert in_box((170, -50, -170, -30), -45, 179) and in_box((170, -50, -170, -30), -45, -175) and not in_box((170, -50, -170, -30), -45, 0)


class FakeClient:
    """The instance's routes of the wind layers, each request kept."""

    base_url = URL

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.field: Any = FIELD
        self.field_error: Exception | None = None
        self.stations: Any = STATIONS
        self.stations_error: Exception | None = None
        self.buoys: Any = BUOYS
        self.buoys_error: Exception | None = None

    async def wind_field(self) -> Any:
        self.asked.append("field")
        await asyncio.sleep(0)
        if self.field_error:
            raise self.field_error
        return self.field

    async def wind_field_image(self, level: str, stamp: str) -> bytes:
        self.asked.append(f"{level}/{stamp}")
        return PNG_SIGNATURE + level.encode()

    async def station_wind(self, west: float, south: float, east: float, north: float, *, limit: int | None = None) -> Any:
        assert (west, south, east, north, limit) == (-180, -90, 180, 90, 5000)
        self.asked.append("stations")
        if self.stations_error:
            raise self.stations_error
        return self.stations

    async def sea_buoys(self) -> Any:
        self.asked.append("buoys")
        if self.buoys_error:
            raise self.buoys_error
        return self.buoys


class Clocks:
    def __init__(self) -> None:
        self.now = 1000.0
        self.wall = HOUR + 1200.0  # 16:20 UTC: the hour of the answer is still the nearest

    def monotonic(self) -> float:
        return self.now

    def time(self) -> float:
        return self.wall

    def tick(self, seconds: float) -> None:
        self.now += seconds
        self.wall += seconds


@pytest.fixture
def layers() -> tuple[MapWeather, FakeClient, Clocks]:
    client, clocks = FakeClient(), Clocks()
    return MapWeather(client, clocks.monotonic, clocks.time), client, clocks  # type: ignore[arg-type]


async def test_the_list_of_the_grids_is_kept_ten_minutes_then_asked_again(layers: tuple[MapWeather, FakeClient, Clocks]) -> None:
    weather, client, clocks = layers
    field = await weather.wind_field()
    assert field["status"] == "ok" and field["valid_utc"] == HOUR and not field["stale"]
    assert [level["id"] for level in field["levels"]] == ["world", "europe", "france"]
    assert field["attribution"].startswith("Source: Météo-France, forecast models AROME")
    clocks.tick(FIELD_FRESH_S - 1)
    await weather.wind_field()
    assert client.asked == ["field"]
    clocks.tick(1)
    await weather.wind_field()
    assert client.asked == ["field", "field"]


async def test_the_list_is_asked_again_when_the_hour_turns(layers: tuple[MapWeather, FakeClient, Clocks]) -> None:
    weather, client, clocks = layers
    clocks.wall = HOUR + 1700  # 16:28
    await weather.wind_field()
    clocks.tick(200)  # 16:31: the nearest hour is 17 UTC, the answer is of 16
    await weather.wind_field()
    assert client.asked == ["field", "field"]  # a minute after the read
    clocks.tick(30)
    await weather.wind_field()
    assert client.asked == ["field", "field"]  # not every time a screen asks: once a minute until the new hour is there
    clocks.tick(RETRY_S)
    await weather.wind_field()
    assert client.asked == ["field"] * 3


async def test_an_instance_without_the_forecast_wind(layers: tuple[MapWeather, FakeClient, Clocks]) -> None:
    weather, client, clocks = layers
    client.field = {"status": "not_configured", "levels": []}
    assert (await weather.wind_field())["status"] == "off"
    clocks.tick(FIELD_FRESH_S)
    client.field_error = VigieNotFoundError("/v1/wind/field: HTTP 404")  # an instance older than the route
    assert (await weather.wind_field())["status"] == "off"


async def test_a_failed_read_keeps_the_grids_held_and_tries_again_a_minute_later(layers: tuple[MapWeather, FakeClient, Clocks]) -> None:
    weather, client, clocks = layers
    client.field_error = VigieConnectionError("/v1/wind/field: TimeoutError")
    assert (await weather.wind_field())["status"] == "unavailable"
    clocks.tick(RETRY_S - 1)
    await weather.wind_field()
    assert client.asked == ["field"]
    client.field_error = None
    clocks.tick(1)
    assert (await weather.wind_field())["status"] == "ok"
    clocks.tick(FIELD_FRESH_S)
    client.field_error = VigieConnectionError("/v1/wind/field: TimeoutError")
    assert (await weather.wind_field())["status"] == "ok"  # still the grids of the last read
    client.field_error = None
    client.field = {"status": "unavailable", "levels": []}
    clocks.tick(RETRY_S)
    assert (await weather.wind_field())["status"] == "ok"
    assert client.asked == ["field"] * 4


async def test_only_the_images_of_a_list_given_out_are_relayed_and_they_are_kept(layers: tuple[MapWeather, FakeClient, Clocks]) -> None:
    weather, client, clocks = layers
    assert await weather.image("world", STAMP) is None  # before any list
    await weather.wind_field()
    assert await weather.image("world", STAMP) == PNG_SIGNATURE + b"world"
    assert await weather.image("world", STAMP) == PNG_SIGNATURE + b"world"
    assert await weather.image("world", "2026112815-2026112812") is None  # not in the list
    assert client.asked == ["field", f"world/{STAMP}"]
    # A new hour: its images and the ones of the hour before, the oldest let go past six.
    after = {**FIELD, "valid_utc": HOUR + 3600, "levels": [{**level, "image": level["image"].replace(STAMP, "2026112817-2026112812")} for level in FIELD["levels"]]}
    client.field = after
    clocks.tick(FIELD_FRESH_S)
    await weather.wind_field()
    for stamp in (STAMP, "2026112817-2026112812"):
        for level in ("world", "europe", "france"):
            assert await weather.image(level, stamp) is not None
    assert len(weather._images) == IMAGES_KEPT and client.asked.count(f"world/{STAMP}") == 1  # each asked once
    # Another hour: the images of two hours before are no longer relayed, and the oldest kept are let go.
    client.field = {**after, "levels": [{**level, "image": level["image"].replace("2026112817", "2026112818")} for level in after["levels"]]}
    clocks.tick(FIELD_FRESH_S)
    await weather.wind_field()
    assert await weather.image("world", STAMP) is None
    assert await weather.image("world", "2026112818-2026112812") is not None
    assert len(weather._images) == 4 and ("europe", STAMP) not in weather._images  # the three of 17 and the world of 18


async def test_the_wind_measured_in_a_box(layers: tuple[MapWeather, FakeClient, Clocks]) -> None:
    weather, client, clocks = layers
    answer = await weather.wind((-6, 42, 0, 46))
    assert [p["id"] for p in answer["points"]] == ["40065002", "64189001", "64024001", "buoy-6200001"]
    capbreton = answer["points"][0]
    assert capbreton == {
        "id": "40065002", "name": "CAPBRETON", "lat": 43.62733, "lon": -1.45333, "alt_m": 11.0, "kmh": 51.5, "gust_kmh": 71.6,
        "from_deg": 250.0, "measured_utc": 1795352400.0, "buoy": False,
    }
    gascogne = next(p for p in answer["points"] if p["buoy"])
    assert gascogne["name"] == "Gascogne" and gascogne["alt_m"] is None and gascogne["kmh"] == 24.1
    assert answer["available"] and not answer["stale"] and answer["measured_utc"] == max(p["measured_utc"] for p in answer["points"])
    assert answer["attribution"].count("Source: Météo-France") == 3  # the stations (two sources) and the buoys
    assert [p["kmh"] for p in answer["points"]] == sorted((p["kmh"] for p in answer["points"]), reverse=True)
    # Elsewhere: the buoy of the Antilles alone, and its credit only.
    antilles = await weather.wind((-62, 14, -58, 18))
    assert [p["name"] for p in antilles["points"]] == ["Antilles"]
    assert client.asked == ["stations", "buoys"]  # one read for every box
    clocks.tick(WIND_FRESH_S)
    await weather.wind((-6, 42, 0, 46))
    assert client.asked == ["stations", "buoys"] * 2


async def test_a_source_that_fails_keeps_what_it_gave(layers: tuple[MapWeather, FakeClient, Clocks]) -> None:
    weather, client, clocks = layers
    before = await weather.wind((-6, 42, 0, 46))
    client.buoys_error = VigieConnectionError("/v1/sea/buoys: TimeoutError")
    clocks.tick(WIND_FRESH_S)
    assert (await weather.wind((-6, 42, 0, 46)))["points"] == before["points"]
    client.stations_error = VigieConnectionError("/v1/stations/wind: TimeoutError")
    clocks.tick(WIND_FRESH_S)
    assert (await weather.wind((-6, 42, 0, 46)))["points"] == before["points"]
    clocks.tick(RETRY_S)
    client.stations_error = client.buoys_error = None
    await weather.wind((-6, 42, 0, 46))
    assert len(client.asked) == 8


async def test_nothing_read_yet_says_so(layers: tuple[MapWeather, FakeClient, Clocks]) -> None:
    weather, client, _ = layers
    client.stations_error = VigieConnectionError("/v1/stations/wind: TimeoutError")
    client.buoys_error = VigieConnectionError("/v1/sea/buoys: TimeoutError")
    answer = await weather.wind((-6, 42, 0, 46))
    assert answer["points"] == [] and answer["available"] is False


@pytest.fixture
async def biarritz(hass: HomeAssistant, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None) -> MockConfigEntry:
    assert await async_setup_component(hass, "http", {})  # before the integration: it gives its view to Home Assistant's server
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    return biarritz_entry


async def test_the_card_asks_the_forecast_wind_and_its_images_through_home_assistant(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_client: ClientSessionGenerator,
    hass_client_no_auth: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
    biarritz: MockConfigEntry,
) -> None:
    aioclient_mock.get(f"{URL}/v1/wind/field", json=FIELD)
    for level in ("world", "europe", "france"):
        aioclient_mock.get(f"{URL}/v1/wind/field/{level}/{STAMP}.png", content=PNG_SIGNATURE + level.encode(), headers={"Content-Type": "image/png"})
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "vigie/card/wind_field"})
    reply = await ws.receive_json()
    assert reply["success"], reply
    field = reply["result"]
    assert field["status"] == "ok" and field["language"] == hass.config.language
    images = [level["image"] for level in field["levels"]]
    assert images == [f"/api/vigie/{biarritz.entry_id}/wind_field/{level}/{STAMP}.png" for level in ("world", "europe", "france")]
    assert all("stamp" not in level for level in field["levels"])
    client = await hass_client()
    response = await client.get(images[2])
    assert response.status == 200 and await response.read() == PNG_SIGNATURE + b"france"
    assert response.headers["Content-Type"] == "image/png" and "immutable" in response.headers["Cache-Control"]
    assert (await client.get(images[2])).status == 200
    assert len([c for c in aioclient_mock.mock_calls if c[1].path.endswith(".png")]) == 1  # kept
    assert (await client.get(f"/api/vigie/{biarritz.entry_id}/wind_field/france/2026112815-2026112812.png")).status == 404
    assert (await client.get(f"/api/vigie/nobody/wind_field/france/{STAMP}.png")).status == 404
    assert (await (await hass_client_no_auth()).get(images[2])).status == 401


async def test_the_card_asks_the_wind_measured_of_its_view(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, aioclient_mock: AiohttpClientMocker, biarritz: MockConfigEntry
) -> None:
    aioclient_mock.get(f"{URL}/v1/sea/buoys", json=BUOYS)
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "vigie/card/wind", "bbox": [-6, 42, 0, 46]})
    reply = await ws.receive_json()
    assert reply["success"], reply
    names = [p["name"] for p in reply["result"]["points"]]
    assert "CAPBRETON" in names and "Gascogne" in names and "Antilles" not in names
    asked = [c for c in aioclient_mock.mock_calls if c[1].path == "/v1/stations/wind"]
    assert asked[-1][1].query["bbox"] == "-180.000,-90.000,180.000,90.000" and asked[-1][1].query["limit"] == "5000"
    for bad in ([-6, 46, 0, 42], [-6, 42, 0], [-200, 42, 0, 46]):
        await ws.send_json_auto_id({"type": "vigie/card/wind", "bbox": bad})
        reply = await ws.receive_json()
        assert not reply["success"] and reply["error"]["code"] == "invalid_format"

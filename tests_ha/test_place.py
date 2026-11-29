"""The card's Place page (``vigie/card/place``, ADR 0057 of the API): the known risks of the place (``GET /v1/risks/place``,
read once a day) and the rivers and groundwater near it (``GET /v1/water/levels``, every 15 minutes), trimmed to what the page
draws. The answers are those of Nîmes, worked out by the API's services from the answers of Géorisques and Hub'Eau recorded on
2026-11-29 (``fixtures/README.md``); the entry is the one of Biarritz, the instance is mocked."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.vigie.weather_data import place_risks, water_levels

from .conftest import recorded, setup_entry
from .payloads import URL

RISKS = recorded("risks_nimes_2026-11-29.json")
WATER = recorded("water_nimes_2026-11-29.json")


@pytest.fixture(autouse=True)
def _frozen(freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-11-29T12:00:00+00:00")


async def ask(hass_ws_client: WebSocketGenerator, hass: HomeAssistant, message: dict[str, Any]) -> dict[str, Any]:
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(message)
    return await client.receive_json()


def place(aioclient_mock: AiohttpClientMocker, *, risks_status: int = 200, water_status: int = 200) -> None:
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}/v1/risks/place", json=RISKS if risks_status == 200 else {"detail": "Not Found"}, status=risks_status)
    aioclient_mock.get(f"{URL}/v1/water/levels", json=WATER if water_status == 200 else {"detail": "Not Found"}, status=water_status)


def calls(aioclient_mock: AiohttpClientMocker, path: str) -> list[Any]:
    return [call[1] for call in aioclient_mock.mock_calls if call[1].path == path]


async def test_the_place_is_read_at_the_place_of_the_entry_then_kept(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    place(aioclient_mock)
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/place"})
    assert answer["success"], answer
    data = answer["result"]
    assert set(data) == {"language", "risks", "water"}
    # Both asked at the place of the entry (the card never says where it is).
    weather = biarritz_entry.runtime_data.weather
    for path in ("/v1/risks/place", "/v1/water/levels"):
        [url] = calls(aioclient_mock, path)
        assert (url.query["lat"], url.query["lon"]) == (f"{weather.latitude:.5f}", f"{weather.longitude:.5f}")
    assert [r["id"] for r in data["risks"]["natural"]] == [
        "flood", "groundwater_flooding", "earthquake", "ground_movement", "clay_shrink_swell", "forest_fire", "radon",
    ]  # fmt: skip
    assert data["water"]["main"]["code"] == "Y351402001" and len(data["water"]["main"]["series"]) == 49
    # Another screen within 15 minutes: nothing read again. Past 15 minutes, the water only, behind the copy served at once.
    await ask(hass_ws_client, hass, {"type": "vigie/card/place"})
    assert len(calls(aioclient_mock, "/v1/water/levels")) == 1 and len(calls(aioclient_mock, "/v1/risks/place")) == 1
    weather._water.read_at -= 15 * 60 + 1
    again = await ask(hass_ws_client, hass, {"type": "vigie/card/place"})
    await hass.async_block_till_done()
    assert again["result"]["water"] == data["water"]
    assert len(calls(aioclient_mock, "/v1/water/levels")) == 2 and len(calls(aioclient_mock, "/v1/risks/place")) == 1


async def test_an_instance_older_than_the_page_gives_nothing_to_draw(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    place(aioclient_mock, risks_status=404, water_status=404)
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/place"})
    assert answer["success"] and answer["result"]["risks"] is None and answer["result"]["water"] is None


async def test_an_unknown_entry_is_refused(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    place(aioclient_mock)
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/place", "entry_id": "nope"})
    assert not answer["success"] and answer["error"]["code"] == "not_found"
    assert calls(aioclient_mock, "/v1/risks/place") == []


def test_what_the_page_does_not_draw_is_left_out() -> None:
    risks = place_risks(RISKS)
    assert risks is not None
    # Only the risks Géorisques names for the place, without its words in French nor the position asked.
    assert all(set(r) == {"id", "at_place", "in_commune"} for r in risks["natural"] + risks["technological"])
    assert {r["id"] for r in risks["technological"]} == {"industrial_sites", "hazardous_pipelines", "soil_pollution", "mining"}
    assert "lat" not in risks and "note" not in risks and risks["commune"] == {"name": "Nîmes", "insee": "30189"}
    assert risks["seismic_zone"]["zone"] == 2 and risks["industrial_sites"]["total"] == 92
    water = water_levels(WATER)
    assert water is not None
    assert all("lat" not in r and "change_m" not in r for r in water["rivers"]) and len(water["rivers"]) == 4
    assert set(water["main"]["series"][0]) == {"t", "height_m", "flow_m3s"}
    assert water["groundwater"]["season_class"] == "very_high" and "aquifer" not in water["groundwater"]
    assert place_risks({"detail": "x"}) is None and water_levels(None) is None

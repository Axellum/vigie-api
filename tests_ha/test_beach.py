"""The beaches of the card's Sea page (``vigie/card/beach``): the forecast of a spot hour by hour (``GET /v1/surf/spots/{spot}``),
its verdicts (``GET /v1/activities/{spot}``), the water at its cell (``GET /v1/point`` with the sea) and its monitored bathing
site (``GET /v1/sea/places``), trimmed to what the page draws and kept for 30 minutes (the bathing site for a day).

The forecast, the verdicts and the bathing sites are real answers for the Plage des Corsaires, recorded on 2026-11-27 at
17:11 UTC; the clock is frozen just after."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.vigie.const import (
    BEACH_HOURS,
    BEACH_OUTLOOK_HOURS,
    BEACH_WEATHER_DAYS,
    BEACH_WEATHER_HOURS,
    MAX_BEACHES,
)
from custom_components.vigie.weather_data import (
    bathing_site,
    beach_activities,
    beach_forecast,
    beach_outlook,
    beach_seabed,
    beach_weather,
)

from .conftest import SPOT, recorded, setup_entry
from .payloads import URL

READ_UTC = 1_795_799_503  # 2026-11-27 17:11:43 UTC
OUTLOOK_KEYS = {
    "time_utc", "daylight", "waves_m", "swell_m", "swell_s", "swell_deg", "swell_kw_m", "wind_kmh", "gust_kmh", "wind_deg", "wind_rel",
    "tide_m", "points", "out_of",
}
FORECAST = recorded(f"surfspot_{SPOT}_2026-11-27.json")
ACTIVITIES = recorded(f"activities_{SPOT}_2026-11-27.json")
BATHING = recorded(f"seaplaces_{SPOT}_2026-11-27.json")
POINT = recorded("point_biarritz_2026-11-22.json")
SEABED = recorded(f"seabed_{SPOT}_2026-12-15.json")
NOT_SURVEYED = recorded("seabed_not-surveyed_2026-12-15.json")


@pytest.fixture(autouse=True)
def _frozen(freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-11-27T17:12:00+00:00")


async def ask(hass_ws_client: WebSocketGenerator, hass: HomeAssistant, message: dict[str, Any]) -> dict[str, Any]:
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(message)
    return await client.receive_json()


def beach(
    aioclient_mock: AiohttpClientMocker, *, bathing: Any = None, bathing_status: int = 200, forecast_status: int = 200, seabed: Any = None, seabed_status: int = 200
) -> None:
    """The routes of a beach, as the instance answered them for the Plage des Corsaires (after ``mock_instance``)."""
    aioclient_mock.get(f"{URL}/v1/surf/spots/{SPOT}", json=FORECAST, status=forecast_status)
    aioclient_mock.get(f"{URL}/v1/surf/spots/{SPOT}/seabed", json=SEABED if seabed is None else seabed, status=seabed_status)
    aioclient_mock.get(f"{URL}/v1/sea/places", json=BATHING if bathing is None else bathing, status=bathing_status)


def calls(aioclient_mock: AiohttpClientMocker, path: str) -> list[Any]:
    return [call[1] for call in aioclient_mock.mock_calls if call[1].path == path]


async def test_a_beach_is_its_forecast_its_verdicts_its_water_and_its_bathing_site_then_kept_30_minutes(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    await setup_entry_with(hass, mock_instance, biarritz_entry, aioclient_mock)
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/beach", "spot": SPOT})
    assert answer["success"], answer
    data = answer["result"]
    assert data["language"] == hass.config.language
    # The spot: its name and distance (the list of the editor), its facing, bottom and lifeguards (the forecast).
    spot = data["spot"]
    assert spot["id"] == SPOT and spot["name"] == "Plage des Corsaires" and spot["distance_km"] > 0
    assert spot["facing_deg"] == 296 and spot["bottom"] == "sand" and spot["lifeguarded"] is True
    # Its hours: from the one under way to 27 hours ahead, without the ratings of the surf page.
    hours = data["forecast"]["hours"]
    assert hours[0]["time_utc"] <= READ_UTC < hours[0]["time_utc"] + 3600
    assert hours[-1]["time_utc"] <= READ_UTC + BEACH_HOURS * 3600 and len(hours) == BEACH_HOURS + 1
    assert set(hours[0]) == {"time_utc", "daylight", "waves", "swell", "secondary_swell", "wind_wave_height_m", "wind", "tide", "swell_power_kw_m", "swell_angle_deg"}
    assert hours[0]["wind"]["relative"] in {"onshore", "offshore", "cross_shore"} and "rating" not in hours[0]
    assert data["forecast"]["attribution"] == FORECAST["attribution"]
    # Its verdicts over the same hours, the tide of a day and a half, the sun.
    acts = data["activities"]
    assert [a["id"] for a in acts["activities"]] == ["surf", "kite", "boat", "shore_fishing"]
    assert all(len(a["hours"]) == len(hours) for a in acts["activities"])
    assert acts["tide"]["extremes"] and acts["tide"]["coefficients_estimated"] and acts["sun"]
    # The water of the ocean model at its cell, and the bathing site of the beach with its class.
    assert data["water"]["sea_surface_temperature_c"] == POINT["marine"]["sea_surface_temperature_c"]
    assert set(data["water"]) <= {"sea_surface_temperature_c", "sea_state_label", "wave_height_m", "stale", "attribution"}
    site = data["bathing"]
    assert site["name"] == "Les Corsaires" and site["quality"] == "excellent" and site["distance_km"] == 0.2
    assert "Qualité des sites de baignade" in site["attribution"]
    # The Surf page: the next 72 hours in short, with the rating of ours; the Beach page: the air at the spot, from the same point.
    outlook = data["outlook"]
    assert outlook[0]["time_utc"] <= READ_UTC < outlook[0]["time_utc"] + 3600 and outlook[-1]["time_utc"] <= READ_UTC + BEACH_OUTLOOK_HOURS * 3600
    assert len(outlook) > len(hours) and all(set(h) == OUTLOOK_KEYS for h in outlook)
    assert outlook[0]["swell_m"] == hours[0]["swell"]["height_m"] and outlook[0]["wind_rel"] == hours[0]["wind"]["relative"]
    assert any(h["points"] is not None and h["out_of"] for h in outlook)
    air = data["weather"]
    assert air["current"]["temp_c"] == POINT["current"]["temp_c"] and air["current"]["weather_code"] == POINT["current"]["weather_code"]
    assert all(READ_UTC - 3600 <= h["time_utc"] <= READ_UTC + BEACH_WEATHER_HOURS * 3600 for h in air["hourly"])
    assert 0 < len(air["daily"]) <= BEACH_WEATHER_DAYS and air["daily"][0]["tmax"] == POINT["daily"][0]["tmax"]
    # The sea floor of the spot, as the instance bundles it (a survey of 2020-2022, never filled in).
    floor = data["seabed"]
    assert floor["profiles"] == SEABED["profiles"] and floor["profile"]["step_m"] == 5 and floor["derived"] == SEABED["derived"]
    assert "2020" in floor["survey"] and "IGN69" in floor["vertical_reference"] and "Shom" in floor["attribution"]
    assert "derived_note" not in floor and "status" not in floor
    # What was asked: the forecast of three days, the point at the spot with the sea, the bathing sites within 2 km, the floor.
    assert [url.query["days"] for url in calls(aioclient_mock, f"/v1/surf/spots/{SPOT}")] == ["3"]
    assert len(calls(aioclient_mock, f"/v1/surf/spots/{SPOT}/seabed")) == 1
    assert [(url.query["lat"], url.query["lon"], url.query["marine"]) for url in calls(aioclient_mock, "/v1/point")][-1] == ("43.50740", "-1.53750", "true")
    sea = calls(aioclient_mock, "/v1/sea/places")
    assert [(url.query["type"], url.query["near_lat"], url.query["radius_km"]) for url in sea] == [("bathing", "43.50740", "2")]
    # Another screen within 30 minutes: nothing read again. Later: the forecast, the water and the verdicts, not the site.
    points = len(calls(aioclient_mock, "/v1/point"))
    await ask(hass_ws_client, hass, {"type": "vigie/card/beach", "spot": SPOT})
    assert len(calls(aioclient_mock, f"/v1/surf/spots/{SPOT}")) == 1 and len(calls(aioclient_mock, "/v1/point")) == points
    weather = biarritz_entry.runtime_data.weather
    kept = weather._beaches[SPOT]
    for part in (kept.forecast, kept.water, weather._activities[SPOT]):
        part.read_at -= 1801
    await ask(hass_ws_client, hass, {"type": "vigie/card/beach", "spot": SPOT})
    assert len(calls(aioclient_mock, f"/v1/surf/spots/{SPOT}")) == 2 and len(calls(aioclient_mock, "/v1/point")) == points + 1
    assert len(calls(aioclient_mock, f"/v1/activities/{SPOT}")) == 2 and len(calls(aioclient_mock, "/v1/sea/places")) == 1
    assert len(calls(aioclient_mock, f"/v1/surf/spots/{SPOT}/seabed")) == 1  # a survey of 2020-2022: read once a day


async def setup_entry_with(hass: HomeAssistant, mock_instance: Callable[..., None], entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker, **kw: Any) -> None:
    mock_instance(activities=ACTIVITIES)  # the verdicts read with the forecast, not those of the 22nd
    beach(aioclient_mock, **kw)
    await setup_entry(hass, entry)


async def test_a_spot_far_from_the_place_is_read_and_one_the_instance_does_not_have_is_refused(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    """A beach kept with a star on the Map page can be far from the place (ADR 0048): any spot of the instance is read, with
    its distance; an id the instance does not have is refused, and nothing is asked for it."""
    await setup_entry_with(hass, mock_instance, biarritz_entry, aioclient_mock)
    far = "trevou-treguignec-plage-de-trestel"  # in Brittany, beyond the spots the editor offers
    assert far not in [spot["id"] for spot in (await ask(hass_ws_client, hass, {"type": "vigie/card/spots"}))["result"]]
    aioclient_mock.get(f"{URL}/v1/surf/spots/{far}", json=FORECAST)
    aioclient_mock.get(f"{URL}/v1/surf/spots/{far}/seabed", json=NOT_SURVEYED)
    aioclient_mock.get(f"{URL}/v1/activities/{far}", json=ACTIVITIES)
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/beach", "spot": far})
    assert answer["success"], answer
    assert answer["result"]["spot"]["distance_km"] > 400 and answer["result"]["activities"]["activities"]
    assert answer["result"]["seabed"] is None  # outside the survey: nothing is drawn from a floor nobody measured
    assert [call[1].query["days"] for call in aioclient_mock.mock_calls if call[1].path == f"/v1/surf/spots/{far}"] == ["3"]
    unknown = await ask(hass_ws_client, hass, {"type": "vigie/card/beach", "spot": "nowhere-plage"})
    assert not unknown["success"] and unknown["error"]["code"] == "not_found"
    assert not [call for call in aioclient_mock.mock_calls if call[1].path.endswith("/nowhere-plage")]


async def test_without_the_bathing_sites_the_rest_of_the_beach_is_there(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    """An instance older than ``/v1/sea/places`` answers 404: no site, never a guess; the forecast and the verdicts stay."""
    await setup_entry_with(hass, mock_instance, biarritz_entry, aioclient_mock, bathing={"detail": "Not Found"}, bathing_status=404)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/beach", "spot": SPOT}))["result"]
    assert data["bathing"] is None and data["forecast"]["hours"] and data["activities"]["activities"]


async def test_an_instance_without_the_sea_floor_leaves_the_rest_of_the_beach(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    """An instance older than ``/v1/surf/spots/{id}/seabed`` answers 404: no floor, never a guess; the rest stays."""
    await setup_entry_with(hass, mock_instance, biarritz_entry, aioclient_mock, seabed={"detail": "Not Found"}, seabed_status=404)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/beach", "spot": SPOT}))["result"]
    assert data["seabed"] is None and data["forecast"]["hours"] and data["outlook"] and data["weather"]["current"]


async def test_a_forecast_that_does_not_answer_leaves_the_verdicts(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    await setup_entry_with(hass, mock_instance, biarritz_entry, aioclient_mock, forecast_status=502)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/beach", "spot": SPOT}))["result"]
    assert data["forecast"] is None and data["water"] is None and data["bathing"] is None
    assert data["outlook"] is None and data["weather"] is None
    assert data["spot"]["name"] == "Plage des Corsaires" and data["activities"]["activities"]


async def test_the_beaches_kept_are_the_last_ones_asked(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    await setup_entry_with(hass, mock_instance, biarritz_entry, aioclient_mock)
    spots = [spot["id"] for spot in (await ask(hass_ws_client, hass, {"type": "vigie/card/spots"}))["result"]][: MAX_BEACHES + 1]
    for spot in spots:
        aioclient_mock.get(f"{URL}/v1/surf/spots/{spot}", json=FORECAST)
        aioclient_mock.get(f"{URL}/v1/surf/spots/{spot}/seabed", json=NOT_SURVEYED)
        aioclient_mock.get(f"{URL}/v1/activities/{spot}", json=ACTIVITIES)
    for spot in spots:
        assert (await ask(hass_ws_client, hass, {"type": "vigie/card/beach", "spot": spot}))["success"]
    assert list(biarritz_entry.runtime_data.weather._beaches) == spots[1:]


def test_the_bathing_site_is_the_beach_s_own_not_a_lake_behind_it_nor_another_beach() -> None:
    spot = FORECAST["spot"]
    assert bathing_site(BATHING, spot)["name"] == "Les Corsaires"
    # A pond 500 m straight inland (the beach faces 296°): left out; the same pond counts when the facing is unknown.
    pond = {**BATHING["places"][0], "id": "bathing-pond", "name": "Étang", "lat": spot["lat"] - 0.002, "lon": spot["lon"] + 0.005}
    assert bathing_site({**BATHING, "places": [pond]}, spot) is None
    assert bathing_site({**BATHING, "places": [pond]}, {**spot, "facing_deg": None})["name"] == "Étang"
    # Farther than 1 km: another beach. Another kind of place is never one.
    far = {**BATHING["places"][0], "lat": spot["lat"] + 0.012}
    assert bathing_site({**BATHING, "places": [far]}, spot) is None
    assert bathing_site({**BATHING, "places": [{**BATHING["places"][0], "type": "port"}]}, spot) is None
    assert bathing_site(None, spot) is None and bathing_site(BATHING, {}) is None


def test_the_outlook_the_air_and_the_floor_are_trimmed_and_never_invented() -> None:
    outlook = beach_outlook(FORECAST, READ_UTC)
    assert outlook and outlook == sorted(outlook, key=lambda h: h["time_utc"]) and beach_outlook({"spot": {}}, READ_UTC) is None
    raw = next(h for h in FORECAST["hours"] if h["time_utc"] == outlook[3]["time_utc"])
    assert outlook[3]["swell_m"] == raw["swell"]["height_m"] and outlook[3]["tide_m"] == (raw.get("tide") or {}).get("height_m")
    assert outlook[3]["points"] == (raw.get("rating") or {}).get("points")
    # A value the instance did not give is None, never a number made up.
    blank = {"hours": [{"time_utc": READ_UTC}]}
    assert beach_outlook(blank, READ_UTC) == [{**dict.fromkeys(OUTLOOK_KEYS), "time_utc": READ_UTC}]
    air = beach_weather(POINT, READ_UTC)
    assert air and set(air["current"]) <= set(POINT["current"]) and beach_weather({"daily": []}, READ_UTC) is None
    without_now = beach_weather({**POINT, "current": None}, READ_UTC)  # hours into an outage: no "now", the days to come stay
    assert without_now is not None and without_now["current"] == {} and without_now["daily"] == air["daily"] != []
    assert beach_seabed(SEABED) and beach_seabed(NOT_SURVEYED) is None and beach_seabed(None) is None
    # The credit of the survey goes with its licence and « not for navigation », as the licence asks.
    kept = beach_seabed(SEABED)
    assert kept and kept["licence"].startswith("Licence Ouverte 2.0") and kept["not_for_navigation"] is True
    assert beach_seabed({**SEABED, "profiles": None}) is None


def test_the_air_of_the_beach_tab_reaches_as_far_as_its_table() -> None:
    # A real full answer of /v1/point (Lorient, 2026-12-11) gives 72 hours of air, none without its temperature or its rain: the
    # Beach tab keeps them all, as far as its table of BEACH_OUTLOOK_HOURS. It kept 48: past them the table showed "–" for the
    # air and the rain while the wind, the waves and the tide went on (seen on 2026-12-20).
    lorient = recorded("point_lorient_2026-12-11.json")
    air = beach_weather(lorient, lorient["server_utc"])
    assert air is not None and len(lorient["hourly"]) == 72
    assert [h["time_utc"] for h in air["hourly"]] == [h["time_utc"] for h in lorient["hourly"]]
    assert air["hourly"][-1]["time_utc"] - lorient["server_utc"] > 70 * 3600
    assert all(h["temp_c"] is not None and h["precipitation_mm"] is not None for h in air["hourly"])
    assert BEACH_WEATHER_HOURS == BEACH_OUTLOOK_HOURS


def test_the_trimmed_answers_keep_only_the_window() -> None:
    hours = beach_forecast(FORECAST, READ_UTC)["hours"]
    assert len(hours) == BEACH_HOURS + 1 and beach_forecast({"spot": {}}, READ_UTC) is None
    acts = beach_activities(ACTIVITIES, READ_UTC)
    tide = acts["tide"]["extremes"]
    assert all(READ_UTC - 12 * 3600 <= e["time_utc"] <= READ_UTC + BEACH_OUTLOOK_HOURS * 3600 for e in tide)
    # The ribbon of the Sea page has 72 hours: the high and low waters the API serves past a day and a half are kept (it served
    # 56 hours); a day and a half left the third day of the ribbon without them.
    assert max(e["time_utc"] for e in tide) > READ_UTC + 50 * 3600
    assert set(acts["activities"][0]) == {"id", "available", "verdict", "reason", "best_slot", "hours"}

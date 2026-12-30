"""The stations of the card's Mountain page (``vigie/card/mountain``): the weather at the top and at the base of a station, each
at its altitude (``GET /v1/point?elevation=``), its avalanche bulletin (``GET /v1/avalanches``) and the snow on the ground from
its base to its top (``GET /v1/snow/depth``), trimmed to what the page draws and kept for 10 minutes. An altitude nobody typed is
the one of the station's ski area (``GET /v1/ski/areas``): the one chosen in the editor, else the one of its name, else the one it
stands in; ``vigie/card/ski_areas`` gives the editor the areas near a station."""

from __future__ import annotations

import gzip
import json
import re
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.vigie.const import MAX_STATIONS, NEARBY_AREAS, SELDOM_RETRY_S, SKI_RUNS_SHOWN
from custom_components.vigie.weather_data import (
    _folded,
    mountain_avalanches,
    mountain_point,
    mountain_snow,
    nearby_areas,
    pick_ski_area,
    same_name,
    ski_areas_near,
    ski_runs,
)

from .conftest import recorded, setup_entry
from .payloads import URL, station_point

CHAMONIX = recorded("point_chamonix_2026-11-22.json")
AVALANCHES = recorded("avalanches_chamonix_2026-11-27.json")
SNOW = recorded("snow_chamonix_2026-11-29.json")
STATION = {"lat": 45.92, "lon": 6.87, "base_m": 1350, "top_m": 2400}
SKI_CHAMONIX = recorded("skiareas_chamonix_2026-12-13.json")
SKI_CAUTERETS = recorded("skiareas_cauterets_2026-12-13.json")
NO_AREA = {**SKI_CHAMONIX, "count": 0, "returned": 0, "areas": []}
VALLEY = {"lat": 42.889, "lon": -0.114}  # the valley of Cauterets: Luz Ardiden 2.9 km away, Cauterets 3.1 km
CAUTERETS, LUZ = "ski-cauterets-e610", "ski-luz-ardiden-0b20"


def snapped(height: int) -> int:
    """The altitude a real instance reads at for ``height``: its default grid of 50 m (``VIGIE_GRID_ELEVATION_M``)."""
    return 50 * round(height / 50)


@pytest.fixture(autouse=True)
def _frozen(freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-11-22T20:20:00+00:00")


async def ask(hass_ws_client: WebSocketGenerator, hass: HomeAssistant, message: dict[str, Any]) -> dict[str, Any]:
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(message)
    return await client.receive_json()


def mountain(
    aioclient_mock: AiohttpClientMocker,
    *,
    top: Any = None,
    base: Any = None,
    avalanches: Any = None,
    avalanches_status: int = 200,
    snow: Any = None,
    snow_status: int = 200,
    areas: Any = None,
    areas_status: int = 200,
    heights: tuple[int, ...] = (),
    runs: Any = None,
) -> None:
    """The instance as a station reads it: the top at 2 400 m, the base at 1 350 m (or at the cell, without an altitude), the
    bulletin of Chamonix recorded on 2026-11-27; no ski area near unless ``areas`` is given, the weather at the ``heights`` of
    the areas too, read at the altitude snapped to the instance's 50 m grid as the real one does (2 420 m at 2 400 m)."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}/v1/ski/areas", json=NO_AREA if areas is None else areas, status=areas_status)
    for height in heights:
        aioclient_mock.get(f"{URL}/v1/point", params={"elevation": str(height)}, json=station_point(CHAMONIX, snapped(height), -3.0))
    aioclient_mock.get(f"{URL}/v1/point", params={"elevation": "2400"}, json=station_point(CHAMONIX, 2400, -8.0) if top is None else top)
    aioclient_mock.get(f"{URL}/v1/point", params={"elevation": "1350"}, json=station_point(CHAMONIX, 1350, -1.5) if base is None else base)
    aioclient_mock.get(f"{URL}/v1/point", json=CHAMONIX)  # no altitude asked: the cell's
    aioclient_mock.get(f"{URL}/v1/avalanches", json=AVALANCHES if avalanches is None else avalanches, status=avalanches_status)
    aioclient_mock.get(f"{URL}/v1/snow/depth", json=SNOW if snow is None else snow, status=snow_status)
    # The runs of an area: none from an instance without the route (404), the public one until it has it.
    pistes = re.compile(rf"^{re.escape(URL)}/v1/ski/pistes/")
    if isinstance(runs, int):  # the instance failing (a status of 500 or more)
        aioclient_mock.get(pistes, json={"detail": "down"}, status=runs)
    else:
        aioclient_mock.get(pistes, json={"detail": "Not Found"} if runs is None else runs, status=404 if runs is None else 200)


def calls(aioclient_mock: AiohttpClientMocker, path: str) -> list[Any]:
    return [call[1] for call in aioclient_mock.mock_calls if call[1].path == path]


async def test_a_station_is_read_at_its_top_and_its_base_with_its_bulletin_then_kept_10_minutes(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    mountain(aioclient_mock)
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **STATION})
    assert answer["success"], answer
    data = answer["result"]
    assert data["elevation_ignored"] is False and data["language"] == hass.config.language
    top, base = data["top"], data["base"]
    assert top["coordinates"]["elevation_m"] == 2400 and base["coordinates"]["elevation_m"] == 1350
    # Two reads of the point, at the two altitudes, without the sea; one of the bulletin, at the station.
    points = calls(aioclient_mock, "/v1/point")
    assert sorted(url.query["elevation"] for url in points) == ["1350", "2400"]
    assert all(url.query["marine"] == "false" and url.query["compact"] == "false" for url in points)
    assert [(url.query["lat"], url.query["lon"]) for url in calls(aioclient_mock, "/v1/avalanches")] == [("45.92000", "6.87000")]
    # Trimmed to what the page draws: no sea, no air, no nowcast; the hours with their freezing level.
    assert set(top) == {"coordinates", "utc_offset_s", "server_utc", "weather_provider", "weather_attribution", "current", "hourly", "daily"}
    assert top["hourly"][0]["temp_c"] == round(CHAMONIX["hourly"][0]["temp_c"] - 8.0, 1) and top["hourly"][0]["freezing_level_m"] == 1500
    assert "cloud_low_pct" not in top["hourly"][0] and top["daily"][0]["snowfall_cm"] == 15.0
    assert base["hourly"][0]["temp_c"] == round(CHAMONIX["hourly"][0]["temp_c"] - 1.5, 1)
    avalanches = data["avalanches"]
    assert avalanches["status"] == "active" and avalanches["region_name"] == "Mont-Blanc" and avalanches["max_danger_level"] == 3
    bulletin = avalanches["bulletins"][0]
    assert bulletin["danger_ratings"] == AVALANCHES["bulletins"][0]["danger_ratings"]
    assert [p["problem_type"] for p in bulletin["avalanche_problems"]] == ["wind_slab", "gliding_snow"]
    assert "snowpack_comment" not in bulletin and "comment" not in bulletin["tendency"][0]
    # The snow from the base to the top asked, at the station; trimmed to what the page draws.
    [snow_url] = calls(aioclient_mock, "/v1/snow/depth")
    assert dict(snow_url.query) == {"lat": "45.92000", "lon": "6.87000", "base_m": "1350", "top_m": "2400"}
    snow = data["snow"]
    assert set(snow) == {"status", "massif", "model_date", "levels", "station", "derived", "attribution"}
    assert snow["levels"][0] == {"elevation_m": 2400, "depth_cm": 125, "interpolated": False} and snow["station"]["name"] == "LA FLEGERE"
    # A second ask, from another screen, within 10 minutes: nothing read again; 10 minutes later, the three again.
    await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **STATION})
    assert len(calls(aioclient_mock, "/v1/point")) == 2 and len(calls(aioclient_mock, "/v1/avalanches")) == 1
    assert len(calls(aioclient_mock, "/v1/snow/depth")) == 1
    station = next(iter(biarritz_entry.runtime_data.weather._stations.values()))
    for part in (station.top, station.base, station.avalanches, station.snow):
        part.read_at -= 601
    await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **STATION})
    assert len(calls(aioclient_mock, "/v1/point")) == 4 and len(calls(aioclient_mock, "/v1/avalanches")) == 2
    assert len(calls(aioclient_mock, "/v1/snow/depth")) == 2


async def test_without_the_altitude_of_the_base_nor_a_ski_area_the_base_is_the_cell(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    mountain(aioclient_mock)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", "lat": 45.92, "lon": 6.87, "top_m": 2400}))["result"]
    assert data["top"]["coordinates"]["elevation_m"] == 2400 and "elevation_m" not in data["base"]["coordinates"]
    assert sorted(url.query.get("elevation", "cell") for url in calls(aioclient_mock, "/v1/point")) == ["2400", "cell"]
    assert data["elevation_ignored"] is False and data["area"] is None and (data["top_m"], data["base_m"]) == (2400, None)
    # The base is the cell's, whose altitude the recorded answer does not give: no snow from an unknown base.
    assert data["snow"] is None and calls(aioclient_mock, "/v1/snow/depth") == []


async def test_an_instance_older_than_the_altitude_is_said_and_never_drawn_as_top_and_base(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    """An instance older than ``elevation`` ignores it and answers at its cell's altitude: the top and the base would be alike."""
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    mountain(aioclient_mock, top=CHAMONIX, base=CHAMONIX)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **STATION}))["result"]
    assert data["top"] is None and data["base"] is None and data["elevation_ignored"] is True
    assert data["avalanches"]["status"] == "active"  # the bulletin does not depend on it


async def test_an_instance_without_the_avalanche_route_gives_the_weather_alone(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    mountain(aioclient_mock, avalanches={"detail": "Not Found"}, avalanches_status=404)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **STATION}))["result"]
    assert data["avalanches"] is None and data["top"]["coordinates"]["elevation_m"] == 2400


@pytest.mark.parametrize(
    "station",
    [
        {"lat": 45.92, "lon": 6.87, "top_m": 9001},
        {"lat": 45.92, "lon": 6.87, "top_m": 2400, "base_m": -501},
        {"lat": 91, "lon": 6.87, "top_m": 2400},
        {"lat": 45.92, "lon": 181, "top_m": 2400},
        {"lat": 45.92, "lon": 6.87, "top_m": "haut"},
        {"lat": 45.92, "lon": 6.87, "ski_area": "x" * 81},
        {"lat": 45.92, "lon": 6.87, "name": 12},
    ],
)
async def test_an_impossible_station_is_refused_without_asking_the_instance(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
    station: dict[str, Any],
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    mountain(aioclient_mock)
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **station})
    assert not answer["success"] and answer["error"]["code"] == "invalid_format"
    assert not calls(aioclient_mock, "/v1/point") and not calls(aioclient_mock, "/v1/avalanches") and not calls(aioclient_mock, "/v1/ski/areas")


async def test_at_most_six_stations_are_kept_the_oldest_asked_goes_first(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    mountain(aioclient_mock)
    for k in range(MAX_STATIONS + 1):
        await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **STATION, "lat": 45.0 + k / 10})
    kept = biarritz_entry.runtime_data.weather._stations
    assert len(kept) == MAX_STATIONS and (45.0, 6.87, 1350, 2400) not in kept and (45.6, 6.87, 1350, 2400) in kept


def test_what_the_page_does_not_draw_is_left_out() -> None:
    assert mountain_point({"detail": "Not Found"}, 2400) is None and mountain_point(None, None) is None
    assert mountain_point(station_point(CHAMONIX, 2400, -8.0), 1350) is None  # answered at another altitude than asked
    assert mountain_point(CHAMONIX, 2400) is None  # an instance older than `elevation`: no altitude in its answer
    assert mountain_point(station_point(CHAMONIX, None, -8.0), 2400) is None
    # Snapped to the instance's grid (50 m by default, at most 1 000 m): the altitude it read at, within half a step.
    assert mountain_point(station_point(CHAMONIX, 2400, -8.0), 2420)["coordinates"]["elevation_m"] == 2400
    assert mountain_point(station_point(CHAMONIX, 2000, -8.0), 2420) is not None
    assert mountain_point(station_point(CHAMONIX, 3000, -8.0), 2420) is None
    assert mountain_avalanches("not an answer") is None
    expired = {**AVALANCHES, "bulletins": [{**AVALANCHES["bulletins"][0], "is_expired": True}]}
    assert mountain_avalanches(expired)["bulletins"] == []
    outside = {"status": "outside_coverage", "note": "…", "bulletins": [], "attribution": None}
    assert mountain_avalanches(outside) == {"status": "outside_coverage", "attribution": None, "bulletins": []}


async def test_an_instance_without_the_snow_route_gives_the_rest(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    mountain(aioclient_mock, snow={"detail": "Not Found"}, snow_status=404)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **STATION}))["result"]
    assert data["snow"] is None and data["top"] is not None and data["avalanches"]["status"] == "active"


def test_the_snow_is_trimmed_and_anything_else_is_none() -> None:
    kept = ("status", "massif", "model_date", "levels", "station", "derived", "attribution")
    assert mountain_snow({"detail": "Not Found"}) is None and mountain_snow(None) is None
    assert mountain_snow({**SNOW, "note": "x"}) == {key: SNOW[key] for key in kept}


# ------------------------------------------------------------------------------------------------------- the ski area's altitudes
async def test_a_station_without_altitudes_takes_those_of_the_ski_area_of_its_name(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    """The owner's station, named with a slip ("coterets") between Luz Ardiden (2.9 km) and Cauterets (3.1 km): the nearest would
    be the wrong one, the name gives Cauterets, its highest lift end the top and its lowest the base."""
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    mountain(aioclient_mock, areas=SKI_CAUTERETS, heights=(2420, 1730))
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **VALLEY, "name": "coterets"}))["result"]
    assert data["area"] == {
        "id": CAUTERETS, "name": "Cauterets", "distance_km": 3.1, "foot_m": 1730, "top_m": 2420, "country": "FR", "lat": 42.8825, "lon": -0.1644
    }
    assert (data["top_m"], data["base_m"]) == (2420, 1730)
    # The weather of each, read at the altitude the instance snapped it to: drawn, not taken for an instance too old for altitudes.
    assert data["top"]["coordinates"]["elevation_m"] == 2400 and data["base"]["coordinates"]["elevation_m"] == 1750
    assert data["elevation_ignored"] is False and data["avalanches"]["status"] == "active"
    asked = calls(aioclient_mock, "/v1/ski/areas")[0].query
    assert dict(asked) == {"near_lat": "42.88900", "near_lon": "-0.11400", "radius_km": "30", "limit": "12"}
    snow = calls(aioclient_mock, "/v1/snow/depth")[0].query
    assert (snow["base_m"], snow["top_m"]) == ("1730", "2420")


async def test_a_typed_altitude_wins_and_the_one_left_out_is_the_area_s(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    mountain(aioclient_mock, areas=SKI_CAUTERETS, heights=(1730, 2420))
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **VALLEY, "name": "Cauterets", "top_m": 2400}))["result"]
    assert (data["top_m"], data["base_m"], data["area"]["id"]) == (2400, 1730, CAUTERETS)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **VALLEY, "name": "Cauterets", "base_m": 1350}))["result"]
    assert (data["top_m"], data["base_m"], data["area"]["id"]) == (2420, 1350, CAUTERETS)
    # A foot above the top typed is not a base: the base is then the cell's.
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **VALLEY, "name": "Cauterets", "top_m": 1350}))["result"]
    assert (data["top_m"], data["base_m"]) == (1350, None)
    # Both typed: no area is looked for (nor said).
    before = len(calls(aioclient_mock, "/v1/ski/areas"))
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **VALLEY, **{k: STATION[k] for k in ("top_m", "base_m")}, "name": "Cauterets"}))["result"]
    assert data["area"] is None and (data["top_m"], data["base_m"]) == (2400, 1350) and len(calls(aioclient_mock, "/v1/ski/areas")) == before


async def test_the_area_chosen_wins_over_the_name_and_one_no_longer_near_is_none_not_another(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    mountain(aioclient_mock, areas=SKI_CAUTERETS, heights=(2485, 1690))
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **VALLEY, "name": "coterets", "ski_area": LUZ}))["result"]
    assert (data["area"]["name"], data["top_m"], data["base_m"]) == ("Luz Ardiden", 2485, 1690)
    points = len(calls(aioclient_mock, "/v1/point"))
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **VALLEY, "name": "coterets", "ski_area": "ski-nowhere-0000"}))["result"]
    assert data == {"language": hass.config.language, "top": None, "base": None, "avalanches": None, "snow": None, "elevation_ignored": False,
                    "area": None, "top_m": None, "base_m": None, "runs": None, "landscape_area": None, "nearby": []}
    assert len(calls(aioclient_mock, "/v1/point")) == points  # nothing read at a height nobody gave


async def test_without_a_name_the_area_is_the_one_the_station_stands_in_and_none_farther(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    mountain(aioclient_mock, areas=SKI_CHAMONIX, heights=(3771, 1030))
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", "lat": 45.92, "lon": 6.87}))["result"]
    assert (data["area"]["name"], data["top_m"], data["base_m"]) == ("Aiguille du Midi (Chamonix)", 3771, 1030)  # 0.2 km away
    mountain(aioclient_mock, areas=SKI_CAUTERETS)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **VALLEY}))["result"]
    assert data["area"] is None and data["top_m"] is None and data["top"] is None  # the nearest is 2.9 km away
    assert not calls(aioclient_mock, "/v1/point") and not calls(aioclient_mock, "/v1/avalanches")


async def test_the_areas_of_a_place_are_read_once_a_day_and_an_instance_without_them_gives_none(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    no_stream: None,
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    mountain(aioclient_mock, areas=SKI_CAUTERETS, heights=(2420, 1730))
    for name in ("coterets", "Cauterets", None):
        message = {"type": "vigie/card/ski_areas", **VALLEY} | ({"name": name} if name else {})
        answer = (await ask(hass_ws_client, hass, message))["result"]
        assert answer["auto"] == (CAUTERETS if name else None) and len(answer["areas"]) == 11
    await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **VALLEY, "name": "coterets"})
    assert len(calls(aioclient_mock, "/v1/ski/areas")) == 1
    assert answer["areas"][0] == {
        "id": LUZ, "name": "Luz Ardiden", "distance_km": 2.9, "foot_m": 1690, "top_m": 2485, "country": "FR", "lat": 42.8804, "lon": -0.0676
    }
    # An instance older than the route (another place, not read yet): no list, no area, the top to be typed.
    mountain(aioclient_mock, areas={"detail": "Not Found"}, areas_status=404)
    answer = (await ask(hass_ws_client, hass, {"type": "vigie/card/ski_areas", "lat": 45.0, "lon": 6.0, "name": "Cauterets"}))["result"]
    assert answer == {"areas": None, "auto": None}
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", "lat": 45.0, "lon": 6.0, "name": "Cauterets"}))["result"]
    assert data["top_m"] is None and data["area"] is None


def test_a_name_with_a_slip_or_a_part_of_the_area_s_is_its_name() -> None:
    assert same_name("coterets", "Cauterets") and same_name("CAUTERETS", "Cauterets") and same_name("Saint Lary", "Domaine de Saint-Lary")
    assert same_name("Megève", "Megeve") and same_name("Luz", "Luz Ardiden") and same_name("Grand Tourmalet", "Grand Tourmalet (La Mongie)")
    assert not same_name("coterets", "Luz Ardiden") and not same_name("Les Angles", "Les Arcs") and not same_name("", "Cauterets")
    assert not same_name("Luc", "Luz Ardiden")  # three letters: no slip allowed
    areas = ski_areas_near(SKI_CAUTERETS)
    assert pick_ski_area(areas, area_id=None, name="coterets")["id"] == CAUTERETS
    assert pick_ski_area(areas, area_id=LUZ, name="coterets")["id"] == LUZ
    assert pick_ski_area(areas, area_id=None, name=None) is None and pick_ski_area([], area_id=None, name="Cauterets") is None
    assert ski_areas_near({"detail": "Not Found"}) is None and ski_areas_near({"areas": [{"id": 1}, "x"]}) == []


def stretch(name: str | None, top: float, bottom: float, grade: str | None = "easy", aspect: str | None = "N", length: float = 500.0,
            line: tuple[tuple[float, float], tuple[float, float]] | None = None) -> dict[str, Any]:
    """A line of ``/v1/ski/pistes/{id}``: a stretch of OpenStreetMap, with what the page reads of it (the rest left out); ``line``,
    its two ends ([lon, lat], downhill)."""
    out = {"name": name, "top_m": top, "bot_m": bottom, "difficulty": grade, "exposure_cardinal": aspect, "length_3d_m": length, "open_status": None}
    if line is not None:
        out["coords"] = [list(line[0]), [line[0][0] + 0.0001, line[0][1] - 0.0001], list(line[1])]
    return out


RUNS = {
    "status": "available",
    "area_id": CAUTERETS,
    "name": "Cauterets",
    "osm_data_utc": "2026-12-20T00:00:00Z",
    "ign_read_utc": "2026-12-21T00:00:00Z",
    "attribution": "Pistes © OpenStreetMap contributors (ODbL) | Altitudes: IGN RGE ALTI (Licence Ouverte 2.0)",
    "pistes": [
        # one run in three stretches, the same name written two ways: one line, from its highest point to its lowest, its hardest grade,
        # facing where most of its drop faces (the 400 m facing NE weigh more than the 50 m facing S)
        # (the three end to end, the last one's top 80 m from the foot of the second: one chain)
        stretch("Combe Vioz", 2400.4, 2000.0, "intermediate", "NE", line=((-0.1500, 42.9000), (-0.1450, 42.8960))),
        stretch("Combé Vioz", 1800.0, 1750.0, "easy", "S", line=((-0.1408, 42.8925), (-0.1400, 42.8920))),
        stretch("Combe  vioz", 2000.0, 1800.0, "advanced", "NE", line=((-0.1450, 42.8960), (-0.1410, 42.8930))),
        # two runs of one name in two valleys, 4 km apart: two lines, never one from the top of the one to the foot of the other
        stretch("Variante", 2300.0, 2150.0, "easy", "W", line=((-0.1000, 42.9000), (-0.1020, 42.8990))),
        stretch("Variante", 1700.0, 1600.0, "easy", "E", line=((-0.1500, 42.8700), (-0.1480, 42.8690))),
        stretch(None, 2300.0, 2200.0),  # a link without a name: no line
        stretch("Plat", 1900.0, 1890.0, "novice", "flat"),
        stretch("Haut perché", 2500.0, 2300.0, None, None),
        stretch("À l'envers", 1500.0, 1600.0),  # its top under its bottom: not a run the page can draw
    ],
}


def test_the_runs_of_an_area_one_line_a_name() -> None:
    assert ski_runs({"detail": "Not Found"}) is None and ski_runs(None) is None
    outside = ski_runs({"status": "outside_coverage", "area_id": "ski-abries-ebfb", "pistes": [], "attribution": "x"})
    assert outside == {"status": "outside_coverage", "area_id": "ski-abries-ebfb", "attribution": "x", "count": 0,
                       "aspects": dict.fromkeys(("N", "NE", "E", "SE", "S", "SW", "W", "NW"), 0), "runs": []}
    runs = ski_runs(RUNS)
    assert runs["count"] == 5 and runs["status"] == "available" and runs["attribution"] == RUNS["attribution"]
    assert runs["runs"] == [
        {"name": "Haut perché", "top_m": 2500, "bot_m": 2300, "grade": None, "length_m": 500, "aspect": None},
        {"name": "Combé Vioz", "top_m": 2400, "bot_m": 1750, "grade": "advanced", "length_m": 1500, "aspect": "NE"},
        {"name": "Variante", "top_m": 2300, "bot_m": 2150, "grade": "easy", "length_m": 500, "aspect": "W"},
        {"name": "Plat", "top_m": 1900, "bot_m": 1890, "grade": "novice", "length_m": 500, "aspect": "flat"},
        {"name": "Variante", "top_m": 1700, "bot_m": 1600, "grade": "easy", "length_m": 500, "aspect": "E"},
    ]
    # a flat run, or one without its aspect, in no sector
    assert (runs["aspects"]["NE"], runs["aspects"]["W"], runs["aspects"]["E"], sum(runs["aspects"].values())) == (1, 1, 1, 3)
    many = {**RUNS, "pistes": [stretch(f"Piste {k}", 2000.0 + k, 1500.0) for k in range(SKI_RUNS_SHOWN + 5)]}
    shown = ski_runs(many)
    assert shown["count"] == SKI_RUNS_SHOWN + 5 and len(shown["runs"]) == SKI_RUNS_SHOWN and shown["runs"][0]["name"] == f"Piste {SKI_RUNS_SHOWN + 4}"


def test_no_run_of_the_pilot_areas_spans_more_than_its_stretches() -> None:
    # Every pilot area of the API (its own files): a run gathered of several stretches spans no more than their drops end to end,
    # give or take the links between them; before the stretches had to touch, Les 3 Vallées had a "Rhodos" from 2 400 to 1 400 m.
    files = sorted((Path(__file__).resolve().parent.parent / "app" / "data" / "ski-pistes").glob("*.json.gz"))
    assert len(files) >= 15
    for path in files:
        answer = {**json.loads(gzip.decompress(path.read_bytes())), "status": "available"}
        drops: dict[str, list[float]] = {}
        for piece in answer["pistes"]:
            if piece.get("name") and piece["top_m"] >= piece["bot_m"]:
                drops.setdefault(_folded(" ".join(piece["name"].split())[:60]), []).append(piece["top_m"] - piece["bot_m"])
        runs = ski_runs(answer)
        assert runs["count"] >= 1, path.name
        for run in runs["runs"]:
            total = sum(drops[_folded(run["name"])])
            assert run["top_m"] - run["bot_m"] <= total + 150, (path.name, run)


def test_the_areas_near_a_station_leave_its_own_out() -> None:
    areas = ski_areas_near(SKI_CAUTERETS)
    near = nearby_areas(areas, CAUTERETS)
    assert len(near) == NEARBY_AREAS and CAUTERETS not in [a["id"] for a in near] and near[0]["id"] == LUZ
    assert {"lat", "lon"} <= set(near[0]) and nearby_areas(None, None) == []


async def test_the_runs_of_the_station_s_area_are_read_once_a_day_and_its_neighbours_listed(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    mountain(aioclient_mock, areas=SKI_CAUTERETS, heights=(1730, 2420), runs=RUNS)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **VALLEY, "name": "Cauterets"}))["result"]
    assert [r["name"] for r in data["runs"]["runs"]] == ["Haut perché", "Combé Vioz", "Variante", "Plat", "Variante"]
    [read] = [call for call in aioclient_mock.mock_calls if call[1].path.startswith("/v1/ski/pistes/")]
    assert read[1].path == f"/v1/ski/pistes/{CAUTERETS}"
    assert (data["landscape_area"]["id"], data["landscape_area"]["country"]) == (CAUTERETS, "FR")
    assert [a["id"] for a in data["nearby"]] == [LUZ, "ski-hautacam-1023", "ski-grand-tourmalet-2f2a", "ski-gourette-a41e"]
    # asked again: the runs are not read again (a day), nor the areas
    await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **VALLEY, "name": "Cauterets"})
    assert len([c for c in aioclient_mock.mock_calls if c[1].path.startswith("/v1/ski/pistes/")]) == 1
    assert len(calls(aioclient_mock, "/v1/ski/areas")) == 1


async def test_a_failed_read_of_the_runs_is_not_tried_again_at_every_opening(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    no_stream: None,
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    mountain(aioclient_mock, areas=SKI_CAUTERETS, heights=(1730, 2420), runs=503)
    reads = lambda: len([c for c in aioclient_mock.mock_calls if c[1].path.startswith("/v1/ski/pistes/")])  # noqa: E731
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **VALLEY, "name": "Cauterets"}))["result"]
    assert data["runs"] is None and data["top"] is not None and reads() >= 1
    failed = reads()
    # opened again within ten minutes: the page comes without the runs, and they are not asked again
    freezer.tick(timedelta(seconds=SELDOM_RETRY_S - 60))
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **VALLEY, "name": "Cauterets"}))["result"]
    assert data["runs"] is None and reads() == failed
    # past them, asked again, and drawn once they come
    mountain(aioclient_mock, areas=SKI_CAUTERETS, heights=(1730, 2420), runs=RUNS)
    freezer.tick(timedelta(seconds=120))
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **VALLEY, "name": "Cauterets"}))["result"]
    assert data["runs"]["count"] == 5


async def test_an_instance_without_the_runs_gives_the_page_without_them(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_instance: Callable[..., None],
    biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    no_stream: None,
) -> None:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    mountain(aioclient_mock, areas=SKI_CAUTERETS, heights=(1730, 2420))
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **VALLEY, "name": "Cauterets"}))["result"]
    assert data["runs"] is None and data["top"] is not None and data["area"]["id"] == CAUTERETS and len(data["nearby"]) == NEARBY_AREAS
    # no area for the station (none of its name, none it stands in): no runs asked, the areas near still listed
    mountain(aioclient_mock, areas=SKI_CAUTERETS, runs=RUNS)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/mountain", **VALLEY, **{k: STATION[k] for k in ("top_m", "base_m")}}))["result"]
    assert data["runs"] is None and not [c for c in aioclient_mock.mock_calls if c[1].path.startswith("/v1/ski/pistes/")]
    assert data["nearby"][0]["id"] == LUZ

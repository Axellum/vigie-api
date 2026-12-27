"""The Home Assistant integration (``custom_components/vigie``) reads ``GET /v1/vigilances``, ``GET /v1/earthquakes``, when its
experimental option is ticked ``GET /v1/experimental/prealert``, and when its option "Weather and card" is ticked (ADR 0042)
``GET /v1/point`` (and every 5 minutes ``GET /v1/rain/soon`` for the rain of now), ``/v1/tides``, ``/v1/climate/normals``, ``/v1/stations/wind``, ``/v1/surf/spots`` and
``/v1/activities/{spot_id}``, ``/v1/forest-fire``, ``/v1/pollen-index``, ``/v1/soil-moisture``, ``/v1/sargassum/gases`` and ``/v1/sky/eclipses`` (the list, then the next eclipse seen), and for the card's Sea page ``/v1/surf/spots/{spot_id}`` and
``/v1/sea/places``: keep what it reads true.

The integration is tested in its own environment (``tests_ha/``, Python and Home Assistant of their own, see
``docs/home-assistant.md``). Here, in the API's own CI, the answers its tests use are checked against the API's
models, so they cannot drift from the real shape: the recorded real answer, the builders, and the fake instance.
"""

from __future__ import annotations

import ast
import datetime
import importlib.util
import json
import threading
import typing
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from pydantic import BaseModel

from app.models.activities import ActivitiesForecast, ActivitiesOverview
from app.models.avalanches import AvalancheResponse
from app.models.beaches import SkiAreaList
from app.models.climate import ClimateNormalsResponse
from app.models.climate_recent import ClimateRecentResponse
from app.models.earthquakes import EarthquakesResponse
from app.models.forest_fire import ForestFireResponse
from app.models.place_risks import PlaceRisksResponse
from app.models.pollen_index import PollenIndexResponse
from app.models.prealert import PrealertResponse
from app.models.radar import RadarFrance
from app.models.rain_soon import RainSoonResponse
from app.models.sargassum import SargassumGasesResponse
from app.models.schemas import PointResponse, PointsResponse, SeverityLevel
from app.models.sea_buoys import SeaBuoys
from app.models.sea_places import PlaceList
from app.models.seabed import SpotSeabed
from app.models.ski_snow_summary import SkiSnowSummaryResponse
from app.models.sky import EclipseDetail, EclipseList
from app.models.snow import SnowDepthResponse
from app.models.soil_moisture import SoilMoistureResponse
from app.models.stations import StationWindMap
from app.models.surf import SurfForecast, SurfOverview, SurfSpots
from app.models.tides import TidesResponse
from app.models.towns_weather import TownsWeatherResponse
from app.models.vigilance import VigilanceCoverage, VigilancePhenomenon, VigilancesResponse
from app.models.water_levels import WaterLevelsResponse
from app.models.wind_field import WindFieldMap
from tests_ha import payloads
from tools import fake_instance

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = sorted((ROOT / "tests_ha" / "fixtures").glob("vigilances_*.json"))
QUAKE_FIXTURES = sorted((ROOT / "tests_ha" / "fixtures").glob("earthquakes_*.json"))
PREALERT_FIXTURES = sorted((ROOT / "tests_ha" / "fixtures").glob("prealert_*.json"))
# The answers the option "Weather and card" reads, by the model of their route.
WEATHER_MODELS: dict[str, type[BaseModel]] = {
    "point_": PointResponse,
    "points_": PointsResponse,
    "tides_": TidesResponse,
    "normals_": ClimateNormalsResponse,
    "stationwind_": StationWindMap,
    "spots_": SurfSpots,
    "surfspot_": SurfForecast,
    "seabed_": SpotSeabed,
    "seaplaces_": PlaceList,
    "activities_": ActivitiesForecast,
    "forestfire_": ForestFireResponse,
    "avalanches_": AvalancheResponse,
    "activitiesoverview_": ActivitiesOverview,
    "surfoverview_": SurfOverview,
    "windfield_": WindFieldMap,
    "seabuoys_": SeaBuoys,
    "radar_": RadarFrance,
    "snow_": SnowDepthResponse,
    "risks_": PlaceRisksResponse,
    "water_": WaterLevelsResponse,
    "pollenindex_": PollenIndexResponse,
    "soilmoisture_": SoilMoistureResponse,
    "climaterecent_": ClimateRecentResponse,
    "sargassumgases_": SargassumGasesResponse,
    "eclipses_": EclipseList,
    "eclipse_": EclipseDetail,
    "skiareas_": SkiAreaList,
    "skisnowsummary_": SkiSnowSummaryResponse,
    "townsweather_": TownsWeatherResponse,
}
WEATHER_FIXTURES = sorted(path for prefix in WEATHER_MODELS for path in (ROOT / "tests_ha" / "fixtures").glob(f"{prefix}*.json"))
# The file the website of the instance makes of `/v1/tides` (`/data/tide-ports.json`): not an answer of the API, it has no model
# here. How the integration reads it is tested in `tests_ha/test_map_tides.py`.
WEBSITE_FIXTURES = sorted((ROOT / "tests_ha" / "fixtures").glob("tideports_*.json"))


def test_every_recorded_answer_is_checked() -> None:
    assert FIXTURES and QUAKE_FIXTURES and PREALERT_FIXTURES
    assert all(any(path.name.startswith(prefix) for path in WEATHER_FIXTURES) for prefix in WEATHER_MODELS)
    every = FIXTURES + QUAKE_FIXTURES + PREALERT_FIXTURES + WEATHER_FIXTURES + WEBSITE_FIXTURES
    assert sorted((ROOT / "tests_ha" / "fixtures").glob("*.json")) == sorted(every)


@pytest.mark.parametrize("path", WEATHER_FIXTURES, ids=lambda p: p.name)
def test_the_recorded_weather_answers_are_answers_of_the_api(path: Path) -> None:
    model = next(model for prefix, model in WEATHER_MODELS.items() if path.name.startswith(prefix))
    raw = json.loads(path.read_text(encoding="utf-8"))
    model.model_validate(raw)


def test_the_hours_builder_makes_hours_of_the_api() -> None:
    """``hourly`` of ``/v1/point`` (API ADR 0040): the builder of the integration's tests makes hours of the API."""
    raw = json.loads((ROOT / "tests_ha" / "fixtures" / "point_biarritz_2026-11-22.json").read_text(encoding="utf-8"))
    raw["hourly"] = payloads.hourly(raw["server_utc"], [(14.9, 70.0, 0.4, 61, True), (12.0, None, None, 3, False)])
    response = PointResponse.model_validate(raw)
    assert raw["hourly"] == [json.loads(hour.model_dump_json()) for hour in response.hourly or []]  # every field, and none more


def test_the_station_builder_of_the_integration_tests_makes_answers_of_the_api() -> None:
    """``payloads.station_point``: a recorded point as asked at an altitude (``GET /v1/point?elevation=``), with the freezing level
    of its hours and the fresh snow of its days, is an answer of the API."""
    raw = payloads.station_point(json.loads((ROOT / "tests_ha" / "fixtures" / "point_chamonix_2026-11-22.json").read_text(encoding="utf-8")), 2400, -8.0)
    response = PointResponse.model_validate(raw)
    assert response.coordinates.elevation_m == 2400
    assert [hour.freezing_level_m for hour in response.hourly or []] == [hour["freezing_level_m"] for hour in raw["hourly"]]
    assert [day.snowfall_cm for day in response.daily] == [day["snowfall_cm"] for day in raw["daily"]]


@pytest.mark.parametrize("path", PREALERT_FIXTURES, ids=lambda p: p.name)
def test_the_recorded_pre_alert_answers_are_answers_of_the_api(path: Path) -> None:
    raw = json.loads(path.read_text(encoding="utf-8"))
    response = PrealertResponse.model_validate(raw)
    assert response.experimental is True and response.official is False and response.days and response.attribution
    assert raw == json.loads(response.model_dump_json())  # every field the API sends, and none it does not


def test_the_pre_alert_builders_of_the_integration_tests_make_answers_of_the_api() -> None:
    days = [payloads.prealert_day("2026-10-25", 2, rain=payloads.prealert_phenomenon(61.0, 2), wind=payloads.prealert_phenomenon(None, None))]
    for answer in (payloads.prealert_response(days), payloads.prealert_response([], run_utc=None)):
        response = PrealertResponse.model_validate(answer)
        assert answer == json.loads(response.model_dump_json())


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.name)
def test_the_recorded_answers_are_answers_of_the_api(path: Path) -> None:
    response = VigilancesResponse.model_validate(json.loads(path.read_text(encoding="utf-8")))
    assert response.vigilances and response.coverage


@pytest.mark.parametrize("path", QUAKE_FIXTURES, ids=lambda p: p.name)
def test_the_recorded_earthquake_answers_are_answers_of_the_api(path: Path) -> None:
    raw = json.loads(path.read_text(encoding="utf-8"))
    response = EarthquakesResponse.model_validate(raw)
    assert response.sources and response.attribution
    assert len(response.earthquakes) == raw["count"]  # a quiet day (Biarritz, 2026-11-22) is an answer too
    assert raw == json.loads(response.model_dump_json())  # every field the API sends, and none it does not


def test_the_earthquake_builders_of_the_integration_tests_make_answers_of_the_api() -> None:
    quakes = [payloads.earthquake(), payloads.earthquake("emsc_x", sources=("EMSC",), depth_km=None), payloads.earthquake("usgs_y", sources=("USGS", "EMSC"), tsunami=True)]
    for answer in (payloads.earthquakes_response(quakes), payloads.earthquakes_response([], answered=(False, False))):
        response = EarthquakesResponse.model_validate(answer)
        assert answer == json.loads(response.model_dump_json())


def test_the_forest_fire_builder_of_the_integration_tests_makes_answers_of_the_api() -> None:
    unsaid = [payloads.forest_fire(None, None, reference_time=None, status=status) for status in ("out_of_season", "unavailable")]
    for answer in (payloads.forest_fire(), payloads.forest_fire(4, 3), *unsaid):
        response = ForestFireResponse.model_validate(answer)
        assert answer == json.loads(response.model_dump_json())


def test_the_builders_of_the_integration_tests_make_answers_of_the_api() -> None:
    every_phenomenon = [
        payloads.vigilance(f"w{i}", phenomenon=phenomenon.value, original=phenomenon.value.title(), level=level.value)
        for i, (phenomenon, level) in enumerate((p, SeverityLevel.ORANGE) for p in VigilancePhenomenon)
    ]
    river = payloads.vigilance("vigicrues:GA32", source="vigicrues", phenomenon="flood", original="3", distance_km=3.9, codes=(("VIGICRUES_SECTION", "GA32"),))
    without_level = payloads.vigilance("none", level=None, phenomenon=None, original=None)
    for answer in (
        payloads.response(every_phenomenon + [river, without_level], [payloads.coverage(), payloads.coverage("vigicrues", status="stale")]),
        payloads.response([], sources=[], note="No official warning source covers this point.", attribution=None),
        payloads.response([], [payloads.coverage(status="unavailable", not_matchable=None)]),
    ):
        VigilancesResponse.model_validate(answer)


def test_the_rain_soon_builders_of_the_integration_tests_make_answers_of_the_api() -> None:
    at = 1_795_353_210
    for answer in (
        payloads.rain_soon(at),
        payloads.rain_soon(at, wet=False, at_mm_h=0.0, near_mm_h=0.0),
        payloads.rain_soon(at, source="forecast"),
        payloads.rain_soon(at, status="unknown"),
    ):
        response = RainSoonResponse.model_validate(answer)
        assert answer == json.loads(response.model_dump_json())


def test_the_weather_code_of_now_of_the_integration_is_the_one_of_the_api() -> None:
    """``custom_components/vigie/rain_now.py`` sets the weather code from the rain of now of ``/v1/rain/soon`` (which carries no
    code) as the API sets it in ``/v1/point`` (``weather_code_now``, ADR 0082, 0100 and 0101): same code for every model code, class
    measured on the place, within 1 km and within 5 km, forecast's step of now and temperature."""
    from app.services.rain_now import RainNow, weather_code_now

    spec = importlib.util.spec_from_file_location("vigie_rain_now", ROOT / "custom_components" / "vigie" / "rain_now.py")
    assert spec is not None and spec.loader is not None
    rule = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rule)
    image = 1_795_353_000
    read_at = image + 210
    classes = (0.0, 0.1, 0.4, 0.5, 1.0, 2.0, 2.5, 4.0, 7.6, 8.0, 16.0, 32.0)
    models = (None, 0, 1, 2, 3, 45, 48, 51, 53, 55, 56, 61, 63, 65, 66, 71, 75, 77, 80, 81, 82, 85, 95, 99)
    steps = (None, 0.0, 0.09, 0.1, 0.36, 2.5, 7.6)  # the forecast's step of now (None: no steps)
    checked = 0
    for model in models:
        for temp in (None, -3.0, 0.4, 0.5, 15.0):
            current = {"weather_code": model, "temp_c": temp}
            assert rule.weather_code_of_now(current, {"wet_now": True, "wet_now_source": "forecast"}, read_at) == (weather_code_now(model, None, temp), None)
            for at_mm_h in classes:
                for near_mm_h in (near for near in classes if near >= at_mm_h):
                    for far_mm_h in sorted({None, near_mm_h, max(near_mm_h, 0.5), 4.0, 16.0}, key=lambda v: -1 if v is None else v):
                        if far_mm_h is not None and far_mm_h < near_mm_h:
                            continue
                        now = RainNow(image_utc=image, at_mm_h=at_mm_h, near_mm_h=near_mm_h, far_mm_h=far_mm_h)
                        for step in steps:
                            place = {
                                "wet_now": now.wet_with(step),
                                "wet_now_source": "radar",
                                "radar_mm_h": at_mm_h,
                                "radar_near_mm_h": near_mm_h,
                                "radar_far_mm_h": far_mm_h,
                                "start_utc": None if step is None else image,
                                "rate_5m_mm_h": [] if step is None else [step] + [0.0] * 11,
                            }
                            code = weather_code_now(model, now, temp, step)
                            case = (model, temp, at_mm_h, near_mm_h, far_mm_h, step)
                            assert rule.weather_code_of_now(current, place, read_at) == (code, model if code != model else None), case
                            if code != model:  # read again later: the model's code is the one kept by the read of /v1/point
                                kept = {**current, "weather_code": code, "model_weather_code": model}
                                assert rule.weather_code_of_now(kept, place, read_at) == (code, model), case
                            checked += 1
    assert checked > 50000


def integration_constant(name: str) -> object:
    """A literal tuple assigned at the top level of the integration's ``models.py`` (read without importing Home Assistant)."""
    tree = ast.parse((ROOT / "custom_components" / "vigie" / "models.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == name for target in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found")


def test_the_levels_and_statuses_the_integration_reads_are_the_ones_of_the_api() -> None:
    assert integration_constant("LEVEL_ORDER") == tuple(level.value.lower() for level in SeverityLevel)
    assert integration_constant("COVERAGE_STATUSES") == typing.get_args(VigilanceCoverage.model_fields["status"].annotation)


def test_the_families_the_integration_reads_are_the_ones_of_the_api() -> None:
    from app.services.events import FAMILY_OF_PHENOMENON

    assert integration_constant("FAMILY_OF_PHENOMENON") == FAMILY_OF_PHENOMENON


def test_the_fake_instance_speaks_the_language_of_the_api() -> None:
    assert fake_instance.PHENOMENA == tuple(phenomenon.value for phenomenon in VigilancePhenomenon)
    assert fake_instance.LEVELS == ("YELLOW", "ORANGE", "RED")
    scenario = fake_instance.Scenario()
    scenario.set("wind", "YELLOW", now=1_800_000_000)
    scenario.set("flood", "RED", now=1_800_000_000)
    scenario.set("wind", "ORANGE", now=1_800_000_100)  # raised: a new identifier, as MeteoAlarm re-issues it
    answer = fake_instance.vigilances(scenario, 45.0, 5.0, 5.0, now=1_800_000_100)
    parsed = VigilancesResponse.model_validate(answer)
    assert [(v.level, v.phenomenon) for v in parsed.vigilances] == [(SeverityLevel.RED, VigilancePhenomenon.FLOOD), (SeverityLevel.ORANGE, VigilancePhenomenon.WIND)]
    assert [v.id for v in parsed.vigilances] == ["fake:2", "fake:3"]
    assert "SIMULATION" in (parsed.attribution or "") and all("SIMULATION" in (v.event or "") for v in parsed.vigilances)
    assert scenario.remove("wind") and not scenario.remove("wind")
    scenario.clear()
    assert VigilancesResponse.model_validate(fake_instance.vigilances(scenario, 45.0, 5.0, 5.0)).vigilances == []
    health = fake_instance.health()
    assert health["status"] == "ok" and isinstance(health["version"], str) and health["scheduler"] == {"running": False}


def test_the_replay_serves_the_recorded_answers_moved_to_now() -> None:
    """``tools/fake_instance.py --replay``: the answers stay answers of the API, and now falls where it fell at the read."""
    replay = fake_instance.Replay(ROOT / "tests_ha" / "fixtures")
    recorded = json.loads((ROOT / "tests_ha" / "fixtures" / fake_instance.REPLAY_ROUTES["/v1/point"]).read_text(encoding="utf-8"))
    later = replay.read_utc + 3 * 86400 + 600
    for route, name in fake_instance.REPLAY_ROUTES.items():
        model = next(model for prefix, model in {**WEATHER_MODELS, "earthquakes_": EarthquakesResponse}.items() if name.startswith(prefix))
        model.model_validate(replay.answer(route, now=later))
    moved = replay.answer("/v1/point", now=later)
    assert moved["short_term"]["steps"][0]["time_utc"] == recorded["short_term"]["steps"][0]["time_utc"] + later - replay.read_utc
    point = PointResponse.model_validate(moved)
    assert point.server_utc == later
    assert [day.date for day in point.daily] == [
        (datetime.date.fromisoformat(day["date"]) + datetime.timedelta(days=3)).isoformat() for day in recorded["daily"]
    ]
    normals = ClimateNormalsResponse.model_validate(replay.answer("/v1/climate/normals", now=later))
    assert normals.records.gust_ms.date == "2019-11-03"  # a record keeps its date
    answer = replay.vigilances(fake_instance.Scenario(), now=later)
    assert abs(VigilancesResponse.model_validate(answer).server_utc - later) < 60  # read a few seconds after the point
    assert replay.answer("/v1/earthquakes", now=later)["generated_utc"] == later  # read hours after the point: moved from its own read
    assert replay.answer("/v1/experimental/prealert", now=later) is None  # nothing recorded: the fake instance answers 404
    # The places asked without a point: the catalogue of the Map page; with a point, the bathing sites near the beach.
    catalogue = PlaceList.model_validate(replay.answer("/v1/sea/places", now=later, catalogue=True))
    assert catalogue.count == len(catalogue.places) > 50 and {place.type for place in catalogue.places} >= {"port", "bathing"}
    assert PlaceList.model_validate(replay.answer("/v1/sea/places", now=later)).count < catalogue.count
    # A station of the Mountain page: the point of Chamonix at the altitude asked, the hours with a freezing level; the bulletin's
    # times, texts, moved from its own read.
    top = PointResponse.model_validate(replay.answer("/v1/point", now=later, elevation_m=2400))
    base = PointResponse.model_validate(replay.answer("/v1/point", now=later, elevation_m=1350))
    assert top.coordinates.elevation_m == 2400 and base.coordinates.elevation_m == 1350
    assert all(high.temp_c < low.temp_c and high.freezing_level_m == low.freezing_level_m for high, low in zip(top.hourly or [], base.hourly or [], strict=True))
    bulletin = json.loads((ROOT / "tests_ha" / "fixtures" / fake_instance.REPLAY_ROUTES["/v1/avalanches"]).read_text(encoding="utf-8"))
    moved_bulletin = AvalancheResponse.model_validate(replay.answer("/v1/avalanches", now=later)).bulletins[0]
    read = datetime.datetime.fromisoformat(bulletin["server_utc"].replace("Z", "+00:00"))
    until = datetime.datetime.fromisoformat(bulletin["bulletins"][0]["valid_until"].replace("Z", "+00:00"))
    assert moved_bulletin.valid_until == until + datetime.timedelta(seconds=later - int(read.timestamp()))


def test_the_fake_instance_refuses_what_is_not_a_phenomenon_or_a_level() -> None:
    scenario = fake_instance.Scenario()
    with pytest.raises(ValueError):
        scenario.set("earthquake", "RED")
    with pytest.raises(ValueError):
        scenario.set("wind", "PURPLE")


def test_the_fake_instance_serves_over_http_on_the_loopback_only() -> None:
    scenario = fake_instance.Scenario()
    server = ThreadingHTTPServer(("127.0.0.1", 0), fake_instance.make_handler(scenario))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:

        def call(path: str, method: str = "GET") -> tuple[int, dict]:
            request = urllib.request.Request(base + path, method=method, data=b"" if method == "POST" else None)
            try:
                with urllib.request.urlopen(request, timeout=5) as reply:
                    return reply.status, json.loads(reply.read())
            except urllib.error.HTTPError as err:
                return err.code, json.loads(err.read())

        assert call("/v1/health")[1]["status"] == "ok"
        assert call("/v1/vigilances")[0] == 422  # a position is required, as on the real route
        assert call("/fake/set?phenomenon=wind&level=orange", "POST")[0] == 200
        status, body = call("/v1/vigilances?lat=45&lon=5&river_radius_km=7")
        parsed = VigilancesResponse.model_validate(body)
        assert status == 200 and parsed.query.river_radius_km == 7.0 and [v.level for v in parsed.vigilances] == [SeverityLevel.ORANGE]
        assert call("/fake/set?phenomenon=earthquake&level=RED", "POST")[0] == 422
        assert call("/fake/remove?phenomenon=wind", "POST")[1] == {"removed": True}
        assert call("/fake/clear", "POST")[0] == 200 and call("/fake")[1] == {"warnings": []}
        assert call("/nothing")[0] == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

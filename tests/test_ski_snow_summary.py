"""Precomputed snow summary for every ski area (``GET /v1/ski/snow-summary``) and non-blocking snowfall cache."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.attribution import CREDITS
from app.collectors.meteofrance_snow import MeteoFranceSnowModelCollector, SnowModelDay
from app.main import aggregator, app
from app.models.ski_snow_summary import SkiSnowSummaryResponse
from app.services import beaches, ski_snow_summary
from app.services import ski_snowfall as ss
from tests.helpers import Provider, SimClock
from tests.test_ski_snowfall import AREAS, Instances, set_time, snow_at

MODEL_FIXTURE = (Path(__file__).parent / "fixtures" / "meteofrance_snow" / "donnees_nivologiques_2026_extrait.csv.gz").read_bytes()
NOVEMBER_29 = datetime(2026, 11, 29, 9, 0, tzinfo=UTC).timestamp()


def _model_storage(content: bytes) -> Provider:
    def answer(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        if name == "donnees_nivologiques_2026.csv.gz":
            return httpx.Response(200, content=content)
        return httpx.Response(404)

    return Provider(answer=answer)


@pytest.fixture(autouse=True)
def _reset_summary_cache() -> None:
    ski_snow_summary.clear_cache()


# ============================================================================
# Pure snowline & fill ratio unit tests
# ============================================================================


def test_outside_coverage_returns_nulls_never_zero() -> None:
    day = SnowModelDay(date="2026-11-28", depths={3: {1200: 10, 1500: 30}})
    status, foot_cm, top_cm, snowline_m, ratio = ski_snow_summary.compute_area_snow(
        massif=None, foot_m=1000, top_m=2000, day=day
    )
    assert status == "outside_coverage"
    assert (foot_cm, top_cm, snowline_m, ratio) == (None, None, None, None)


def test_unavailable_when_day_missing_heights_invalid_or_out_of_model_bounds() -> None:
    day = SnowModelDay(date="2026-11-28", depths={3: {1200: 0, 1500: 20, 1800: 50}})
    assert ski_snow_summary.compute_area_snow(massif=3, foot_m=1200, top_m=1800, day=None) == (
        "unavailable",
        None,
        None,
        None,
        None,
    )
    assert ski_snow_summary.compute_area_snow(massif=3, foot_m=None, top_m=1800, day=day) == (
        "unavailable",
        None,
        None,
        None,
        None,
    )
    assert ski_snow_summary.compute_area_snow(massif=3, foot_m=1500, top_m=1500, day=day) == (
        "unavailable",
        None,
        None,
        None,
        None,
    )
    # top_m above model ceiling (1800) -> levels_between omits top_m -> unavailable
    assert ski_snow_summary.compute_area_snow(massif=3, foot_m=1200, top_m=2100, day=day) == (
        "unavailable",
        None,
        None,
        None,
        None,
    )
    # foot_m below model floor (1200) -> levels_between omits foot_m -> unavailable
    assert ski_snow_summary.compute_area_snow(massif=3, foot_m=900, top_m=1800, day=day) == (
        "unavailable",
        None,
        None,
        None,
        None,
    )
    # massif absent in model depths
    assert ski_snow_summary.compute_area_snow(massif=99, foot_m=1200, top_m=1800, day=day) == (
        "unavailable",
        None,
        None,
        None,
        None,
    )


def test_full_snow_coverage_sets_snowline_at_foot_and_ratio_one() -> None:
    day = SnowModelDay(date="2026-11-28", depths={3: {900: 5, 1200: 15, 1500: 40, 1800: 80}})
    status, foot_cm, top_cm, snowline_m, ratio = ski_snow_summary.compute_area_snow(
        massif=3, foot_m=1050, top_m=1700, day=day
    )
    assert status == "available"
    assert foot_cm == 10
    assert top_cm == 67
    assert snowline_m == 1050
    assert ratio == 1.0


def test_bare_rock_reserves_zero_ratio_and_null_snowline() -> None:
    day = SnowModelDay(date="2026-11-28", depths={3: {900: 0, 1200: 0, 1500: 0, 1800: 0}})
    status, foot_cm, top_cm, snowline_m, ratio = ski_snow_summary.compute_area_snow(
        massif=3, foot_m=1000, top_m=1750, day=day
    )
    assert status == "available"
    assert foot_cm == 0
    assert top_cm == 0
    assert snowline_m is None
    assert ratio == 0.0


def test_mid_mountain_snowline_scans_bottom_to_top() -> None:
    day = SnowModelDay(date="2026-11-28", depths={3: {900: 0, 1200: 0, 1500: 25, 1800: 60, 2100: 100}})
    status, foot_cm, top_cm, snowline_m, ratio = ski_snow_summary.compute_area_snow(
        massif=3, foot_m=1000, top_m=2000, day=day
    )
    assert status == "available"
    assert foot_cm == 0
    assert top_cm == 87
    assert snowline_m == 1500
    assert ratio == 0.5


def test_the_snowline_is_the_first_centimetre_of_snow() -> None:
    day = SnowModelDay(date="2026-11-28", depths={3: {900: 0, 1200: 1, 1500: 25, 1800: 60, 2100: 100}})
    assert ski_snow_summary.compute_area_snow(massif=3, foot_m=900, top_m=2100, day=day) == ("available", 0, 100, 1200, 0.75)


def test_snowline_at_top_clamps_ratio_to_minimum_0_05() -> None:
    day = SnowModelDay(date="2026-11-28", depths={3: {900: 0, 1200: 0, 1500: 0, 1800: 0, 2100: 30}})
    status, foot_cm, top_cm, snowline_m, ratio = ski_snow_summary.compute_area_snow(
        massif=3, foot_m=1000, top_m=2000, day=day
    )
    assert status == "available"
    assert foot_cm == 0
    assert top_cm == 20
    assert snowline_m == 2000
    assert ratio == 0.05


# ============================================================================
# SkiSnowfallService.latest_if_ready() non-blocking behavior
# ============================================================================


def test_latest_if_ready_is_non_blocking_when_empty_and_when_stale(sim_clock: SimClock) -> None:
    set_time(sim_clock, "2026-11-30T17:05:00")
    server = Instances()
    service = ss.SkiSnowfallService(
        AREAS,
        0.05,
        "http://gateway.test:8000",
        "http://open-meteo.test:8081/v1/forecast",
        http_client=Provider(answer=server).client(),
    )

    async def scenario() -> None:
        # Pending: must return (None, None, ()) without starting background refresh or hitting network.
        readings, etag, credits = service.latest_if_ready()
        await asyncio.sleep(0)
        assert (readings, etag, credits) == (None, None, ())
        assert service._refresh_task is None
        assert server.asked == []

        # Populate via explicit refresh.
        server.transform = lambda item: snow_at(item, {"2026-11-30T20:00": 4.5})
        assert await service.refresh()
        asked_count = len(server.asked)

        # Advance well past REFRESH_S: latest_if_ready() must still NOT trigger _start_refresh().
        set_time(sim_clock, "2026-11-30T22:00:00")
        readings, etag, credits = service.latest_if_ready()
        await asyncio.sleep(0)
        assert len(server.asked) == asked_count
        assert service._refresh_task is None
        assert readings is not None
        assert readings["ski-abries-ebfb"].snowfall_24h_cm == 4.5
        assert readings["ski-axamer-lizum"].snowfall_48h_cm == 4.5
        assert isinstance(etag, str) and etag.startswith('"')
        assert set(credits) == {"meteofrance_weather", "open_meteo"}

    asyncio.run(scenario())


# ============================================================================
# HTTP Route GET /v1/ski/snow-summary
# ============================================================================


def test_route_returns_all_catalog_areas_with_attributions_etag_and_304(
    monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock
) -> None:
    sim_clock.now = NOVEMBER_29 - SimClock.EPOCH
    storage = _model_storage(MODEL_FIXTURE)
    model = MeteoFranceSnowModelCollector(http_client=storage.client())
    monkeypatch.setattr(aggregator, "meteofrance_snow_model", model)

    # Empty snowfall service (pending): must stay non-blocking and return null snowfall fields.
    empty_snowfall = ss.SkiSnowfallService(ss.load_areas(), 0.05, None, None)
    monkeypatch.setattr(ss, "_shared", empty_snowfall)

    with TestClient(app) as client:
        first = client.get("/v1/ski/snow-summary")
        assert first.status_code == 200
        assert first.headers["cache-control"] == "public, max-age=900, stale-while-revalidate=3600"
        etag = first.headers["etag"]
        assert etag.startswith('"')

        body = first.json()
        parsed = SkiSnowSummaryResponse(**body)
        assert parsed.status == "ok"
        assert parsed.model_date == "2026-11-28"
        assert parsed.count == len(beaches.area_entries()) >= 2000

        by_id = {area["id"]: area for area in body["areas"]}
        # Chamonix / Mont-Blanc massif (code 3) area in fixture -> available
        chamonix = next(
            a for a in body["areas"] if a["massif_code"] == 3 and a["foot_m"] is not None and a["top_m"] is not None
        )
        assert chamonix["snow_model_status"] == "available"
        assert chamonix["massif_name"] == "Mont-Blanc"
        assert chamonix["foot_depth_cm"] is not None and chamonix["top_depth_cm"] is not None
        assert chamonix["snow_fill_ratio"] is not None and 0.0 <= chamonix["snow_fill_ratio"] <= 1.0
        assert chamonix["snowfall_24h_cm"] is None and chamonix["snowfall_48h_cm"] is None

        # French massif not in the 2-massif test fixture (e.g. Pyrenees / Vanoise) -> unavailable
        other_bra = next(a for a in body["areas"] if a["massif_code"] not in (None, 3, 6))
        assert other_bra["snow_model_status"] == "unavailable"
        assert other_bra["snow_fill_ratio"] is None and other_bra["snowline_m"] is None

        # Foreign area (e.g. Zermatt CH) -> outside_coverage
        zermatt = next(a for a in body["areas"] if a["country"] == "CH" and "Zermatt" in a["name"])
        assert zermatt["massif_code"] is None and zermatt["massif_name"] is None
        assert zermatt["snow_model_status"] == "outside_coverage"
        assert (zermatt["foot_depth_cm"], zermatt["top_depth_cm"], zermatt["snowline_m"], zermatt["snow_fill_ratio"]) == (
            None,
            None,
            None,
            None,
        )
        assert set(by_id) == {e.area.id for e in beaches.area_entries()}

        # Credits and disclaimer
        assert CREDITS["meteofrance_snow_model"].text in body["attribution"]
        assert CREDITS["osm_beaches_ski"].text in body["attribution"]
        assert CREDITS["copernicus_dem"].text in body["attribution"]
        assert CREDITS["ign_rge_alti"].text in body["attribution"]
        assert body["note"] == "Massif flat-ground snow model depth, not piste snowpack and not resort opening status. Not for safety."

        # Conditional 304 Not Modified
        cached_reply = client.get("/v1/ski/snow-summary", headers={"If-None-Match": etag})
        assert cached_reply.status_code == 304 and cached_reply.content == b""

        # Same ETag on second normal GET (pre-serialized cache hit, model fetched only once)
        second = client.get("/v1/ski/snow-summary")
        assert second.status_code == 200 and second.headers["etag"] == etag
        assert storage.count == 1


def test_route_merges_ready_snowfall_and_updates_etag(monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock) -> None:
    set_time(sim_clock, "2026-11-30T17:05:00")
    storage = _model_storage(MODEL_FIXTURE)
    monkeypatch.setattr(aggregator, "meteofrance_snow_model", MeteoFranceSnowModelCollector(http_client=storage.client()))

    all_areas = ss.load_areas()
    server = Instances()
    server.transform = lambda item: snow_at(item, {"2026-11-30T20:00": 7.2})
    snowfall = ss.SkiSnowfallService(
        all_areas,
        0.05,
        "http://gateway.test:8000",
        "http://open-meteo.test:8081/v1/forecast",
        http_client=Provider(answer=server).client(),
    )
    monkeypatch.setattr(ss, "_shared", snowfall)

    with TestClient(app) as client:
        before = client.get("/v1/ski/snow-summary")
        assert before.status_code == 200
        assert before.json()["areas"][0]["snowfall_24h_cm"] is None
        etag_before = before.headers["etag"]

        assert asyncio.run(snowfall.refresh())
        after = client.get("/v1/ski/snow-summary", headers={"If-None-Match": etag_before})
        assert after.status_code == 200
        assert after.headers["etag"] != etag_before

        body = after.json()
        abries = next(a for a in body["areas"] if a["id"] == "ski-abries-ebfb")
        assert abries["snowfall_24h_cm"] == 7.2
        assert abries["snowfall_48h_cm"] == 7.2
        assert CREDITS["meteofrance_weather"].text in body["attribution"]
        assert CREDITS["open_meteo"].text in body["attribution"]


def test_route_handles_unavailable_snow_model_gracefully(monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock) -> None:
    sim_clock.now = NOVEMBER_29 - SimClock.EPOCH
    failing_model = MeteoFranceSnowModelCollector(http_client=Provider(answer=lambda _: httpx.Response(404)).client())
    monkeypatch.setattr(aggregator, "meteofrance_snow_model", failing_model)
    monkeypatch.setattr(ss, "_shared", ss.SkiSnowfallService(ss.load_areas(), 0.05, None, None))

    with TestClient(app) as client:
        reply = client.get("/v1/ski/snow-summary")
        assert reply.status_code == 200
        body = reply.json()
        assert body["model_date"] is None
        french_bra = next(a for a in body["areas"] if a["massif_code"] == 3)
        assert french_bra["snow_model_status"] == "unavailable"
        assert french_bra["snow_fill_ratio"] is None
        foreign = next(a for a in body["areas"] if a["massif_code"] is None)
        assert foreign["snow_model_status"] == "outside_coverage"

    # Also verify service directly when model and snowfall_service are both None
    ski_snow_summary.clear_cache()
    body_bytes, _etag = asyncio.run(ski_snow_summary.answer(None, None))
    direct = json.loads(body_bytes)
    assert direct["model_date"] is None and direct["count"] == len(beaches.area_entries())


def test_snow_summary_is_in_openapi(monkeypatch: pytest.MonkeyPatch) -> None:
    with TestClient(app) as client:
        paths = client.get("/openapi.json").json()["paths"]
        assert "/v1/ski/snow-summary" in paths
        op = paths["/v1/ski/snow-summary"]["get"]
        assert op["tags"] == ["Weather"]
        assert "304" in op["responses"]
        assert json.loads(json.dumps(op))

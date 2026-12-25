"""Fine 0.01° forecast nodes in France for watched places, and their bounded cache (ADR 0098).

By default, ``GET /v1/point`` snaps the weather forecast to the 0.05° grid (about 5 km): towns, the map (``/v1/points``), the Home
Assistant card, the mobile app and any unkept place share one cache entry per 0.05° cell.

For a watched place in metropolitan France or Corsica, where the ``vigie-meteo`` gateway serves Météo-France's AROME France HD
(~1.5 km) on a self-hosted Open-Meteo instance (no Météo-France portal quota), a client may pass ``forecast_grid=0.01`` along with
the ``0.01°`` grid node nearest to the place (never a raw position, ADR 0092):

- two ``0.01°`` nodes 2.8 km apart inside the same ``0.05°`` cell above Grenoble (valley floor vs Chartreuse slope) get their own
  gateway forecast (temperature, wind, gusts, hourly series and first four days), while Open-Meteo's global completion stays shared
  at ``0.05°``, and a ``0.01°`` node that coincides with a ``0.05°`` node shares the ``0.05°`` entry directly;
- without ``forecast_grid`` (even with ``cell=0.01``, ``/v1/points`` or ``warm_point``), nothing changes;
- raw coordinates (on either axis), ``nan``/``inf``, disallowed grid steps, and ``forecast_grid=0.01`` outside metropolitan France
  and Corsica are rejected (422);
- fine ``0.01°`` entries live in their own bounded true-LRU budget inside ``MeteoFranceWeatherCollector`` (promoting ``daily`` on
  hits after +15 min) and never evict ``0.05°`` cells or their ``evicted_before_ttl`` ring;
- when the gateway fails, the public Open-Meteo fallback stays on the ``0.05°`` grid.

Every test exercises the public HTTP contract (``GET /v1/point``) so that without the change each test runs end-to-end and fails on
a behavioural ``AssertionError`` rather than an import or signature error. No test touches the network.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import httpx
import pytest
from prometheus_client.parser import text_string_to_metric_families

from app import metrics, visitor_cells
from app.collectors import grid as grid_mod
from app.collectors.meteo_gateway import MeteoGatewayRainCollector
from app.collectors.meteofrance_weather import MeteoFranceWeatherCollector
from app.collectors.weather import OpenMeteoCollector
from tests import samples
from tests.conftest import World
from tests.helpers import Provider, SimClock, forecast_provider

# Two 0.01° nodes ~2.8 km apart above Grenoble that both snap to the same 0.05° node (45.2, 5.75):
# - (45.19, 5.73): valley floor (~215 m)
# - (45.21, 5.75): Chartreuse slope (~950 m; note lon=5.75 is on 0.05°, lat=45.21 is on 0.01° only)
GRENOBLE_VALLEY_NODE = (45.19, 5.73)
GRENOBLE_SLOPE_NODE = (45.21, 5.75)
GRENOBLE_COARSE_NODE = (45.2, 5.75)

NOW_DT = datetime(2026, 12, 19, 18, 0, tzinfo=timezone.utc)
NULLS_10 = [None] * 10


def _set_now(sim_clock: SimClock, when: datetime = NOW_DT) -> None:
    sim_clock.now = when.timestamp() - SimClock.EPOCH


def _gateway_now_payload(temp_c: float, wind_kmh: float, gust_kmh: float) -> dict[str, Any]:
    return {
        "utc_offset_seconds": 3600,
        "current": {
            "time": "2026-12-19T19:00",
            "temperature_2m": temp_c,
            "apparent_temperature": round(temp_c - 2.5, 1),
            "relative_humidity_2m": 74,
            "pressure_msl": 1016.2,
            "wind_speed_10m": wind_kmh,
            "wind_gusts_10m": gust_kmh,
            "wind_direction_10m": 315,
            "precipitation": 0.0,
            "weather_code": 2,
        },
        "minutely_15": {
            "time": ["2026-12-19T18:45", "2026-12-19T19:00", "2026-12-19T19:15", "2026-12-19T19:30"],
            "precipitation": [0.0, 0.0, 0.0, 0.0],
        },
    }


def _gateway_daily_payload(temp_c: float, wind_kmh: float, gust_kmh: float) -> dict[str, Any]:
    hours = [
        f"2026-12-{18 + (h // 24):02d}T{h % 24:02d}:00"
        for h in range(97)  # 24 past hours + 72 forecast hours + 1 extra hour (ADR 0080)
    ]
    n = len(hours)
    return {
        "utc_offset_seconds": 3600,
        "daily": {
            "time": [f"2026-12-{day:02d}" for day in range(19, 33)],
            "weather_code": [2, 3, 61, 1, *NULLS_10],
            "temperature_2m_max": [round(temp_c + 3.0, 1), round(temp_c + 2.0, 1), round(temp_c + 1.5, 1), round(temp_c + 2.5, 1), *NULLS_10],
            "temperature_2m_min": [round(temp_c - 3.0, 1), round(temp_c - 2.5, 1), round(temp_c - 2.0, 1), round(temp_c - 3.5, 1), *NULLS_10],
            "precipitation_sum": [0.0, 0.4, 5.2, 0.0, *NULLS_10],
            "wind_speed_10m_max": [wind_kmh, round(wind_kmh + 4.0, 1), round(wind_kmh + 6.0, 1), wind_kmh, *NULLS_10],
            "sunshine_duration": [18_000.0, 10_800.0, 3_600.0, 25_200.0, *NULLS_10],
            "snowfall_sum": [0.0, 0.0, 0.0, 0.0, *NULLS_10],
        },
        "hourly": {
            "time": hours,
            "temperature_2m": [round(temp_c + (i % 5) * 0.2, 1) for i in range(n)],
            "apparent_temperature": [round(temp_c - 2.0, 1)] * n,
            "dew_point_2m": [round(temp_c - 4.0, 1)] * n,
            "precipitation": [0.0] * n,
            "wind_speed_10m": [wind_kmh] * n,
            "wind_gusts_10m": [gust_kmh] * n,
            "wind_direction_10m": [315] * n,
            "cloud_cover": [45] * n,
            "cloud_cover_low": [20] * n,
            "cloud_cover_mid": [25] * n,
            "cloud_cover_high": [10] * n,
            "pressure_msl": [1016.2] * n,
            "shortwave_radiation": [120.0] * n,
            "weather_code": [2] * n,
            "is_day": [1 if 8 <= (i % 24) <= 16 else 0 for i in range(n)],
        },
    }


def _distinct_grenoble_gateway() -> Provider:
    """Simulated vigie-meteo gateway whose AROME HD answers distinguish every coordinate pair (and altitude) it is asked for."""
    by_coord: dict[tuple[str, str], tuple[float, float, float]] = {
        ("45.19", "5.73"): (11.4, 12.0, 24.0),  # valley floor
        ("45.21", "5.75"): (5.8, 34.5, 68.0),  # Chartreuse slope
        ("45.2", "5.75"): (8.1, 21.0, 41.0),  # coarse 0.05° node
    }

    def answer(request: httpx.Request) -> httpx.Response:
        lat = request.url.params["latitude"]
        lon = request.url.params["longitude"]
        ele = request.url.params.get("elevation")
        temp_c, wind_kmh, gust_kmh = by_coord.get(
            (lat, lon),
            (round(10.0 + (float(lat) - 45.0) * 10.0, 1), round(15.0 + float(lon), 1), round(30.0 + float(lon), 1)),
        )
        if ele is not None:
            temp_c = round(temp_c - float(ele) / 500.0, 1)
        if "current" in request.url.params:
            return httpx.Response(200, json=_gateway_now_payload(temp_c, wind_kmh, gust_kmh))
        return httpx.Response(200, json=_gateway_daily_payload(temp_c, wind_kmh, gust_kmh))

    return Provider(answer=answer)


def _december_public_provider() -> Provider:
    payload = samples.open_meteo_payload()
    payload["daily"]["time"] = [f"2026-12-{day:02d}" for day in range(19, 24)]
    payload["hourly"] = {"time": ["2026-12-19T12:00"], "temperature_2m": [9.0]}
    return forecast_provider(payload)


def _gateway_coords(gateway: Provider) -> list[tuple[str, str]]:
    return [(r.url.params["latitude"], r.url.params["longitude"]) for r in gateway.requests]


def test_two_fine_nodes_of_one_coarse_cell_near_grenoble_give_distinct_weather_with_forecast_grid(
    world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two 0.01° nodes 2.8 km apart in one 0.05° cell get distinct forecasts, while a 0.05°-aligned node shares the 0.05° entry."""
    _set_now(sim_clock)
    gateway = _distinct_grenoble_gateway()
    public = _december_public_provider()
    mf_weather = MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client())
    monkeypatch.setattr(world.aggregator, "meteofrance_weather", mf_weather)
    monkeypatch.setattr(world.aggregator, "open_meteo", OpenMeteoCollector(http_client=public.client()))

    r_valley = world.client.get(
        f"/v1/point?lat={GRENOBLE_VALLEY_NODE[0]}&lon={GRENOBLE_VALLEY_NODE[1]}&compact=false&device_type=web&cell=0.01&forecast_grid=0.01"
    )
    r_slope = world.client.get(
        f"/v1/point?lat={GRENOBLE_SLOPE_NODE[0]}&lon={GRENOBLE_SLOPE_NODE[1]}&compact=false&device_type=web&cell=0.01&forecast_grid=0.01"
    )
    assert r_valley.status_code == 200 and r_slope.status_code == 200
    valley, slope = r_valley.json(), r_slope.json()

    assert (valley["current"]["temp_c"], valley["current"]["wind_kmh"], valley["current"]["gust_kmh"]) == (11.4, 12.0, 24.0)
    assert (slope["current"]["temp_c"], slope["current"]["wind_kmh"], slope["current"]["gust_kmh"]) == (5.8, 34.5, 68.0)
    assert valley["daily"][0]["tmax"] == 14.4 and slope["daily"][0]["tmax"] == 8.8
    assert valley["daily"][0]["gust_max"] == 24.0 and slope["daily"][0]["gust_max"] == 68.0
    assert valley["hourly"] and slope["hourly"]
    assert valley["hourly"][0]["temp_c"] != slope["hourly"][0]["temp_c"]
    assert valley["hourly"][0]["wind_gust_kmh"] == 24.0 and slope["hourly"][0]["wind_gust_kmh"] == 68.0

    # Both fine nodes reached the gateway at 0.01°, while Open-Meteo's global completion (daily + hourly) was asked once at 0.05°.
    assert _gateway_coords(gateway) == [
        ("45.19", "5.73"),
        ("45.19", "5.73"),
        ("45.21", "5.75"),
        ("45.21", "5.75"),
    ]
    public_coords = {(r.url.params["latitude"], r.url.params["longitude"]) for r in public.requests}
    assert public_coords == {("45.2", "5.75")}
    # one daily, one hourly and the freezing level of GFS read with it (ADR 0103), for the shared 0.05° cell
    assert public.count == 3 and sum(r.url.params.get("models") == "gfs_global" for r in public.requests) == 1
    assert mf_weather.fine_cache_entries == 4

    # Reading the first fine node again within its TTL hits the fine cache (0 upstream calls); elevation= has its own fine key.
    again = world.client.get(
        f"/v1/point?lat={GRENOBLE_VALLEY_NODE[0]}&lon={GRENOBLE_VALLEY_NODE[1]}&compact=false&device_type=web&cell=0.01&forecast_grid=0.01"
    )
    assert again.status_code == 200 and again.json()["current"]["temp_c"] == 11.4
    assert gateway.count == 4 and public.count == 3

    at_1800 = world.client.get(
        f"/v1/point?lat={GRENOBLE_VALLEY_NODE[0]}&lon={GRENOBLE_VALLEY_NODE[1]}&elevation=1800&cell=0.01&forecast_grid=0.01"
    )
    assert at_1800.status_code == 200 and at_1800.json()["current"]["temp_c"] == 7.8
    assert mf_weather.fine_cache_entries == 6

    # A 0.01° node that falls on a 0.05° multiple (45.2, 5.75) reuses the 0.05° cache entry without duplicating it in fine_keys.
    assert world.client.get("/v1/point?lat=45.2&lon=5.75").status_code == 200
    calls_after_coarse = gateway.count
    on_multiple = world.client.get("/v1/point?lat=45.2&lon=5.75&cell=0.01&forecast_grid=0.01")
    assert on_multiple.status_code == 200 and on_multiple.json()["current"]["temp_c"] == 8.1
    assert gateway.count == calls_after_coarse
    assert mf_weather.fine_cache_entries == 6


def test_without_forecast_grid_nothing_changes_even_with_cell_0_01_while_forecast_grid_0_05_enforces_coarse_node(
    world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without forecast_grid (including cell=0.01, /v1/points and warm_point), 0.05° is unchanged; forecast_grid=0.05 checks the node."""
    _set_now(sim_clock)
    gateway = _distinct_grenoble_gateway()
    mf_weather = MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client())
    monkeypatch.setattr(world.aggregator, "meteofrance_weather", mf_weather)

    # Without forecast_grid, even with cell=0.01, both 0.01° nodes snap to (45.2, 5.75) and share one coarse cache entry.
    r1 = world.client.get(f"/v1/point?lat={GRENOBLE_VALLEY_NODE[0]}&lon={GRENOBLE_VALLEY_NODE[1]}&cell=0.01")
    r2 = world.client.get(f"/v1/point?lat={GRENOBLE_SLOPE_NODE[0]}&lon={GRENOBLE_SLOPE_NODE[1]}&cell=0.01")
    assert r1.status_code == 200 and r2.status_code == 200
    c1, c2 = r1.json()["current"], r2.json()["current"]
    assert (c1["temp_c"], c1["wind_kmh"], c1["gust_kmh"]) == (8.1, 21.0, 41.0)
    assert (c2["temp_c"], c2["wind_kmh"], c2["gust_kmh"]) == (8.1, 21.0, 41.0)
    assert gateway.count == 2
    assert _gateway_coords(gateway) == [("45.2", "5.75"), ("45.2", "5.75")]

    # /v1/points (the map) and warm_point also stay on the 0.05° grid and reuse the cached (45.2, 5.75) cell.
    pts = world.client.get("/v1/points?at=45.19,5.73&at=45.21,5.75")
    assert pts.status_code == 200
    places = pts.json()["places"]
    assert places[0]["current"]["temp_c"] == 8.1 and places[1]["current"]["temp_c"] == 8.1
    assert gateway.count == 2
    assert asyncio.run(world.aggregator.warm_point(45.19, 5.73)) is True
    assert gateway.count == 2

    # Explicit forecast_grid=0.05 accepts the 0.05° node (reusing its cache) and rejects a non-0.05° node (ADR 0092).
    ok_coarse = world.client.get(
        f"/v1/point?lat={GRENOBLE_COARSE_NODE[0]}&lon={GRENOBLE_COARSE_NODE[1]}&cell=0.05&forecast_grid=0.05"
    )
    assert ok_coarse.status_code == 200 and ok_coarse.json()["current"]["temp_c"] == 8.1
    assert gateway.count == 2

    not_coarse = world.client.get(
        f"/v1/point?lat={GRENOBLE_VALLEY_NODE[0]}&lon={GRENOBLE_VALLEY_NODE[1]}&forecast_grid=0.05"
    )
    assert not_coarse.status_code == 422
    assert mf_weather.fine_cache_entries == 0

    # Passing forecast_grid=0.01 on the same HTTP route now opens the fine 0.01° node.
    fine_http = world.client.get(
        f"/v1/point?lat={GRENOBLE_VALLEY_NODE[0]}&lon={GRENOBLE_VALLEY_NODE[1]}&cell=0.01&forecast_grid=0.01"
    )
    assert fine_http.status_code == 200 and fine_http.json()["current"]["temp_c"] == 11.4
    assert mf_weather.fine_cache_entries == 2


def test_raw_positions_and_invalid_grid_steps_are_rejected_under_adr_0092(
    world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Raw coordinates (on either axis), NaN/inf and unsupported forecast_grid values return 422 with zero upstream calls."""
    _set_now(sim_clock)
    gateway = _distinct_grenoble_gateway()
    monkeypatch.setattr(
        world.aggregator,
        "meteofrance_weather",
        MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client()),
    )
    visitor_cells.reset()

    bad_queries = [
        # Raw 3-decimal followed place (Chamonix 45.924, 6.869 not snapped to 0.01°)
        "/v1/point?lat=45.924&lon=6.869&forecast_grid=0.01",
        # Aligned lat + raw lon (kills single-axis lat-only check mutation)
        "/v1/point?lat=45.19&lon=5.734&forecast_grid=0.01",
        # Raw lat + aligned lon (kills single-axis lon-only check mutation)
        "/v1/point?lat=45.194&lon=5.73&forecast_grid=0.01",
        # Raw 4-decimal GPS coordinate
        "/v1/point?lat=45.1885&lon=5.7245&forecast_grid=0.01",
        # Raw 7-decimal GPS coordinate 4e-7° from a node
        "/v1/point?lat=45.1900004&lon=5.73&forecast_grid=0.01",
        # Non-finite and unsupported grid steps
        "/v1/point?lat=45.19&lon=5.73&forecast_grid=nan",
        "/v1/point?lat=45.19&lon=5.73&forecast_grid=inf",
        "/v1/point?lat=45.19&lon=5.73&forecast_grid=0.001",
        "/v1/point?lat=45.18&lon=5.72&forecast_grid=0.02",
        "/v1/point?lat=45.2&lon=5.7&forecast_grid=0.1",
        "/v1/point?lat=45.19&lon=5.73&forecast_grid=0",
        "/v1/point?lat=45.19&lon=5.73&forecast_grid=-0.01",
    ]
    for query in bad_queries:
        resp = world.client.get(query)
        assert resp.status_code == 422, f"expected 422 for {query}, got {resp.status_code}"

    assert gateway.count == 0
    assert visitor_cells.counts() == (0, 0)

    is_node = getattr(grid_mod, "is_grid_node", None)
    assert is_node is not None
    assert is_node(90.0, 0.0, 0.07) is False  # pole is not a multiple of 0.07°
    assert is_node(90.0, -180.0, 0.01) is True and is_node(-90.0, 180.0, 0.05) is True


def test_fine_forecast_grid_is_accepted_in_france_only_including_ign_border_places_and_rejected_elsewhere(
    world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """forecast_grid=0.01 works across mainland France, Corsica and IGN border places, and returns 422 outside France."""
    _set_now(sim_clock)
    gateway = _distinct_grenoble_gateway()
    monkeypatch.setattr(
        world.aggregator,
        "meteofrance_weather",
        MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client()),
    )

    outside_france = [
        (51.51, -0.13),  # London (GB)
        (51.5, -0.1),  # London on a 0.05° node inside in_france_box: still rejected for forecast_grid=0.01
        (51.13, 1.31),  # Dover (inside in_france_box, GB)
        (49.21, -2.13),  # Jersey (inside in_france_box, JE)
        (50.84, 4.36),  # Brussels (inside in_france_box, BE)
        (50.85, 4.35),  # Brussels on a 0.05° node: forecast_grid=0.01 rejected consistently
        (49.24, 7.0),  # Saarbrücken (inside in_france_box, DE, just beyond the 0.05° border margin)
        (41.39, 2.17),  # Barcelona (inside in_france_box, ES)
        (45.07, 7.69),  # Turin (inside in_france_box, IT)
        (46.52, 6.63),  # Lausanne (inside in_france_box, CH)
        (49.61, 6.13),  # Luxembourg City (inside in_france_box, LU)
        (52.52, 13.41),  # Berlin
        (40.71, -74.01),  # New York
        (14.61, -61.07),  # Fort-de-France (AROME-OM 0.025°, not AROME France HD)
    ]
    for lat, lon in outside_france:
        resp = world.client.get(f"/v1/point?lat={lat}&lon={lon}&forecast_grid=0.01")
        assert resp.status_code == 422, f"expected 422 outside France at {(lat, lon)}, got {resp.status_code}"

    # Outside France, a 0.05° node with forecast_grid=0.05 (or without forecast_grid) works as today.
    brussels_coarse = world.client.get("/v1/point?lat=50.85&lon=4.35&forecast_grid=0.05")
    assert brussels_coarse.status_code == 200
    gateway_before_fr = gateway.count

    in_france = [
        (45.19, 5.73),  # Grenoble
        (41.92, 8.74),  # Ajaccio (Corsica)
        (50.78, 3.12),  # Halluin (Belgian border)
        (49.49, 5.97),  # Villerupt (4.3 km IGN vs Natural Earth offset, ADR 0096)
        (46.26, 6.86),  # Châtel (Swiss border, ADR 0096)
        (46.35, 6.15),  # Divonne-les-Bains (Swiss border, ADR 0096)
        (43.78, 7.52),  # Menton-Garavan (Italian border, ADR 0096)
    ]
    for lat, lon in in_france:
        resp = world.client.get(f"/v1/point?lat={lat}&lon={lon}&cell=0.01&forecast_grid=0.01")
        assert resp.status_code == 200, f"expected 200 in France at {(lat, lon)}, got {resp.status_code}: {resp.text}"

    assert gateway.count == gateway_before_fr + 2 * len(in_france)


def test_fine_cache_is_bounded_true_lru_after_15_min_and_isolated_from_coarse_cells(
    world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fine 0.01° entries enforce true LRU on hits (keeping active daily entries at +16 min) and never evict 0.05° cells or rings."""
    _set_now(sim_clock)
    monkeypatch.setenv("VIGIE_FINE_FORECAST_CACHE_MAX_ENTRIES", "4")  # at most 2 fine nodes (now + daily each)
    gateway = _distinct_grenoble_gateway()
    # The hourly ceiling of new nodes is set out of the way here: it has its own tests (``test_fine_forecast_ceiling.py``).
    collector = MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client(), fine_new_nodes_per_hour=1000)
    collector.cache_max_entries = 4  # at most 2 coarse 0.05° cells
    monkeypatch.setattr(world.aggregator, "meteofrance_weather", collector)

    # Warm 3 coarse 0.05° cells so the 1st coarse cell (Lille 50.65, 3.05) is in _evicted_fresh, while Paris & Lyon stay cached.
    assert world.client.get("/v1/point?lat=50.65&lon=3.05").status_code == 200
    assert world.client.get("/v1/point?lat=48.85&lon=2.35").status_code == 200
    assert world.client.get("/v1/point?lat=45.75&lon=4.85").status_code == 200
    assert gateway.count == 6

    # Read 2 fine 0.01° nodes A and B (fills the 4-entry fine budget: A.now, A.daily, B.now, B.daily).
    node_a = (45.18, 5.71)  # Isère
    node_b = (44.84, -0.58)  # Gironde
    node_c = (43.61, 1.44)  # Haute-Garonne
    assert world.client.get(f"/v1/point?lat={node_a[0]}&lon={node_a[1]}&cell=0.01&forecast_grid=0.01").status_code == 200
    assert world.client.get(f"/v1/point?lat={node_b[0]}&lon={node_b[1]}&cell=0.01&forecast_grid=0.01").status_code == 200
    assert len(collector._cache) == 8 and getattr(collector, "fine_cache_entries", 0) == 4

    # Advance +16 minutes (960 s): A's ``now`` (900 s) expired while A's ``daily`` (3600 s) is still fresh.
    # Re-reading A refreshes A.now (1 gateway call) and hits A.daily (0 call, promoted to LRU tail!).
    sim_clock.advance(960)
    calls_before = gateway.count
    assert world.client.get(f"/v1/point?lat={node_a[0]}&lon={node_a[1]}&cell=0.01&forecast_grid=0.01").status_code == 200
    assert gateway.count == calls_before + 1  # only A.now was re-fetched; A.daily hit cache

    # Reading a new fine node C must evict inactive B (B.now + B.daily) and KEEP both A.now and A.daily!
    assert world.client.get(f"/v1/point?lat={node_c[0]}&lon={node_c[1]}&cell=0.01&forecast_grid=0.01").status_code == 200
    calls_before = gateway.count
    assert world.client.get(f"/v1/point?lat={node_a[0]}&lon={node_a[1]}&cell=0.01&forecast_grid=0.01").status_code == 200
    assert world.client.get(f"/v1/point?lat={node_c[0]}&lon={node_c[1]}&cell=0.01&forecast_grid=0.01").status_code == 200
    assert gateway.count == calls_before  # 0 calls: A.daily was NOT prematurely evicted

    # Churn 5 more fine nodes: neither Paris/Lyon coarse entries nor Lille's coarse evicted_before_ttl record may be lost!
    for i in range(5):
        lat, lon = round(47.11 + i * 0.11, 2), round(-1.51 + i * 0.11, 2)
        assert world.client.get(f"/v1/point?lat={lat}&lon={lon}&cell=0.01&forecast_grid=0.01").status_code == 200
    assert len(collector._cache) == 8 and collector.fine_cache_entries == 4

    # Paris & Lyon coarse daily entries are still cached; at +16 min only their 15-min ``now`` part refreshes (1 call each, not 2).
    calls_before = gateway.count
    assert world.client.get("/v1/point?lat=48.85&lon=2.35").status_code == 200
    assert world.client.get("/v1/point?lat=45.75&lon=4.85").status_code == 200
    assert gateway.count == calls_before + 2

    # Lille's coarse daily entry (3600 s TTL, evicted at t=0) still counts evicted_before_ttl despite the fine-key churn.
    evicted_before = (
        metrics.REGISTRY.get_sample_value(
            "vigie_api_provider_cache_misses_total",
            {"provider": "meteofrance_weather", "reason": "evicted_before_ttl"},
        )
        or 0.0
    )
    assert world.client.get("/v1/point?lat=50.65&lon=3.05").status_code == 200
    evicted_after = (
        metrics.REGISTRY.get_sample_value(
            "vigie_api_provider_cache_misses_total",
            {"provider": "meteofrance_weather", "reason": "evicted_before_ttl"},
        )
        or 0.0
    )
    assert evicted_after >= evicted_before + 1.0

    # No coordinate key reaches the Prometheus exposition.
    exposition = metrics.generate_latest(metrics.REGISTRY).decode("utf-8")
    for family in text_string_to_metric_families(exposition):
        for sample in family.samples:
            for text in (sample.name, *sample.labels.keys(), *sample.labels.values()):
                assert "45.18" not in text and "5.71" not in text and "50.65" not in text


def test_fine_node_ttl_refresh_and_public_fallback_stays_coarse_when_gateway_fails(
    world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Polling a fine node every ~5 min sends 5 gateway calls/h at 0.01°; if the gateway fails, public fallback stays at 0.05°."""
    _set_now(sim_clock)
    gateway = _distinct_grenoble_gateway()
    public = _december_public_provider()
    monkeypatch.setattr(
        world.aggregator,
        "meteofrance_weather",
        MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client()),
    )
    monkeypatch.setattr(world.aggregator, "open_meteo", OpenMeteoCollector(http_client=public.client()))

    # 12 reads ~5 minutes apart (301 s: 0, ~5, ..., ~55 min): 4 ``now`` reads (0, ~15, ~30, ~45 min) + 1 ``daily`` read = 5 calls.
    for step in range(12):
        if step > 0:
            sim_clock.advance(301)
        resp = world.client.get(
            f"/v1/point?lat={GRENOBLE_VALLEY_NODE[0]}&lon={GRENOBLE_VALLEY_NODE[1]}&compact=false&device_type=web&cell=0.01&forecast_grid=0.01"
        )
        assert resp.status_code == 200
    assert gateway.count == 5
    assert set(_gateway_coords(gateway)) == {("45.19", "5.73")}

    # When the gateway is down (503), the gateway was tried at each 0.01° node while public Open-Meteo fallback stayed at 0.05°.
    down_gateway = Provider(answer=lambda _: httpx.Response(503))
    fallback_public = _december_public_provider()
    monkeypatch.setattr(
        world.aggregator,
        "meteofrance_weather",
        MeteoFranceWeatherCollector("http://gateway.test", http_client=down_gateway.client()),
    )
    monkeypatch.setattr(world.aggregator, "open_meteo", OpenMeteoCollector(http_client=fallback_public.client()))

    p1 = world.client.get(
        f"/v1/point?lat={GRENOBLE_VALLEY_NODE[0]}&lon={GRENOBLE_VALLEY_NODE[1]}&cell=0.01&forecast_grid=0.01"
    )
    calls_after_first = fallback_public.count
    p2 = world.client.get(
        f"/v1/point?lat={GRENOBLE_SLOPE_NODE[0]}&lon={GRENOBLE_SLOPE_NODE[1]}&cell=0.01&forecast_grid=0.01"
    )
    assert p1.status_code == 200 and p2.status_code == 200
    assert p1.json()["weather_provider"] == "Open-Meteo" and p2.json()["weather_provider"] == "Open-Meteo"
    assert set(_gateway_coords(down_gateway)) == {("45.19", "5.73"), ("45.21", "5.75")}
    assert {(r.url.params["latitude"], r.url.params["longitude"]) for r in fallback_public.requests} == {("45.2", "5.75")}
    assert fallback_public.count == calls_after_first  # zero extra Open-Meteo calls for the second 0.01° node


def test_piaf_rain_nowcast_at_0_01_is_untouched(
    world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cold forecast_grid=0.01 reads both PIAF and AROME HD at 0.01°; without forecast_grid PIAF stays 0.01° and temperature 0.05°."""
    _set_now(sim_clock)
    start_utc = int(NOW_DT.timestamp()) // 300 * 300
    piaf_calls: list[tuple[str, str]] = []

    def piaf_answer(request: httpx.Request) -> httpx.Response:
        lat, lon = request.url.params["lat"], request.url.params["lon"]
        piaf_calls.append((lat, lon))
        rate = 3.6 if (lat, lon) == ("45.19", "5.73") else 0.0
        slices = [
            {
                "time": datetime.fromtimestamp(start_utc + 300 * (i + 1), tz=timezone.utc).isoformat(),
                "rain_level": 2 if rate > 0 else 1,
                "rain_label": "Pluie faible" if rate > 0 else "Temps sec",
                "rain_mm_h": rate,
            }
            for i in range(12)
        ]
        return httpx.Response(
            200,
            json={"status": "ok", "source_model": "meteofrance-piaf", "updated_at": NOW_DT.isoformat(), "slices": slices},
        )

    monkeypatch.setattr(
        world.aggregator,
        "meteo_gateway",
        MeteoGatewayRainCollector("http://gateway.test", http_client=Provider(answer=piaf_answer).client()),
    )
    monkeypatch.setattr(
        world.aggregator,
        "meteofrance_weather",
        MeteoFranceWeatherCollector("http://gateway.test", http_client=_distinct_grenoble_gateway().client()),
    )

    # Cold forecast_grid=0.01 first: both PIAF (3.6 vs 0.0 mm/h) and AROME HD temperature (11.4 vs 5.8 °C) are read at 0.01°.
    fine_valley = world.client.get(
        f"/v1/point?lat={GRENOBLE_VALLEY_NODE[0]}&lon={GRENOBLE_VALLEY_NODE[1]}&cell=0.01&forecast_grid=0.01"
    ).json()
    fine_slope = world.client.get(
        f"/v1/point?lat={GRENOBLE_SLOPE_NODE[0]}&lon={GRENOBLE_SLOPE_NODE[1]}&cell=0.01&forecast_grid=0.01"
    ).json()
    assert piaf_calls == [("45.19", "5.73"), ("45.21", "5.75")]
    assert fine_valley["rain_nowcast"]["rate_5m_mm_h"] == [3.6] * 12
    assert fine_slope["rain_nowcast"]["rate_5m_mm_h"] == [0.0] * 12
    assert fine_valley["current"]["temp_c"] == 11.4 and fine_slope["current"]["temp_c"] == 5.8

    # Without forecast_grid: PIAF reuses its 300 s 0.01° cache, while temperature still snaps to 0.05° (8.1 °C).
    coarse_valley = world.client.get(
        f"/v1/point?lat={GRENOBLE_VALLEY_NODE[0]}&lon={GRENOBLE_VALLEY_NODE[1]}&cell=0.01"
    ).json()
    coarse_slope = world.client.get(
        f"/v1/point?lat={GRENOBLE_SLOPE_NODE[0]}&lon={GRENOBLE_SLOPE_NODE[1]}&cell=0.01"
    ).json()
    assert len(piaf_calls) == 2
    assert coarse_valley["rain_nowcast"]["rate_5m_mm_h"] == [3.6] * 12
    assert coarse_slope["rain_nowcast"]["rate_5m_mm_h"] == [0.0] * 12
    assert coarse_valley["current"]["temp_c"] == coarse_slope["current"]["temp_c"] == 8.1

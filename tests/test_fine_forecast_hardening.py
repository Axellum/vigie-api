"""Four defects found by the adversarial review of the hourly ceiling of fine nodes (vigie-api#367, ADR 0098 amended on 2026-12-19),
each reproduced here before it was mended (ADR 0098 and ADR 0087 amended on 2026-12-20):

1. the cells of the main towns read ahead were pushed out of the caches by a flow of places an hour after a restart, when no client
   had asked ``/v1/points`` since: the passes after the first one waited for such a client, and the hold of an entry ends an hour
   after the last pass that read it;
2. a new ``0.01°`` node was counted in the hourly ceiling before the gateway was asked, and kept counted when it did not answer:
   260 places asked together during a 10 ms outage used the 256 of the hour, and every new node got its ``0.05°`` cell for an hour;
3. ``cell`` (ADR 0092) told the API that ``lat``, ``lon`` was the node of a cell, and a raw position sent with it was taken as it was:
   ``GET /v1/point?lat=45.9243&lon=6.8694&cell=0.01`` answered 200 with those coordinates;
4. a point MET Norway answered for (the public Open-Meteo down) said the grid of Open-Meteo, not the one MET Norway was read at.

No test touches the network: every provider is simulated with ``httpx.MockTransport``.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.collectors.base import CollectorUnavailableError
from app.collectors.meteofrance_weather import FINE_KEY_PREFIX, MeteoFranceWeatherCollector
from app.collectors.rain_chance import RAIN_CHANCE_MODEL
from app.collectors.weather import MetNorwayCollector, OpenMeteoCollector
from app.services import points_warm
from app.services.scheduler import BackgroundAlertScheduler
from tests import samples
from tests.conftest import World
from tests.helpers import Provider, SimClock, make_service
from tests.test_fine_forecast_ceiling import _first_hours
from tests.test_fine_forecast_points import _gateway_coords, _gateway_daily_payload, _gateway_now_payload, _set_now
from tests.test_open_meteo_hosts import OWN
from tests.test_point_elevation import hourly_with_freezing, open_meteo_router

# ----------------------------------------------------------------------------------------------------------------------------------
# 1. The cells of the main towns stay held whoever asks, after a restart too


def _flood_cells(count: int = 2_500) -> list[tuple[float, float]]:
    """``count`` distinct ``0.05°`` cells far from every main town's (the middle of the Sahara: 50 by 50 cells of 0.05°)."""
    return [(round(20.0 + row * 0.05, 2), round(5.0 + column * 0.05, 2)) for row in range(50) for column in range(50)][:count]


async def test_the_cells_of_the_main_towns_stay_held_after_a_restart_when_nobody_asks_for_points(
    sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Gemini's scenario (R14): a restart, the pass of the first minute, nobody asking ``/v1/points`` for an hour, then a flow of
    2,500 places. Every entry of the main towns, the hourly ones (6 hours) first, must still be in the cache, and a client who asks
    one of them must cost no request."""
    _set_now(sim_clock)
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", OWN)  # an instance with its own Open-Meteo: the read ahead runs there
    provider = open_meteo_router(_first_hours(hourly_with_freezing()))
    open_meteo = OpenMeteoCollector(http_client=provider.client())
    service = make_service(tmp_path / "restart.db", open_meteo=open_meteo, meteofrance_weather=None, meteofrance_overseas=None)
    scheduler = BackgroundAlertScheduler(service, ws_hub=None)
    assert points_warm.configured()

    # The first pass of the process, 30 s after the start: the cache was empty.
    assert await scheduler.run_points_warm_cycle() is True
    towns = points_warm.warm_cells(open_meteo.grid_deg)
    town_keys = set(open_meteo._cache)
    hourly_keys = {key for key in town_keys if key.startswith("om-hourly")}
    assert len(hourly_keys) >= len(towns) - 5 and len(town_keys) >= 3 * len(towns) - 15

    # An hour with no client of ``/v1/points``: the passes go on, every 14 minutes, and keep the cells held.
    passes = []
    for _ in range(4):
        sim_clock.advance(points_warm.POINTS_WARM_INTERVAL_S)
        passes.append(await scheduler.run_points_warm_cycle())
    assert passes == [True, True, True, True]
    sim_clock.advance(61 * 60 - 4 * points_warm.POINTS_WARM_INTERVAL_S)  # T + 61 min: past the hour of the first pass's hold

    # The flow: 2,500 cells nobody read ahead, more entries than the cache holds.
    for lat, lon in _flood_cells():
        bundle, _fallback = await service.fetch_weather_with_fallback(lat, lon, include_hourly=True)
        assert bundle is not None
    assert len(open_meteo._cache) == open_meteo.cache_max_entries  # full: entries were dropped

    kept_hourly = len(hourly_keys & set(open_meteo._cache))
    assert f"{kept_hourly} of {len(hourly_keys)}" == f"{len(hourly_keys)} of {len(hourly_keys)}"
    assert town_keys <= set(open_meteo._cache)
    # A client who asks for the towns then reads their hours (6 hours, the costly part) from the cache: no request for them. (The
    # daily parts read by the first pass ended at T + 60 min and are read again by the next pass, at T + 70 min, as always; so does the
    # chance of rain of the towns of France, kept an hour too, ADR 0119.)
    asked = provider.count
    for lat, lon in towns:
        await service.fetch_weather_with_fallback(lat, lon, include_hourly=True)
    hours_asked = [
        request
        for request in provider.requests[asked:]
        if "past_hours" in request.url.params and request.url.params.get("models") != RAIN_CHANCE_MODEL
    ]
    assert len(hours_asked) == 0


async def test_a_pass_runs_every_interval_whoever_asked(sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The holding of the towns depends on no client: a process that never served ``/v1/points`` still reads them ahead."""
    service = make_service(tmp_path / "anyone.db", open_meteo=OpenMeteoCollector(http_client=open_meteo_router().client()))
    scheduler = BackgroundAlertScheduler(service, ws_hub=None)
    runs: list[int] = []

    async def warm(aggregator: Any, count: int = 0) -> points_warm.WarmResult:
        runs.append(1)
        return points_warm.WarmResult(read=600, failed=0, gave_up=False)

    monkeypatch.setattr(points_warm, "warm_main_towns", warm)
    monkeypatch.setattr(points_warm, "configured", lambda: True)
    assert await scheduler.run_points_warm_cycle() is True
    sim_clock.advance(3 * 86400)  # three days without a client at all
    assert await scheduler.run_points_warm_cycle() is True
    assert runs == [1, 1]


# ----------------------------------------------------------------------------------------------------------------------------------
# 2. An outage under concurrent requests does not use the hour of new fine nodes up


def _fine_nodes(count: int, row0: float = 44.01) -> list[tuple[float, float]]:
    """``count`` distinct ``0.01°`` nodes of metropolitan France, none of them on a ``0.05°`` node (each in a cell of its own)."""
    nodes = [(round(row0 + row * 0.05, 2), round(-0.49 + column * 0.05, 2)) for row in range(40) for column in range(40)]
    return nodes[:count]


def _gateway(state: dict[str, bool]) -> Provider:
    """A gateway that answers 503 while ``state["up"]`` is false, and to the ``daily`` part while ``state["fail_daily"]``."""

    def answer(request: httpx.Request) -> httpx.Response:
        daily = "current" not in request.url.params
        if not state["up"] or (daily and state.get("fail_daily", False)):
            return httpx.Response(503)
        body = _gateway_daily_payload(8.1, 21.0, 41.0) if daily else _gateway_now_payload(8.1, 21.0, 41.0)
        return httpx.Response(200, json=body)

    return Provider(answer=answer)


async def test_260_places_asked_together_during_a_short_outage_leave_the_hour_whole(sim_clock: SimClock) -> None:
    """Gemini's scenario (R14): 260 new nodes asked at once while the gateway answers 503 for a few milliseconds."""
    _set_now(sim_clock)
    state = {"up": False}
    gateway = _gateway(state)
    weather = MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client())
    assert weather.fine_new_nodes_per_hour == 256
    nodes = _fine_nodes(261)

    results = await asyncio.gather(*(weather.fetch_point(*node, grid_deg=0.01) for node in nodes[:260]), return_exceptions=True)
    assert all(isinstance(result, BaseException) for result in results)
    assert weather.fine_cache_entries == 0
    # No node entered the fine cache: none is counted. (Before: 256 of 256.)
    assert weather._fine_let_in.calls(sim_clock.monotonic()) == 0

    # The gateway back a minute later, a new node is read at its node, not at its cell.
    state["up"] = True
    sim_clock.advance(weather.recovery_timeout_seconds + 1)
    assert weather._quiet_until(f"{FINE_KEY_PREFIX}now:x") is None  # the circuit lets a request through again
    read = await weather.fetch_point(*nodes[260], grid_deg=0.01)
    assert read["grid_deg"] == 0.01
    assert _gateway_coords(gateway)[-1] == (str(nodes[260][0]), str(nodes[260][1]))


async def test_the_ceiling_holds_under_concurrent_requests_with_failures_given_back(sim_clock: SimClock) -> None:
    """Failures give their place back, never more: whatever the order, at most 256 new nodes enter the fine cache in an hour."""
    _set_now(sim_clock)
    state = {"up": False}
    weather = MeteoFranceWeatherCollector("http://gateway.test", http_client=_gateway(state).client())
    weather.failure_threshold = 10_000  # the circuit stays closed: every node of the first wave is sent, and fails
    nodes = _fine_nodes(600)
    now = sim_clock.monotonic

    # A first wave during the outage, then two waves together once it is over: 300 + 300 new nodes for 256 places.
    await asyncio.gather(*(weather.fetch_point(*node, grid_deg=0.01) for node in nodes[:300]), return_exceptions=True)
    assert weather._fine_let_in.calls(now()) == 0
    state["up"] = True
    results = await asyncio.gather(*(weather.fetch_point(*node, grid_deg=0.01) for node in nodes), return_exceptions=True)
    grids = [result["grid_deg"] for result in results if isinstance(result, dict)]
    assert len(grids) == 600 and grids.count(0.01) == 256 and grids.count(0.05) == 344
    assert weather._fine_let_in.calls(now()) == 256
    assert weather.fine_cache_entries == 2 * 256


async def test_a_node_whose_now_part_was_read_keeps_its_place_and_is_held_afterwards(sim_clock: SimClock) -> None:
    """The gateway gives the current conditions but not the days: the node is in the fine cache, so its place in the hour is
    spent (it would be read again as a held node, uncounted, were it given back); the next read completes it without a new count."""
    _set_now(sim_clock)
    state = {"up": True, "fail_daily": True}
    weather = MeteoFranceWeatherCollector("http://gateway.test", http_client=_gateway(state).client())
    node = _fine_nodes(1)[0]
    with pytest.raises(CollectorUnavailableError):
        await weather.fetch_point(*node, grid_deg=0.01)
    assert weather.fine_cache_entries == 1 and weather._fine_let_in.calls(sim_clock.monotonic()) == 1

    state["fail_daily"] = False
    assert (await weather.fetch_point(*node, grid_deg=0.01))["grid_deg"] == 0.01
    assert weather.fine_cache_entries == 2 and weather._fine_let_in.calls(sim_clock.monotonic()) == 1


# ----------------------------------------------------------------------------------------------------------------------------------
# 3. With ``cell``, only the node of a cell is taken (ADR 0092)

RAW_CHAMONIX = (45.9243, 6.8694)


@pytest.mark.parametrize("route", ["/v1/point", "/v1/avalanches", "/v1/drought"])
@pytest.mark.parametrize("cell", ["0.01", "0.05"])
def test_a_raw_position_sent_with_cell_is_refused(world: World, route: str, cell: str) -> None:
    response = world.client.get(f"{route}?lat={RAW_CHAMONIX[0]}&lon={RAW_CHAMONIX[1]}&cell={cell}")
    assert response.status_code == 422, response.text
    assert "node" in response.text and "45.9243" not in response.text


def test_the_nodes_the_clients_send_with_cell_are_taken_as_before(world: World) -> None:
    # The site: the node of its 0.05° cell, four decimals (``snapToGrid`` of vigie-web); its kept places at their 0.01° node.
    for query in ("lat=45.9&lon=6.85&cell=0.05", "lat=45.92&lon=6.87&cell=0.01", "lat=-21.1&lon=55.55&cell=0.05", "lat=0&lon=-0&cell=0.05"):
        response = world.client.get(f"/v1/point?{query}")
        assert response.status_code == 200, (query, response.text)
    # The Android app of vigie-web#374: ``%.2f`` of the 0.01° node, so two decimals, a negative zero included.
    for query in ("lat=47.75&lon=-3.37&cell=0.01", "lat=47.74&lon=0.00&cell=0.01", "lat=47.74&lon=-0.00&cell=0.01", "lat=14.44&lon=-60.88&cell=0.01"):
        response = world.client.get(f"/v1/point?{query}&compact=false")
        assert response.status_code == 200, (query, response.text)
    body = world.client.get("/v1/point?lat=45.92&lon=6.87&cell=0.01").json()
    assert (body["coordinates"]["lat"], body["coordinates"]["lon"]) == (45.92, 6.87)
    # Without ``cell`` a position is taken as before (the Home Assistant card, Méridien and the app's home send their own).
    assert world.client.get(f"/v1/point?lat={RAW_CHAMONIX[0]}&lon={RAW_CHAMONIX[1]}").status_code == 200


# ----------------------------------------------------------------------------------------------------------------------------------
# 4. The grid said is the one of the provider that answered


def _met_norway_provider() -> Provider:
    return Provider(payload=samples.metno_payload())


def test_a_point_met_norway_answers_says_the_grid_met_norway_was_read_at(world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    down = Provider(answer=lambda request: httpx.Response(503))
    met = _met_norway_provider()
    monkeypatch.setattr(world.aggregator, "open_meteo", OpenMeteoCollector(http_client=down.client(), grid_deg=0.025))
    monkeypatch.setattr(world.aggregator, "met_norway", MetNorwayCollector(http_client=met.client(), grid_deg=0.05))
    body = world.client.get("/v1/point?lat=59.9&lon=10.75").json()
    assert body["weather_provider"] is not None and "MET Norway" in body["weather_provider"], body["weather_provider"]
    assert (met.requests[-1].url.params["lat"], met.requests[-1].url.params["lon"]) == ("59.9", "10.75")
    assert body["forecast_grid_deg"] == 0.05  # MET Norway's grid (before: Open-Meteo's, 0.025)

    # Open-Meteo answering, its own grid, as before.
    monkeypatch.setattr(world.aggregator, "open_meteo", OpenMeteoCollector(http_client=open_meteo_router().client(), grid_deg=0.025))
    assert world.client.get("/v1/point?lat=59.9&lon=10.75").json()["forecast_grid_deg"] == 0.025

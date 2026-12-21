"""The hourly ceiling of new ``0.01°`` forecast nodes, the grid a point's weather was read at, and the cells of the main towns held
in the caches whatever visitors ask (ADR 0098, amended on 2026-12-19).

- ``forecast_grid_deg`` of ``GET /v1/point`` tells the grid of the node the weather was read at: ``0.01`` only when the gateway gave
  the forecast of the ``0.01°`` node that was asked, ``0.05`` in every other case, ``null`` without weather;
- past the hourly ceiling of new ``0.01°`` nodes, a new node is answered with the forecast of its ``0.05°`` cell, without an error;
  a node the fine cache holds is still read at the node, and the ceiling frees itself over the hour;
- 10,000 new ``0.01°`` nodes spread over 2,500 cells of ``0.05°`` leave every cache entry of the main towns read ahead
  (``points_warm``) where it was: a client who asks for one of them afterwards costs no request.

No test touches the network: the gateway and Open-Meteo are simulated with ``httpx.MockTransport``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest

from app import metrics
from app.collectors import base as base_mod
from app.collectors.base import READ_AHEAD_HOLD_S, BaseCollector, CollectorUnavailableError, reading_ahead
from app.collectors.meteofrance_weather import (
    FINE_KEY_PREFIX,
    MeteoFranceWeatherCollector,
    fine_new_nodes_per_hour_from_env,
)
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import CircuitState
from app.services import points_warm
from tests.conftest import World
from tests.helpers import Provider, SimClock, make_service
from tests.test_fine_forecast_points import (
    _december_public_provider,
    _distinct_grenoble_gateway,
    _gateway_coords,
    _gateway_daily_payload,
    _gateway_now_payload,
    _set_now,
)
from tests.test_open_meteo_hosts import OWN
from tests.test_point_elevation import hourly_with_freezing, open_meteo_router

FINE = "&cell=0.01&forecast_grid=0.01"
# Three 0.01° nodes of three different 0.05° cells, none of them on a 0.05° node
ISERE, GIRONDE, HAUTE_GARONNE = (45.18, 5.71), (44.84, -0.58), (43.61, 1.44)


def _refused() -> float:
    return metrics.REGISTRY.get_sample_value("vigie_api_fine_forecast_nodes_total", {"outcome": "refused"}) or 0.0


def _world_with_gateway(world: World, monkeypatch: pytest.MonkeyPatch, **collector_args: int) -> tuple[Provider, Provider, MeteoFranceWeatherCollector]:
    gateway, public = _distinct_grenoble_gateway(), _december_public_provider()
    weather = MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client(), **collector_args)
    monkeypatch.setattr(world.aggregator, "meteofrance_weather", weather)
    monkeypatch.setattr(world.aggregator, "open_meteo", OpenMeteoCollector(http_client=public.client()))
    return gateway, public, weather


def test_the_answer_tells_the_grid_the_weather_was_read_at(world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    _set_now(sim_clock)
    gateway, _public, _weather = _world_with_gateway(world, monkeypatch)

    fine = world.client.get(f"/v1/point?lat={ISERE[0]}&lon={ISERE[1]}{FINE}").json()
    assert fine["forecast_grid_deg"] == 0.01 and _gateway_coords(gateway)[-1] == ("45.18", "5.71")

    # Without the parameter, and with ``forecast_grid=0.05``: the forecast cell, as before.
    assert world.client.get(f"/v1/point?lat={ISERE[0]}&lon={ISERE[1]}&cell=0.01").json()["forecast_grid_deg"] == 0.05
    assert world.client.get("/v1/point?lat=45.2&lon=5.7&forecast_grid=0.05").json()["forecast_grid_deg"] == 0.05

    # A 0.01° node that is a 0.05° node too is read at the node it names: its forecast is the node's own.
    assert world.client.get(f"/v1/point?lat=45.2&lon=5.75{FINE}").json()["forecast_grid_deg"] == 0.01

    # Outside France the weather is the forecast cell's, whoever gives it: the grid of the instance, 0.05° unless it is set.
    assert world.client.get("/v1/point?lat=52.5&lon=13.4").json()["forecast_grid_deg"] == 0.05
    finer = OpenMeteoCollector(http_client=_december_public_provider().client(), grid_deg=0.025)
    monkeypatch.setattr(world.aggregator, "open_meteo", finer)
    assert world.client.get("/v1/point?lat=48.2&lon=16.375").json()["forecast_grid_deg"] == 0.025


def test_the_grid_is_the_cell_when_the_gateway_gives_no_answer_and_unknown_without_weather(
    world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_now(sim_clock)
    down = Provider(answer=lambda request: httpx.Response(503))
    public = _december_public_provider()
    monkeypatch.setattr(world.aggregator, "meteofrance_weather", MeteoFranceWeatherCollector("http://gateway.test", http_client=down.client()))
    monkeypatch.setattr(world.aggregator, "open_meteo", OpenMeteoCollector(http_client=public.client()))

    fallback = world.client.get(f"/v1/point?lat={ISERE[0]}&lon={ISERE[1]}{FINE}")
    assert fallback.status_code == 200
    body = fallback.json()
    assert body["current"] is not None and "Open-Meteo" in body["weather_provider"]
    assert body["forecast_grid_deg"] == 0.05  # asked at the node, answered for the cell: the answer says so

    # No weather provider at all: the grid is unknown, never a value made up (``None``, rule 1).
    monkeypatch.setattr(world.aggregator, "open_meteo", OpenMeteoCollector(http_client=down.client()))
    monkeypatch.setattr(world.aggregator, "met_norway", None)
    nothing = world.client.get(f"/v1/point?lat={GIRONDE[0]}&lon={GIRONDE[1]}{FINE}").json()
    assert nothing["current"] is None and nothing["weather_provider"] is None
    assert nothing["forecast_grid_deg"] is None


def test_a_new_fine_node_past_the_hourly_ceiling_gets_its_cell_without_an_error(
    world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_now(sim_clock)
    gateway, _public, weather = _world_with_gateway(world, monkeypatch, fine_new_nodes_per_hour=2)

    def ask(node: tuple[float, float]) -> dict[str, object]:
        response = world.client.get(f"/v1/point?lat={node[0]}&lon={node[1]}{FINE}")
        assert response.status_code == 200, response.text
        return response.json()

    # The two nodes the hour lets in are read at their node.
    assert ask(ISERE)["forecast_grid_deg"] == 0.01 and ask(GIRONDE)["forecast_grid_deg"] == 0.01
    assert weather.fine_cache_entries == 4
    refused = _refused()

    # The third is answered all the same, with the forecast of its 0.05° cell (43.6, 1.45), and says so.
    third = ask(HAUTE_GARONNE)
    assert third["forecast_grid_deg"] == 0.05 and third["current"] is not None
    assert third["weather_provider"] == "Météo-France (AROME, ARPEGE)"
    assert _gateway_coords(gateway)[-2:] == [("43.6", "1.45"), ("43.6", "1.45")]
    assert weather.fine_cache_entries == 4 and not any("43.61" in key for key in weather._cache)
    assert _refused() == refused + 1
    # The cell's forecast is the one a client without the parameter gets, from the same cache entry.
    calls = gateway.count
    plain = world.client.get(f"/v1/point?lat={HAUTE_GARONNE[0]}&lon={HAUTE_GARONNE[1]}&cell=0.01").json()
    assert plain["current"] == third["current"] and gateway.count == calls

    # A node the fine cache holds is not a new one: it is read at the node again once its 15 minutes are over, ceiling reached or not.
    sim_clock.advance(960)
    again = ask(ISERE)
    assert again["forecast_grid_deg"] == 0.01 and _gateway_coords(gateway)[-1] == ("45.18", "5.71")
    assert ask(HAUTE_GARONNE)["forecast_grid_deg"] == 0.05  # still refused within the hour

    # The hour over, the ceiling has room again: the same node is let in and read at the node.
    sim_clock.advance(3600)
    late = ask(HAUTE_GARONNE)
    assert late["forecast_grid_deg"] == 0.01 and _gateway_coords(gateway)[-1] == ("43.61", "1.44")


async def test_an_outage_of_the_gateway_does_not_use_the_hour_up(sim_clock: SimClock) -> None:
    _set_now(sim_clock)
    up = False

    def answer(request: httpx.Request) -> httpx.Response:
        if not up:
            return httpx.Response(503)
        body = _gateway_now_payload(8.1, 21.0, 41.0) if "current" in request.url.params else _gateway_daily_payload(8.1, 21.0, 41.0)
        return httpx.Response(200, json=body)

    gateway = Provider(answer=answer)
    weather = MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client(), fine_new_nodes_per_hour=10)
    nodes = [(round(44.01 + index * 0.05, 2), 1.44) for index in range(31)]

    # Thirty places asked while the gateway is down: the first ones open the circuit, the others send nothing and count for nothing.
    for node in nodes[:30]:
        with pytest.raises(CollectorUnavailableError):
            await weather.fetch_point(*node, grid_deg=0.01)
    assert weather.circuit_state == CircuitState.OPEN and gateway.count < 2 * 10
    assert weather._fine_let_in.calls(sim_clock.monotonic()) < 10

    # The gateway back within the hour, a new node is read at the node: the outage left room under the ceiling.
    up = True
    sim_clock.advance(weather.recovery_timeout_seconds + 1)
    assert (await weather.fetch_point(*nodes[30], grid_deg=0.01))["grid_deg"] == 0.01
    assert _gateway_coords(gateway)[-1] == (str(nodes[30][0]), "1.44")


def test_the_ceiling_is_half_the_nodes_the_fine_cache_holds_unless_the_environment_says() -> None:
    assert fine_new_nodes_per_hour_from_env(1024, {}) == 256
    assert fine_new_nodes_per_hour_from_env(2, {}) == 1
    assert fine_new_nodes_per_hour_from_env(1024, {"VIGIE_FINE_FORECAST_NEW_NODES_PER_HOUR": "40"}) == 40
    assert fine_new_nodes_per_hour_from_env(1024, {"VIGIE_FINE_FORECAST_NEW_NODES_PER_HOUR": "0"}) == 0  # no new node at all
    for unreadable in ("", "  ", "many", "-3", "2.5"):
        assert fine_new_nodes_per_hour_from_env(1024, {"VIGIE_FINE_FORECAST_NEW_NODES_PER_HOUR": unreadable}) == 256


class _Numbers(BaseCollector[int]):
    """A collector whose value for a key is a number, with no request."""

    async def _collect(self, client: httpx.AsyncClient, **kwargs: object) -> int:
        return 1


async def test_entries_read_ahead_are_held_against_the_cap_for_an_hour_and_for_half_the_cache_at_most(sim_clock: SimClock) -> None:
    collector = _Numbers("numbers", "Numbers", "weather", ttl_seconds=7200)
    collector.cache_max_entries = 8
    with reading_ahead():
        for key in ("town-1", "town-2", "town-3", "town-4", "town-5"):
            await collector.fetch(key)
    assert set(collector._held_until) == {"town-1", "town-2", "town-3", "town-4"}  # half the cache at most

    for index in range(40):
        await collector.fetch(f"visitor-{index}")
    assert len(collector._cache) == 8
    assert [key for key in collector._cache if key.startswith("town-")] == ["town-1", "town-2", "town-3", "town-4"]

    # An hour after the last read ahead the hold is over: the entries go as any other, the oldest first.
    sim_clock.advance(READ_AHEAD_HOLD_S + 1)
    for index in range(40, 48):
        await collector.fetch(f"visitor-{index}")
    assert not any(key.startswith("town-") for key in collector._cache)


def _towns_and_nodes() -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """The 600 cells of the main towns read ahead (``points_warm``, the world over), and 10,000 ``0.01°`` nodes that are no ``0.05°``
    node, four in each of 2,500 cells of ``0.05°`` (2.5° by 2.5° between the Loire and the Massif central)."""
    towns = points_warm.warm_cells(0.05, points_warm.POINTS_WARM_CELLS)
    nodes = [
        (round(45.0 + row * 0.05 + d_lat, 2), round(1.0 + column * 0.05 + d_lon, 2))
        for row in range(50)
        for column in range(50)
        for d_lat, d_lon in ((0.01, 0.01), (0.01, -0.02), (-0.02, 0.01), (-0.02, -0.02))
    ]
    return towns, nodes


def _first_hours(payload: dict[str, Any], count: int = 6) -> dict[str, Any]:
    """``payload`` with the first ``count`` hours only: what is tested below is which entries the caches keep, not what they hold,
    and 12,000 answers of several days each would take most of a minute to parse."""
    return {**payload, "hourly": {name: values[:count] for name, values in payload["hourly"].items()}}


async def test_ten_thousand_new_fine_nodes_leave_the_cells_of_the_main_towns_in_the_caches(
    sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_now(sim_clock)
    # An Open-Meteo instance of our own, as where the main towns are read ahead (``points_warm.configured``): no public quota.
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", OWN)
    now_body = httpx.Response(200, json=_gateway_now_payload(8.1, 21.0, 41.0)).content
    daily_body = httpx.Response(200, json=_first_hours(_gateway_daily_payload(8.1, 21.0, 41.0))).content
    gateway = Provider(answer=lambda request: httpx.Response(200, content=now_body if "current" in request.url.params else daily_body))
    public = open_meteo_router(_first_hours(hourly_with_freezing()))
    weather = MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client())
    open_meteo = OpenMeteoCollector(http_client=public.client())
    service = make_service(tmp_path / "flood.db", open_meteo=open_meteo, meteofrance_weather=weather)
    towns, nodes = _towns_and_nodes()
    assert len(towns) == 600 and len(set(nodes)) == 10_000
    assert len({(round(round(lat / 0.05) * 0.05, 2), round(round(lon / 0.05) * 0.05, 2)) for lat, lon in nodes}) == 2_500

    # The pass of ``points_warm``: every town's cell, through ``warm_point``.
    for lat, lon in towns:
        assert await service.warm_point(lat, lon) is True
    town_entries = {collector: set(collector._cache) for collector in (weather, open_meteo)}
    assert len(town_entries[weather]) >= 2 * 5  # the gateway's "now" and "daily" for the few of them in metropolitan France
    # Open-Meteo's "now", "daily" and "hourly" for a town ("daily" and "hourly" in France): they fit in the half of the cache held.
    assert 2 * len(towns) <= len(town_entries[open_meteo]) <= open_meteo.cache_max_entries // 2

    # The flow: 10,000 new 0.01° nodes, as ``GET /v1/point?forecast_grid=0.01`` reads them. More entries than both caches hold.
    asked_before = gateway.count
    for lat, lon in nodes:
        bundle, _fallback = await service.fetch_weather_with_fallback(lat, lon, include_hourly=True, forecast_grid_deg=0.01)
        assert bundle is not None and bundle["current"].temp_c == 8.1
    assert len(open_meteo._cache) == open_meteo.cache_max_entries  # full: entries were dropped
    assert metrics.REGISTRY.get_sample_value("vigie_api_provider_cache_evictions_total", {"provider": open_meteo.provider_id})

    # The ceiling: 256 new nodes read at the node (two requests each), every other at its cell (two requests a cell, once).
    assert weather.fine_new_nodes_per_hour == 256
    as_asked = {(str(lat), str(lon)) for lat, lon in nodes}
    assert sum(1 for coords in _gateway_coords(gateway)[asked_before:] if coords in as_asked) == 2 * 256
    assert sum(1 for key in weather._cache if key.startswith(FINE_KEY_PREFIX)) == 2 * 256
    assert gateway.count - asked_before <= 2 * 256 + 2 * 2_500

    # Not one entry of the towns was dropped, in either cache, and a client who asks for a town now costs no request.
    dropped = {collector.provider_id: f"{len(entries - set(collector._cache))} of {len(entries)}" for collector, entries in town_entries.items()}
    assert dropped == {weather.provider_id: f"0 of {len(town_entries[weather])}", open_meteo.provider_id: f"0 of {len(town_entries[open_meteo])}"}
    asked = (gateway.count, public.count)
    for lat, lon in towns:
        bundle, _fallback = await service.fetch_weather_with_fallback(lat, lon, include_hourly=True)
        assert bundle is not None
    assert (gateway.count, public.count) == asked


def test_the_hold_of_a_read_ahead_lasts_a_little_over_four_passes() -> None:
    assert 4 * points_warm.POINTS_WARM_INTERVAL_S < READ_AHEAD_HOLD_S <= 3600.0
    assert base_mod.CACHE_MAX_ENTRIES // 2 >= 3 * points_warm.POINTS_WARM_CELLS  # now, daily and hourly of every cell read ahead
    # Open-Meteo's, with the freezing levels of every cell besides (ADR 0103).
    assert OpenMeteoCollector().cache_max_entries // 2 >= 4 * points_warm.POINTS_WARM_CELLS

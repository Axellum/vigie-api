"""GFS's freezing levels of a cell (ADR 0103): an entry of their own, keyed by the cell alone; kept 6 hours when GFS gave levels,
10 minutes when it gave none or could not be read; never counted against the circuit of Open-Meteo; never kept empty by a read
ahead of any visitor.

Zero network calls: every provider is simulated with ``httpx.MockTransport``.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.collectors.rain_chance import RAIN_CHANCE_MODEL
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import CircuitState, DeviceType
from tests.helpers import Provider, SimClock, make_service
from tests.test_point_elevation import CHAMONIX, gfs_freezing, is_freezing_request, open_meteo_router

OWN = "http://open-meteo.internal:8081/v1/forecast"
GFS_HOURS = OpenMeteoCollector.HOURLY_PAST_HOURS + OpenMeteoCollector.FREEZING_FORECAST_HOURS
# GFS's levels of ``gfs_freezing``: 1 200 m 24 hours ago, plus 5 m an hour.
GFS_LEVELS = [1200 + 5 * i for i in range(24 + 72)]


def router(gfs: Callable[[httpx.Request], httpx.Response]) -> Provider:
    """``open_meteo_router``, but GFS answered by ``gfs``."""
    weather = open_meteo_router()
    assert weather.answer is not None
    other = weather.answer
    return Provider(answer=lambda request: gfs(request) if is_freezing_request(request) else other(request))


def levels(series: dict[str, Any]) -> list[int | None]:
    return [hour.freezing_level_m for hour in series["hourly_all"]]


def asked(provider: Provider) -> tuple[int, int]:
    """(requests of the hourly part, requests of GFS's freezing levels); ECMWF's chance of rain (ADR 0119) is neither."""
    gfs = sum(is_freezing_request(r) for r in provider.requests)
    hourly = sum("past_hours" in r.url.params and r.url.params.get("models") != RAIN_CHANCE_MODEL for r in provider.requests)
    return hourly - gfs, gfs


@pytest.mark.parametrize(
    "first",
    [
        pytest.param(lambda request: httpx.Response(503), id="a failed read"),
        pytest.param(lambda request: httpx.Response(200, json=gfs_freezing(levels=[None] * GFS_HOURS)), id="an answer without a level"),
    ],
)
async def test_gfs_without_levels_leaves_the_hours_without_one_for_10_minutes_then_is_asked_again(
    first: Callable[[httpx.Request], httpx.Response], sim_clock: SimClock
) -> None:
    gfs = {"answer": first}
    provider = router(lambda request: gfs["answer"](request))
    collector = OpenMeteoCollector(http_client=provider.client())

    series = await collector.fetch_hourly(*CHAMONIX)
    assert len(series["hourly_all"]) == 96 and set(levels(series)) == {None}  # unknown: no level, never ICON's of the hourly part
    assert asked(provider) == (1, 1)
    # Not a failure of Open-Meteo: its circuit does not count it.
    assert collector.circuit_state == CircuitState.CLOSED and collector.consecutive_failures == 0

    # GFS answers again, but within 10 minutes it is not asked: the hours still have no level.
    gfs["answer"] = lambda request: httpx.Response(200, json=gfs_freezing())
    sim_clock.advance(9 * 60)
    assert set(levels(await collector.fetch_hourly(*CHAMONIX))) == {None}
    assert asked(provider) == (1, 1)

    # Past them, the next read asks it; its levels are set on the hours of the series still cached, and kept 6 hours.
    sim_clock.advance(2 * 60)
    assert levels(await collector.fetch_hourly(*CHAMONIX)) == GFS_LEVELS
    assert asked(provider) == (1, 2)
    sim_clock.advance(5 * 3600)
    assert levels(await collector.fetch_hourly(*CHAMONIX)) == GFS_LEVELS
    assert asked(provider) == (1, 2)


async def test_gfs_failing_again_and_again_never_opens_the_circuit_of_open_meteo(sim_clock: SimClock) -> None:
    provider = router(lambda request: httpx.Response(503))
    collector = OpenMeteoCollector(http_client=provider.client())
    for _ in range(collector.failure_threshold + 2):
        assert set(levels(await collector.fetch_hourly(*CHAMONIX))) == {None}
        sim_clock.advance(OpenMeteoCollector.FREEZING_RETRY_S + 1)
    assert asked(provider)[1] == collector.failure_threshold + 2  # asked again at each read past the 10 minutes
    assert collector.circuit_state == CircuitState.CLOSED and collector.consecutive_failures == 0
    point = await collector.fetch_point(*CHAMONIX)
    assert point["current"] is not None


@pytest.mark.parametrize(
    "own",
    [
        pytest.param(lambda: httpx.Response(200, json=gfs_freezing(levels=[None] * GFS_HOURS)), id="an answer without a level"),
        pytest.param(lambda: httpx.Response(503), id="a failed read"),
    ],
)
async def test_a_read_ahead_by_a_mute_instance_keeps_nothing_for_the_next_visitor(
    own: Callable[[], httpx.Response], sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Our own instance answers GFS without a level (it does not sync it), or fails. The read ahead of the main towns cannot ask
    the public API: it keeps no empty levels and holds no failure, and the visitor of the next minute asks again, the public API
    after our instance."""
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", OWN)

    def gfs(request: httpx.Request) -> httpx.Response:
        if request.url.host == "open-meteo.internal":
            return own()
        return httpx.Response(200, json=gfs_freezing())

    provider = router(gfs)
    open_meteo = OpenMeteoCollector(http_client=provider.client())
    service = make_service(tmp_path / "warm.db", open_meteo=open_meteo, meteofrance_weather=None, meteofrance_overseas=None)

    assert await service.warm_point(*CHAMONIX) is True
    assert [r.url.host for r in provider.requests if is_freezing_request(r)] == ["open-meteo.internal"]
    assert open_meteo.freezing_cache_key_for(*CHAMONIX) not in open_meteo._cache
    assert not open_meteo._freezing_failure_held(open_meteo.freezing_cache_key_for(*CHAMONIX))

    sim_clock.advance(60)
    point = await service.build_point_response(*CHAMONIX, device_type=DeviceType.GENERIC, compact=False)
    assert point.hourly and point.hourly[0].freezing_level_m == 1320  # GFS's, from the public API
    assert [r.url.host for r in provider.requests if is_freezing_request(r)] == [
        "open-meteo.internal",
        "open-meteo.internal",
        "api.open-meteo.com",
    ]
    assert asked(provider)[0] == 1  # the hourly part read ahead is served as it is


async def test_the_top_and_the_foot_read_three_hours_apart_have_one_freezing_level_after_a_new_run(sim_clock: SimClock) -> None:
    """The top of Chamonix read at 7 h, its foot at 10 h, GFS's run changed between them: one level for both, that of the entry of
    the cell, read once; 6 hours after it, both read the new run."""
    run = {"level": 1250.0}
    provider = router(lambda request: httpx.Response(200, json=gfs_freezing(levels=[run["level"]] * GFS_HOURS)))
    collector = OpenMeteoCollector(http_client=provider.client())

    top = await collector.fetch_hourly(*CHAMONIX, elevation_m=2486)
    run["level"] = 1400.0
    sim_clock.advance(3 * 3600)
    foot = await collector.fetch_hourly(*CHAMONIX, elevation_m=1047)
    assert set(levels(top)) == set(levels(foot)) == {1250}
    assert asked(provider) == (2, 1)  # the hourly part at each altitude, GFS once
    assert {r.url.params.get("elevation") for r in provider.requests if is_freezing_request(r)} == {None}

    sim_clock.advance(3 * 3600 + 1)  # the entry of the top's read is 6 hours old
    top, foot = await collector.fetch_hourly(*CHAMONIX, elevation_m=2486), await collector.fetch_hourly(*CHAMONIX, elevation_m=1047)
    assert set(levels(top)) == set(levels(foot)) == {1400}
    assert asked(provider) == (3, 2)


async def test_a_read_of_gfs_the_budget_refuses_is_held_10_minutes_too(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    """A read refused by the budget of the public API is not a failure of Open-Meteo, but every visitor of the cell would try it
    again: it is held 10 minutes, and the hours have no level meanwhile."""
    provider = router(lambda request: httpx.Response(200, json=gfs_freezing()))
    collector = OpenMeteoCollector(http_client=provider.client())
    spend = collector.budget.try_spend
    monkeypatch.setattr(collector.budget, "try_spend", lambda weight, now: weight > 1.5 and spend(weight, now))  # GFS weighs 1

    assert set(levels(await collector.fetch_hourly(*CHAMONIX))) == {None}
    assert collector.budget_refusals == 1 and asked(provider) == (1, 0)
    sim_clock.advance(9 * 60)
    assert set(levels(await collector.fetch_hourly(*CHAMONIX))) == {None}
    assert collector.budget_refusals == 1  # not tried again

    monkeypatch.setattr(collector.budget, "try_spend", spend)
    sim_clock.advance(2 * 60)
    assert levels(await collector.fetch_hourly(*CHAMONIX)) == GFS_LEVELS
    assert collector.budget_refusals == 1 and asked(provider) == (1, 1)
    assert collector.circuit_state == CircuitState.CLOSED


async def test_levels_past_their_6_hours_are_never_served_when_the_budget_refuses_the_new_ones(
    sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GFS's levels read, then 6 hours later the budget refuses the read of the new run: the hours have no level, then and for the
    10 minutes the refusal is held, never the expired run's (``fetch_freezing_levels``: never another expired entry)."""
    provider = router(lambda request: httpx.Response(200, json=gfs_freezing()))
    collector = OpenMeteoCollector(http_client=provider.client())
    assert levels(await collector.fetch_hourly(*CHAMONIX)) == GFS_LEVELS
    assert asked(provider) == (1, 1)

    spend = collector.budget.try_spend
    monkeypatch.setattr(collector.budget, "try_spend", lambda weight, now: weight > 1.5 and spend(weight, now))  # GFS weighs 1
    sim_clock.advance(OpenMeteoCollector.HOURLY_TTL_SECONDS + 1)
    assert set(levels(await collector.fetch_hourly(*CHAMONIX))) == {None}
    assert collector.budget_refusals == 1 and asked(provider) == (2, 1)
    sim_clock.advance(5 * 60)  # the refusal held: the expired entry is all the cache has for the cell
    assert set(levels(await collector.fetch_hourly(*CHAMONIX))) == {None}
    assert collector.budget_refusals == 1 and asked(provider) == (2, 1)

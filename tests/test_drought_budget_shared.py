"""The budget of VigiEau (300 requests in 15 minutes) stays for the places nobody has asked yet.

On 2026-12-27 a check of many places used it up two minutes after a restart: with nothing in memory, no place had a drought for
14 minutes. VigiEau is simulated here: no request is sent.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from app.callers import caller_of, reading_for
from app.collectors.base import CollectorUnavailableError
from app.collectors.budget import QUOTAS
from app.collectors.vigieau import DEPARTMENT_CONFIRMED_FOR_S, SPARE_BUDGET_PART, VigiEauCollector
from app.services.aggregator import AggregatorService
from tests.helpers import Provider, SimClock, make_service

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "vigieau"
DINARD, CELL = (48.65, -2.05), 0.05  # a node in the water; VigiEau has a zone on the ground, at 48.64, -2.06
LYON, NEAR_LYON = (45.76, 4.84), (45.76, 4.80)  # both in the Rhône
ONE = caller_of("192.0.2.1")
OTHER = caller_of("192.0.2.2")


def _json(name: str) -> httpx.Response:
    return httpx.Response(200, content=(FIXTURES / name).read_bytes())


def _vigieau(request: httpx.Request) -> httpx.Response:
    params = request.url.params
    if (params["lat"], params["lon"]) == ("48.64", "-2.06"):
        return _json("zones_v2_halluin_node_with_zone.json")
    return _json("zones_v2_lyon_latlon_commune.json" if "commune" in params else "zones_v2_lyon_latlon.json")


def _service(path: Path, provider: Provider) -> AggregatorService:
    return make_service(path, vigieau=VigiEauCollector(http_client=provider.client()))


def _use(service: AggregatorService, sim_clock: SimClock, part: float) -> None:
    """Spend ``part`` of the budget of VigiEau, as other places would."""
    limit = QUOTAS["vigieau"].limits[0]
    assert service.vigieau.budget.try_spend(limit.calls * service.vigieau.budget.fraction * part, sim_clock.now)


async def test_one_confirmation_serves_the_points_of_a_department_for_a_minute(sim_clock: SimClock) -> None:
    provider = Provider(answer=_vigieau)
    collector = VigiEauCollector(http_client=provider.client())
    first = (await collector.fetch_point(*LYON)).value
    again = (await collector.fetch_point(*NEAR_LYON)).value
    assert first.status == again.status == "confirmed_none"
    assert (again.snapped_lat, again.snapped_lon) == NEAR_LYON
    assert provider.count == 3  # each point alone, and one commune
    assert (await collector.fetch_point(43.60, 1.44)).value.status == "confirmed_none"
    assert provider.count == 5  # Toulouse is in another department: asked for itself


async def test_an_old_confirmation_does_not_vouch_for_a_bad_moment(sim_clock: SimClock) -> None:
    """Unwell, VigiEau answers like a point in no zone, with a commune too: past the minute this is "not known", never "none"."""
    unwell = False

    def answer(request: httpx.Request) -> httpx.Response:
        return _json("zones_v2_lyon_latlon.json") if unwell else _vigieau(request)

    collector = VigiEauCollector(http_client=Provider(answer=answer).client())
    await collector.fetch_point(*LYON)
    unwell = True
    sim_clock.advance(DEPARTMENT_CONFIRMED_FOR_S + 1)
    assert (await collector.fetch_point(*NEAR_LYON)).value.status == "unavailable"


@pytest.mark.parametrize("cell", [CELL, 0.01])
async def test_the_coast_leaves_the_second_half_of_the_budget_to_the_others(tmp_path: Path, sim_clock: SimClock, cell: float) -> None:
    provider = Provider(answer=_vigieau)
    service = _service(tmp_path / "coast.db", provider)
    _use(service, sim_clock, SPARE_BUDGET_PART)
    # The node is in the water: without its ground the drought is not known, and never "no restriction".
    assert await service.get_drought_safe(*DINARD, cell) is None
    with pytest.raises(CollectorUnavailableError):
        await service.get_drought_zones(lat=DINARD[0], lon=DINARD[1], cell=cell)
    asked = provider.count
    assert asked == 2  # the node, alone then with a commune; nothing around it
    inland = await service.get_drought_safe(*LYON, cell)
    assert inland is not None and inland.status == "confirmed_none"
    sim_clock.advance(901)  # the budget is free again
    coast = await service.get_drought_safe(*DINARD, cell)
    assert coast is not None and coast.max_level == "vigilance" and not coast.stale


async def test_the_last_zone_of_the_coast_is_told_with_its_age_when_there_is_no_room(tmp_path: Path, sim_clock: SimClock) -> None:
    service = _service(tmp_path / "old.db", Provider(answer=_vigieau))
    fresh = await service.get_drought_safe(*DINARD, CELL)
    assert fresh is not None and not fresh.stale
    sim_clock.advance(2 * 3600)
    _use(service, sim_clock, SPARE_BUDGET_PART)
    old = await service.get_drought_safe(*DINARD, CELL)
    assert old is not None and old.max_level == "vigilance"
    assert old.stale and old.fetched_age_s == 2 * 3600


async def test_one_caller_cannot_use_up_the_budget_of_the_drought(sim_clock: SimClock) -> None:
    collector = VigiEauCollector(http_client=Provider(answer=_vigieau).client())
    with reading_for(ONE):
        refused = 0
        for step in range(200):
            try:
                await collector.fetch_point(44.0 + 0.02 * step, 2.0, with_commune=False)
            except CollectorUnavailableError:
                refused += 1
    assert refused > 0
    assert collector.budget.used_part(sim_clock.now) <= 0.4
    with reading_for(OTHER):
        assert (await collector.fetch_point(*LYON)).value.status == "confirmed_none"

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
from app.collectors.grid import coord_str
from app.collectors.vigieau import VigiEauCollector
from app.services.aggregator import AggregatorService
from tests.helpers import Provider, SimClock, make_service

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "vigieau"
DINARD, CELL = (48.65, -2.05), 0.05  # a node in the water; VigiEau has a zone on the ground, at 48.64, -2.06
CANCALE = (48.70, -1.85)  # a node in the water too, but on the ground in the simplified borders
HALLUIN = (50.80, 3.10)  # a node in Belgium whose cell reaches into France
LYON = (45.76, 4.84)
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


@pytest.mark.parametrize(("place", "cell"), [(DINARD, CELL), (DINARD, 0.01), (CANCALE, CELL)])
async def test_the_coast_leaves_the_second_half_of_the_budget_to_the_others(
    tmp_path: Path, sim_clock: SimClock, place: tuple[float, float], cell: float
) -> None:
    provider = Provider(answer=_vigieau)
    service = _service(tmp_path / "coast.db", provider)
    _use(service, sim_clock, 0.5)
    # VigiEau has no zone at the node: without the ground around it the drought is not known, which is said, and never "no restriction".
    unread = await service.get_drought_safe(*place, cell)
    assert unread is not None and unread.status == "unavailable" and unread.restrictions_in_force is None
    with pytest.raises(CollectorUnavailableError):
        await service.get_drought_zones(lat=place[0], lon=place[1], cell=cell)
    asked = provider.count
    assert asked == 2  # the node, alone then with a commune; nothing around it
    inland = await service.get_drought_safe(*LYON, cell)
    assert inland is not None and inland.status == "confirmed_none"
    sim_clock.advance(901)  # the budget is free again
    coast = await service.get_drought_safe(*place, cell)
    if place == DINARD:
        assert coast is not None and coast.max_level == "vigilance" and not coast.stale
    else:
        assert coast is not None and coast.status == "confirmed_none"  # all is read, and no zone is found


async def test_the_coast_and_the_border_are_read_around_their_node_below_and_past_half_the_budget(tmp_path: Path, sim_clock: SimClock) -> None:
    provider = Provider(answer=_vigieau)
    service = _service(tmp_path / "half.db", provider)
    _use(service, sim_clock, 0.45)
    coast = await service.get_drought_safe(*DINARD, CELL)
    assert coast is not None and coast.max_level == "vigilance"
    _use(service, sim_clock, 0.1)
    asked = provider.count
    assert await service.get_drought_safe(*HALLUIN, CELL) is None  # in no zone here
    assert provider.count == asked + 3  # its first answer, not a better one: read past half the budget


async def test_the_last_zone_of_the_coast_is_told_with_its_age_when_there_is_no_room(tmp_path: Path, sim_clock: SimClock) -> None:
    service = _service(tmp_path / "old.db", Provider(answer=_vigieau))
    fresh = await service.get_drought_safe(*DINARD, CELL)
    assert fresh is not None and not fresh.stale
    sim_clock.advance(2 * 3600)
    _use(service, sim_clock, 0.5)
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


async def test_the_last_answer_of_a_coast_read_whole_is_told_with_its_age_when_vigieau_fails(tmp_path: Path, sim_clock: SimClock) -> None:
    failing = False

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500) if failing else _vigieau(request)

    service = _service(tmp_path / "failing.db", Provider(answer=answer))
    whole = await service.get_drought_safe(*CANCALE, CELL)
    assert whole is not None and whole.status == "confirmed_none" and not whole.stale
    failing = True
    sim_clock.advance(61 * 60)
    old = await service.get_drought_safe(*CANCALE, CELL)
    assert old is not None and old.status == "confirmed_none" and old.stale and old.fetched_age_s == 61 * 60
    sim_clock.advance(24 * 3600)
    late = await service.get_drought_safe(*CANCALE, CELL)
    assert late is not None and late.status == "unavailable"


@pytest.mark.parametrize("failing", [False, True])  # past half the budget, or VigiEau down
@pytest.mark.parametrize("place", [DINARD, CANCALE])
async def test_a_zone_held_at_the_third_node_is_told_when_the_first_ones_cannot_be_read(
    tmp_path: Path, sim_clock: SimClock, place: tuple[float, float], failing: bool
) -> None:
    """A node in no zone is kept five minutes, a zone an hour: the first two are old when the third still holds its zone."""
    down = False
    offline = make_service(tmp_path / "nodes.db")
    third = [n for n in offline.drought_cell_nodes(*place, CELL) if (n.lat, n.lon) != place][2]
    zone_at = (coord_str(third.lat), coord_str(third.lon))

    def answer(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if down:
            return httpx.Response(500)
        if (params["lat"], params["lon"]) == zone_at:
            return _json("zones_v2_halluin_node_with_zone.json")
        return _json("zones_v2_lyon_latlon_commune.json" if "commune" in params else "zones_v2_lyon_latlon.json")

    provider = Provider(answer=answer)
    service = _service(tmp_path / "third.db", provider)
    first = await service.get_drought_safe(*place, CELL)
    assert first is not None and first.max_level == "vigilance" and first.cell_part == third
    if failing:
        down = True
    else:
        _use(service, sim_clock, 0.5)
    for minutes, old in ((6, False), (61, True)):
        sim_clock.advance(minutes * 60 - (6 * 60 if old else 0))
        if old and not failing:
            _use(service, sim_clock, 0.5)  # the first half left the window of 15 minutes
        held = await service.get_drought_safe(*place, CELL)
        assert held is not None and held.max_level == "vigilance" and held.stale is old
        assert held.fetched_age_s == (61 * 60 if old else None)

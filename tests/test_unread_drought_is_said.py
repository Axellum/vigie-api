"""The drought block of ``/v1/point`` when VigiEau cannot be read: "unavailable" where VigiEau covers the place, null elsewhere.

A null block said the same of a place outside France and of a French place whose drought was not read: a client had nothing to tell,
and an outage looked like "nothing to report"."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from app.collectors.budget import QUOTAS
from app.collectors.vigieau import VigiEauCollector
from tests.helpers import Provider, SimClock, make_service

LYON = (45.76, 4.84)
SAINT_DENIS = (-20.88, 55.45)
HALLUIN_NODE = (50.8, 3.1)  # in Belgium for the borders, its cell reaches into France
BRUSSELS_NODE = (50.85, 4.35)
CELL = 0.05


def _down() -> Provider:
    return Provider(answer=lambda request: httpx.Response(503))


@pytest.mark.parametrize("place", [LYON, SAINT_DENIS])
@pytest.mark.parametrize("cell", [None, 0.01, CELL])
async def test_an_outage_is_said_in_france(tmp_path: Path, place: tuple[float, float], cell: float | None) -> None:
    service = make_service(tmp_path / "down.db", vigieau=VigiEauCollector(http_client=_down().client()))
    drought = (await service.build_point_response(lat=place[0], lon=place[1], cell=cell)).drought
    assert drought is not None and drought.status == "unavailable"
    assert drought.max_level is None and drought.restrictions_in_force is None and drought.zones == []
    assert drought.cell_part is None and not drought.stale
    assert "VigiEau" in drought.attribution


async def test_a_spent_budget_is_said_and_asks_nothing(tmp_path: Path, sim_clock: SimClock) -> None:
    provider = _down()
    service = make_service(tmp_path / "spent.db", vigieau=VigiEauCollector(http_client=provider.client()))
    limit = QUOTAS["vigieau"].limits[0]
    assert service.vigieau.budget.try_spend(limit.calls * service.vigieau.budget.fraction, sim_clock.now)
    drought = await service.get_drought_safe(*LYON, CELL)
    assert drought is not None and drought.status == "unavailable"
    assert provider.count == 0


async def test_nothing_is_said_outside_france(tmp_path: Path) -> None:
    provider = _down()
    service = make_service(tmp_path / "abroad.db", vigieau=VigiEauCollector(http_client=provider.client()))
    assert await service.get_drought_safe(*BRUSSELS_NODE, CELL) is None
    assert await service.get_drought_safe(*HALLUIN_NODE) is None  # no cell: a position in Belgium
    assert provider.count == 0


async def test_across_the_border_an_outage_names_the_part_of_the_cell_it_is_about(tmp_path: Path) -> None:
    """A client knows on which side its place is: like a zone read there, "not known" is about the French part only."""
    service = make_service(tmp_path / "border.db", vigieau=VigiEauCollector(http_client=_down().client()))
    drought = await service.get_drought_safe(*HALLUIN_NODE, CELL)
    assert drought is not None and drought.status == "unavailable"
    assert drought.cell_part is not None and drought.cell_part.country == "FR"


async def test_an_error_that_is_not_an_outage_is_said_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    service = make_service(tmp_path / "broken.db", vigieau=VigiEauCollector(http_client=_down().client()))

    async def broken(*args: object, **kwargs: object) -> None:
        raise httpx.ReadTimeout("late")

    monkeypatch.setattr(service.vigieau, "fetch_point", broken)
    drought = await service.get_drought_safe(*LYON)
    assert drought is not None and drought.status == "unavailable"
    assert "ReadTimeout" in caplog.text and str(LYON[0]) not in caplog.text


async def test_an_outage_is_not_logged_as_a_fault_of_ours(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    service = make_service(tmp_path / "quiet.db", vigieau=VigiEauCollector(http_client=_down().client()))
    await service.get_drought_safe(*LYON)
    assert "The drought of a point could not be read" not in caplog.text


async def test_the_margin_of_the_borders_answers_as_france(tmp_path: Path) -> None:
    """Monaco is within the margin VigiEau is asked for, with or without an outage."""
    service = make_service(tmp_path / "margin.db", vigieau=VigiEauCollector(http_client=_down().client()))
    drought = await service.get_drought_safe(43.75, 7.4)
    assert drought is not None and drought.status == "unavailable" and drought.cell_part is None


async def test_a_node_abroad_searches_its_cell_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The search of the covered part of a cell is the cost of a point abroad: an answer that needs no fallback pays for it once."""
    service = make_service(tmp_path / "once.db", vigieau=VigiEauCollector(http_client=_down().client()))
    calls = []
    search = service.drought_cell_nodes
    monkeypatch.setattr(service, "drought_cell_nodes", lambda *a, **k: calls.append(a) or search(*a, **k))
    assert await service.get_drought_safe(*BRUSSELS_NODE, CELL) is None
    assert len(calls) == 1

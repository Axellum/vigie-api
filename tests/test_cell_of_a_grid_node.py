"""The avalanche bulletin and the drought of a grid cell, for a client that sends the node of its cell, not its position (ADR 0092).

The site never sends the visitor's position: it sends the node of the 0.05° weather grid nearest to it. Two answers read at the node
were not the place's on 2026-12-18 (read again in production at 21:20 UTC that day):

* **Briançon** (44.898, 6.644) is in the BRA massif Queyras (``FR-BRA-17``); the node of its cell (44.90, 6.65) is in the Thabor
  (``FR-BRA-13``). With ``cell``, ``GET /v1/avalanches`` also answers for every massif and every Euregio micro-region the cell touches
  (``cell_regions``), and the browser keeps the one of the place. Trento shows the same for two micro-regions of the Euregio.
* **Halluin** (50.783, 3.125, Nord) has the VigiEau zone of the Marque and the Deûle; the node of its cell (50.80, 3.10) is in Belgium
  for the bundled borders, so the API sent no request and the drought was gone. With ``cell``, when the node is outside VigiEau's
  territories but its cell reaches into one, the drought is read at the nearest node of VigiEau's own grid in the covered part of the
  cell that VigiEau places in a zone, and says so (``cell_part``).

What the API receives is the node, as before: nothing here needs, or could learn, the visitor's position. The bulletins are the
recorded ones of ``tests/fixtures/avalanches/`` given the codes and names of the two massifs (a document of Mont-Blanc and one of
Haute-Bigorre, so that the two answers differ); the VigiEau answers are the ones recorded at the nodes of Halluin's cell (README of
``tests/fixtures/vigieau/``). No test reaches the network.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest

from app.collectors.avalanches import get_euregio_index, parse_euregio_json
from app.collectors.base import CollectorUnavailableError, Fetched
from app.collectors.grid import coord_str, snap_to_grid
from app.collectors.meteofrance_bra import MeteoFranceBRACollector
from app.collectors.vigieau import VigiEauCollector
from tests.conftest import World
from tests.helpers import Provider, SimClock, make_service

AVALANCHES = Path(__file__).resolve().parent / "fixtures" / "avalanches"
VIGIEAU = Path(__file__).resolve().parent / "fixtures" / "vigieau"
SAMPLE_KEY = "mf_bra_secret_token_1234567890abcdef=="

# The day the two BRA documents were recorded, between their writing (16:00 Paris) and their end (17 Nov 18:00 Paris).
BRA_NOW = datetime(2026, 11, 16, 18, 0, tzinfo=timezone.utc)
EUREGIO_WINTER_NOW = datetime(2026, 3, 15, 10, 0, 0, tzinfo=timezone.utc)

BRIANCON = (44.898, 6.644)  # in the Queyras
BRIANCON_NODE = (44.9, 6.65)  # in the Thabor
TRENTO = (46.0666, 11.1264)  # IT-32-TN-03
TRENTO_NODE = (46.05, 11.15)  # IT-32-TN-10
HALLUIN = (50.783, 3.125)
HALLUIN_NODE = (50.8, 3.1)  # the node the site sends since it rounds a half to even (vigie-web #336)
HALLUIN_NODE_HALF_UP = (50.8, 3.15)  # the node it sent before
PARIS_NODE = (48.85, 2.35)
BRUSSELS_NODE = (50.85, 4.35)
DINARD_NODE = (48.65, -2.05)  # in the water, off a town on the ground
NICE_NODE = (43.7, 7.25)  # on the ground, in a cell of the coast
CELL = 0.05
APP_CELL = 0.01  # the cell the Android app sends


def _set_now(sim_clock: SimClock, when: datetime) -> None:
    sim_clock.now = when.timestamp() - SimClock.EPOCH


def _bra_document(source: str, code: int, name: str) -> bytes:
    """A recorded BRA document given another massif's code and name."""
    xml = (AVALANCHES / source).read_text(encoding="utf-8")
    for old in ('ID="3" MASSIF="Mont-Blanc"', 'ID="66" MASSIF="Haute-Bigorre"'):
        xml = xml.replace(old, f'ID="{code}" MASSIF="{name}"')
    return xml.encode("utf-8")


QUEYRAS_XML = _bra_document("meteofrance_bra_mont_blanc.xml", 17, "Queyras")  # danger 3
THABOR_XML = _bra_document("meteofrance_bra_haute_bigorre.xml", 13, "Thabor")  # danger 1


def _bra_client(seen: list[str]) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        code = request.url.params.get("id-massif", "")
        seen.append(code)
        return {"17": httpx.Response(200, content=QUEYRAS_XML), "13": httpx.Response(200, content=THABOR_XML)}.get(code, httpx.Response(404))

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _bra_service(tmp_path: Path, seen: list[str]):  # type: ignore[no-untyped-def]
    return make_service(tmp_path / "bra.db", meteofrance_bra=MeteoFranceBRACollector(SAMPLE_KEY, http_client=_bra_client(seen)))


def _by_region(regions: list[Any]) -> dict[str, Any]:
    return {r.region_id: r for r in regions}


# --- Briançon: the bulletin of each massif the cell touches ---------------------------------------------------------------------


@pytest.mark.asyncio
async def test_briancon_the_cell_answers_for_the_queyras_and_the_thabor(tmp_path: Path, sim_clock: SimClock) -> None:
    _set_now(sim_clock, BRA_NOW)
    seen: list[str] = []
    service = _bra_service(tmp_path, seen)

    # The place itself is in the Queyras, its node in the Thabor: the answer at the node is the Thabor's, as before.
    at_place = await service.get_avalanches(lat=BRIANCON[0], lon=BRIANCON[1])
    assert (at_place.region_id, at_place.max_danger_level) == ("FR-BRA-17", 3)
    at_node = await service.get_avalanches(lat=BRIANCON_NODE[0], lon=BRIANCON_NODE[1])
    assert (at_node.region_id, at_node.region_name, at_node.max_danger_level) == ("FR-BRA-13", "Thabor", 1)
    assert at_node.cell_regions == []  # without `cell`, nothing more

    cell = await service.get_avalanches(lat=BRIANCON_NODE[0], lon=BRIANCON_NODE[1], cell=CELL)
    # What the node answers is unchanged...
    assert (cell.status, cell.region_id, cell.max_danger_level) == ("active", "FR-BRA-13", 1)
    assert [b.bulletin_id.split("-2026")[0] for b in cell.bulletins] == ["FR-BRA-13"]
    # ...and the cell answers for both massifs, each with its own bulletin.
    regions = _by_region(cell.cell_regions)
    assert set(regions) >= {"FR-BRA-17", "FR-BRA-13"}
    queyras, thabor = regions["FR-BRA-17"], regions["FR-BRA-13"]
    assert (queyras.region_name, queyras.covered_by, queyras.status, queyras.max_danger_level) == ("Queyras", "meteofrance_bra", "active", 3)
    assert [b.bulletin_id.split("-2026")[0] for b in queyras.bulletins] == ["FR-BRA-17"]
    assert (thabor.region_name, thabor.status, thabor.max_danger_level) == ("Thabor", "active", 1)
    assert "Météo-France" in (queyras.attribution or "")
    assert cell.query.cell == CELL
    # One request a massif, kept 30 minutes: asking again costs nothing.
    asked = len(seen)
    await service.get_avalanches(lat=BRIANCON_NODE[0], lon=BRIANCON_NODE[1], cell=CELL)
    assert len(seen) == asked and sorted(set(seen)) == sorted(seen)


@pytest.mark.asyncio
async def test_a_massif_of_the_cell_without_a_bulletin_says_so_and_never_borrows_another(tmp_path: Path, sim_clock: SimClock) -> None:
    _set_now(sim_clock, BRA_NOW)
    service = make_service(
        tmp_path / "bra.db",
        meteofrance_bra=MeteoFranceBRACollector(
            SAMPLE_KEY,
            http_client=httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda r: httpx.Response(200, content=THABOR_XML) if r.url.params.get("id-massif") == "13" else httpx.Response(404)
                )
            ),
        ),
    )
    cell = await service.get_avalanches(lat=BRIANCON_NODE[0], lon=BRIANCON_NODE[1], cell=CELL)
    queyras = _by_region(cell.cell_regions)["FR-BRA-17"]
    assert (queyras.status, queyras.max_danger_level, queyras.bulletins) == ("confirmed_none", None, [])


@pytest.mark.asyncio
async def test_a_massif_of_the_cell_that_cannot_be_read_is_unavailable_and_the_answer_stands(tmp_path: Path, sim_clock: SimClock) -> None:
    _set_now(sim_clock, BRA_NOW)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=THABOR_XML) if request.url.params.get("id-massif") == "13" else httpx.Response(500)

    service = make_service(
        tmp_path / "bra.db",
        meteofrance_bra=MeteoFranceBRACollector(SAMPLE_KEY, http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))),
    )
    cell = await service.get_avalanches(lat=BRIANCON_NODE[0], lon=BRIANCON_NODE[1], cell=CELL)
    assert (cell.status, cell.region_id) == ("active", "FR-BRA-13")
    queyras = _by_region(cell.cell_regions)["FR-BRA-17"]
    assert (queyras.status, queyras.max_danger_level, queyras.bulletins) == ("unavailable", None, [])


def test_briancon_over_http(world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    _set_now(sim_clock, BRA_NOW)
    # Put back after the test: the application of the tests has no BRA collector (no key), and other tests count its collectors.
    monkeypatch.setattr(world.aggregator, "meteofrance_bra", MeteoFranceBRACollector(SAMPLE_KEY, http_client=_bra_client([])))

    plain = world.client.get(f"/v1/avalanches?lat={BRIANCON_NODE[0]}&lon={BRIANCON_NODE[1]}")
    assert plain.status_code == 200 and plain.json()["cell_regions"] == [] and plain.json()["region_id"] == "FR-BRA-13"

    r = world.client.get(f"/v1/avalanches?lat={BRIANCON_NODE[0]}&lon={BRIANCON_NODE[1]}&cell={CELL}")
    assert r.status_code == 200
    body = r.json()
    assert body["region_id"] == "FR-BRA-13" and body["query"] == {"lat": BRIANCON_NODE[0], "lon": BRIANCON_NODE[1], "cell": CELL}
    regions = {r["region_id"]: r for r in body["cell_regions"]}
    assert regions["FR-BRA-17"]["region_name"] == "Queyras" and regions["FR-BRA-17"]["max_danger_level"] == 3
    assert regions["FR-BRA-17"]["bulletins"][0]["danger_ratings"][1]["elevation"] == {"lower_bound": 2700, "upper_bound": None}
    assert regions["FR-BRA-13"]["max_danger_level"] == 1

    # A cell is one of the grids the API serves (0.01 or 0.05): a larger square would ask a provider for regions far from the place.
    assert world.client.get(f"/v1/avalanches?lat={BRIANCON_NODE[0]}&lon={BRIANCON_NODE[1]}&cell=0.5").status_code == 422
    assert world.client.get(f"/v1/avalanches?lat={BRIANCON_NODE[0]}&lon={BRIANCON_NODE[1]}&cell=0").status_code == 422


@pytest.mark.asyncio
async def test_a_cell_outside_every_region_has_none(tmp_path: Path, sim_clock: SimClock) -> None:
    _set_now(sim_clock, BRA_NOW)
    seen: list[str] = []
    service = _bra_service(tmp_path, seen)
    paris = await service.get_avalanches(lat=PARIS_NODE[0], lon=PARIS_NODE[1], cell=CELL)
    assert paris.status == "outside_coverage" and paris.cell_regions == [] and seen == []


# --- Trento: two micro-regions of the Euregio -----------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_trento_the_cell_answers_for_both_micro_regions(tmp_path: Path, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    _set_now(sim_clock, EUREGIO_WINTER_NOW)
    service = make_service(tmp_path / "euregio.db")
    feed = parse_euregio_json(
        json.loads((AVALANCHES / "euregio_winter_caaml_en.json").read_text(encoding="utf-8")), EUREGIO_WINTER_NOW, get_euregio_index()
    )
    monkeypatch.setattr(service.euregio_avalanche, "fetch_feed", AsyncMock(return_value=Fetched(feed)))

    assert (await service.get_avalanches(lat=TRENTO[0], lon=TRENTO[1])).region_id == "IT-32-TN-03"
    cell = await service.get_avalanches(lat=TRENTO_NODE[0], lon=TRENTO_NODE[1], cell=CELL)
    assert (cell.region_id, cell.max_danger_level) == ("IT-32-TN-10", 3)
    regions = _by_region(cell.cell_regions)
    assert (regions["IT-32-TN-03"].covered_by, regions["IT-32-TN-03"].status, regions["IT-32-TN-03"].max_danger_level) == (
        "euregio_avalanche",
        "active",
        2,
    )
    assert regions["IT-32-TN-10"].max_danger_level == 3
    assert all(r.covered_by == "euregio_avalanche" for r in cell.cell_regions)


# --- Halluin: the drought of the French part of the cell -------------------------------------------------------------------------


def _vigieau_at_halluin(request: httpx.Request) -> httpx.Response:
    """VigiEau as recorded at the nodes of Halluin's cell on 2026-12-18: a zone at 50.78, 3.12 and 50.78, 3.14, none at 50.78, 3.08
    or 50.78, 3.10 (VigiEau places no zone there). Any other request is a test failure."""
    lat, lon = request.url.params["lat"], request.url.params["lon"]
    assert "commune" not in request.url.params, "a node of the part of a cell is never asked again with a commune"
    name = {
        ("50.78", "3.12"): "zones_v2_halluin_node_with_zone.json",
        ("50.78", "3.14"): "zones_v2_halluin_node_with_zone.json",
        ("50.78", "3.1"): "zones_v2_halluin_node_without_zone.json",
        ("50.78", "3.08"): "zones_v2_halluin_node_without_zone.json",
    }.get((lat, lon))
    assert name is not None, f"unexpected VigiEau request at {lat}, {lon}"
    return httpx.Response(200, json=json.loads((VIGIEAU / name).read_text(encoding="utf-8")))


def _asked(provider: Provider) -> list[tuple[str, str]]:
    return [(r.url.params["lat"], r.url.params["lon"]) for r in provider.requests]


@pytest.mark.asyncio
async def test_halluin_the_drought_of_the_cell_is_read_on_its_french_part(tmp_path: Path) -> None:
    provider = Provider(answer=_vigieau_at_halluin)
    service = make_service(tmp_path / "halluin.db", vigieau=VigiEauCollector(http_client=provider.client()))

    # Without `cell` the node is outside VigiEau's territories, as before: no request, no drought.
    assert (await service.get_drought_zones(lat=HALLUIN_NODE[0], lon=HALLUIN_NODE[1])).status == "outside_coverage"
    assert (await service.build_point_response(lat=HALLUIN_NODE[0], lon=HALLUIN_NODE[1])).drought is None
    assert provider.count == 0

    detail = await service.get_drought_zones(lat=HALLUIN_NODE[0], lon=HALLUIN_NODE[1], cell=CELL)
    # The nodes of the French part, nearest first, until VigiEau places one in a zone: 50.78, 3.10 and 50.78, 3.08 have none.
    assert _asked(provider) == [("50.78", "3.1"), ("50.78", "3.08"), ("50.78", "3.12")]
    assert detail.status == "available" and detail.max_level == "vigilance" and detail.department == "59"
    assert detail.restrictions_in_force is False
    assert {z.name for z in detail.zones} == {"Bassins versants de la Marque et de la Deûle"}
    assert detail.cell_part is not None
    assert (detail.cell_part.lat, detail.cell_part.lon, detail.cell_part.country) == (50.78, 3.12, "FR")
    assert detail.query["cell"] == CELL

    point = await service.build_point_response(lat=HALLUIN_NODE[0], lon=HALLUIN_NODE[1], cell=CELL)
    assert point.drought is not None and point.drought.status == "available" and point.drought.max_level == "vigilance"
    assert point.drought.cell_part is not None and (point.drought.cell_part.lat, point.drought.cell_part.lon) == (50.78, 3.12)
    assert provider.count == 3  # every node's answer was kept: the point asked nothing again


@pytest.mark.asyncio
async def test_halluin_the_node_the_site_sent_before_is_read_the_same_way(tmp_path: Path) -> None:
    provider = Provider(answer=_vigieau_at_halluin)
    service = make_service(tmp_path / "halluin.db", vigieau=VigiEauCollector(http_client=provider.client()))
    point = await service.build_point_response(lat=HALLUIN_NODE_HALF_UP[0], lon=HALLUIN_NODE_HALF_UP[1], cell=CELL)
    assert _asked(provider) == [("50.78", "3.14")]
    assert point.drought is not None and point.drought.max_level == "vigilance"
    assert (point.drought.cell_part.lat, point.drought.cell_part.lon) == (50.78, 3.14)  # type: ignore[union-attr]


@pytest.mark.asyncio
async def test_no_zone_in_the_french_part_is_no_answer_never_no_restriction(tmp_path: Path) -> None:
    """VigiEau places none of the nodes it is asked for in a zone: the drought stays unknown, never "no restriction"."""
    empty = json.loads((VIGIEAU / "zones_v2_halluin_node_without_zone.json").read_text(encoding="utf-8"))
    provider = Provider(payload=empty)
    service = make_service(tmp_path / "none.db", vigieau=VigiEauCollector(http_client=provider.client()))
    point = await service.build_point_response(lat=HALLUIN_NODE[0], lon=HALLUIN_NODE[1], cell=CELL)
    assert point.drought is None
    detail = await service.get_drought_zones(lat=HALLUIN_NODE[0], lon=HALLUIN_NODE[1], cell=CELL)
    assert detail.status == "outside_coverage" and detail.cell_part is None and detail.restrictions_in_force is None
    assert provider.count == 3  # three nodes at most, each asked once and kept


@pytest.mark.asyncio
async def test_a_cell_that_does_not_reach_france_asks_nothing(tmp_path: Path) -> None:
    provider = Provider(answer=_vigieau_at_halluin)
    service = make_service(tmp_path / "brussels.db", vigieau=VigiEauCollector(http_client=provider.client()))
    assert (await service.build_point_response(lat=BRUSSELS_NODE[0], lon=BRUSSELS_NODE[1], cell=CELL)).drought is None
    assert (await service.get_drought_zones(lat=BRUSSELS_NODE[0], lon=BRUSSELS_NODE[1], cell=CELL)).status == "outside_coverage"
    assert provider.count == 0


@pytest.mark.asyncio
async def test_a_node_in_france_is_read_at_the_node_as_before(tmp_path: Path) -> None:
    paris = json.loads((VIGIEAU / "zones_v2_paris.json").read_text(encoding="utf-8"))
    provider = Provider(payload=paris)
    service = make_service(tmp_path / "paris.db", vigieau=VigiEauCollector(http_client=provider.client()))
    point = await service.build_point_response(lat=PARIS_NODE[0], lon=PARIS_NODE[1], cell=CELL)
    assert point.drought is not None and point.drought.cell_part is None
    # The VigiEau node of the asked position, as without `cell`.
    assert _asked(provider) == [tuple(coord_str(v) for v in snap_to_grid(PARIS_NODE[0], PARIS_NODE[1], 0.02))]


# --- Dinard: the node of the cell of a seaside town is in the water ---------------------------------------------------------------


def _vigieau_at_dinard(request: httpx.Request) -> httpx.Response:
    """VigiEau on 2026-12-26: a zone on the ground at 48.64, -2.06; none in the water, where a commune gets "no restriction"."""
    params = request.url.params
    if (params["lat"], params["lon"]) == ("48.64", "-2.06"):
        name = "zones_v2_halluin_node_with_zone.json"
    else:
        name = "zones_v2_lyon_latlon_commune.json" if "commune" in params else "zones_v2_lyon_latlon.json"
    return httpx.Response(200, content=(VIGIEAU / name).read_bytes())


@pytest.mark.asyncio
async def test_a_node_in_the_water_reads_the_zone_of_the_ground_never_no_restriction(tmp_path: Path) -> None:
    provider = Provider(answer=_vigieau_at_dinard)
    service = make_service(tmp_path / "dinard.db", vigieau=VigiEauCollector(http_client=provider.client()))
    # Without `cell`, the position is taken as it is: nothing changes.
    plain = await service.get_drought_zones(lat=DINARD_NODE[0], lon=DINARD_NODE[1])
    assert plain.status == "confirmed_none" and plain.cell_part is None

    detail = await service.get_drought_zones(lat=DINARD_NODE[0], lon=DINARD_NODE[1], cell=CELL)
    assert (detail.status, detail.max_level) == ("available", "vigilance")
    assert detail.cell_part is not None and (detail.cell_part.lat, detail.cell_part.lon) == (48.64, -2.06)
    point = await service.build_point_response(lat=DINARD_NODE[0], lon=DINARD_NODE[1], cell=CELL)
    assert point.drought is not None and point.drought.max_level == "vigilance"
    assert point.drought.cell_part == detail.cell_part


@pytest.mark.asyncio
@pytest.mark.parametrize("node", [(48.63, -2.05), (48.64, -2.04)])  # the second is itself a node of VigiEau's grid, in the water
async def test_a_small_cell_of_the_coast_is_read_one_step_of_vigieau_around(tmp_path: Path, node: tuple[float, float]) -> None:
    """The Android app sends a cell of 0.01°, finer than VigiEau's grid (0.02°): it holds no other node than the one in the water."""
    provider = Provider(answer=_vigieau_at_dinard)
    service = make_service(tmp_path / "app.db", vigieau=VigiEauCollector(http_client=provider.client()))
    detail = await service.get_drought_zones(lat=node[0], lon=node[1], cell=APP_CELL)
    assert (detail.status, detail.max_level) == ("available", "vigilance")
    assert detail.cell_part is not None and (detail.cell_part.lat, detail.cell_part.lon) == (48.64, -2.06)
    point = await service.build_point_response(lat=node[0], lon=node[1], cell=APP_CELL)
    assert point.drought is not None and point.drought.max_level == "vigilance"
    assert point.drought.cell_part == detail.cell_part


@pytest.mark.asyncio
async def test_small_cells_that_share_a_node_of_vigieau_share_its_surroundings(tmp_path: Path, sim_clock: SimClock) -> None:
    """Two neighbours on a coast without any zone, the second two minutes after the first, each read again every five minutes: the node
    and the three around it are asked once an hour, not once per cell and per reading."""

    def no_zone(request: httpx.Request) -> httpx.Response:
        name = "zones_v2_lyon_latlon_commune.json" if "commune" in request.url.params else "zones_v2_lyon_latlon.json"
        return httpx.Response(200, content=(VIGIEAU / name).read_bytes())

    provider = Provider(answer=no_zone)
    service = make_service(tmp_path / "neighbours.db", vigieau=VigiEauCollector(http_client=provider.client()))
    for _ in range(11):
        for node in ((48.64, -2.04), (48.64, -2.05)):
            detail = await service.get_drought_zones(lat=node[0], lon=node[1], cell=APP_CELL)
            assert detail.status == "confirmed_none" and detail.cell_part is None
            sim_clock.advance(120)
        sim_clock.advance(61)
    assert provider.count == 2 + 3


@pytest.mark.asyncio
async def test_a_small_cell_that_cannot_be_read_says_no_restriction_only_on_the_ground(tmp_path: Path) -> None:
    for name, node, node_stands in (("nice", (43.7, 7.26), True), ("dinard", (48.64, -2.04), False)):

        def answer(request: httpx.Request, asked: tuple[str, ...] = tuple(coord_str(v) for v in node)) -> httpx.Response:
            params = request.url.params
            if (params["lat"], params["lon"]) != asked:
                return httpx.Response(500)
            file = "zones_v2_lyon_latlon_commune.json" if "commune" in params else "zones_v2_lyon_latlon.json"
            return httpx.Response(200, content=(VIGIEAU / file).read_bytes())

        service = make_service(tmp_path / f"small-{name}.db", vigieau=VigiEauCollector(http_client=Provider(answer=answer).client()))
        point = await service.build_point_response(lat=node[0], lon=node[1], cell=APP_CELL)
        assert (point.drought is not None and point.drought.status == "confirmed_none") if node_stands else point.drought is None


@pytest.mark.asyncio
async def test_a_small_cell_on_the_ground_of_monaco_borrows_no_french_zone(tmp_path: Path) -> None:
    def zone_around(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if (params["lat"], params["lon"]) != ("43.74", "7.42"):
            return httpx.Response(200, content=(VIGIEAU / "zones_v2_halluin_node_with_zone.json").read_bytes())
        return httpx.Response(200, content=(VIGIEAU / "zones_v2_lyon_latlon.json").read_bytes())

    service = make_service(tmp_path / "monaco.db", vigieau=VigiEauCollector(http_client=Provider(answer=zone_around).client()))
    assert service._on_uncovered_ground(43.74, 7.42)
    detail = await service.get_drought_zones(lat=43.74, lon=7.42, cell=APP_CELL)
    assert detail.max_level is None and detail.cell_part is None


@pytest.mark.asyncio
async def test_a_small_cell_inland_in_no_zone_asks_nothing_more(tmp_path: Path) -> None:
    provider = Provider(answer=_vigieau_at_dinard)
    service = make_service(tmp_path / "small-inland.db", vigieau=VigiEauCollector(http_client=provider.client()))
    detail = await service.get_drought_zones(lat=PARIS_NODE[0], lon=PARIS_NODE[1], cell=APP_CELL)
    assert detail.status == "confirmed_none" and detail.cell_part is None
    assert provider.count == 2  # the node, alone then with a commune


@pytest.mark.asyncio
async def test_a_cell_of_the_coast_without_any_zone_keeps_the_answer_of_its_node(tmp_path: Path, sim_clock: SimClock) -> None:
    def no_zone(request: httpx.Request) -> httpx.Response:
        name = "zones_v2_lyon_latlon_commune.json" if "commune" in request.url.params else "zones_v2_lyon_latlon.json"
        return httpx.Response(200, content=(VIGIEAU / name).read_bytes())

    provider = Provider(answer=no_zone)
    service = make_service(tmp_path / "none.db", vigieau=VigiEauCollector(http_client=provider.client()))
    detail = await service.get_drought_zones(lat=DINARD_NODE[0], lon=DINARD_NODE[1], cell=CELL)
    assert detail.status == "confirmed_none" and detail.cell_part is None
    assert provider.count == 2 + 3  # the node, alone then with a commune; three nodes at most, each asked once and kept
    for _ in range(11):  # 55 minutes of a page left open: the nodes in no zone are not asked every five minutes
        sim_clock.advance(301)
        await service.get_drought_zones(lat=DINARD_NODE[0], lon=DINARD_NODE[1], cell=CELL)
    assert provider.count == 5
    sim_clock.advance(301)  # past the hour, all is read again
    await service.get_drought_zones(lat=DINARD_NODE[0], lon=DINARD_NODE[1], cell=CELL)
    assert provider.count == 10


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_moment", ["empty after the node", "empty with the node", "failing"])
async def test_a_bad_moment_of_vigieau_does_not_hide_a_zone_for_an_hour(tmp_path: Path, sim_clock: SimClock, bad_moment: str) -> None:
    """The zone of Dinard is back in the answer five minutes after VigiEau gives it again, not when the hour of the node ends."""
    state = "well"

    def answer(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        node, zone = (params["lat"], params["lon"]), ("48.64", "-2.06")
        if state == "failing" and node == zone:
            return httpx.Response(500)
        if state == "well" and node == zone:
            return _vigieau_at_dinard(request)
        # Unwell, VigiEau answers 200 without a zone nor a date, with a commune too.
        confirms = "commune" in params and state != "empty with the node"
        name = "zones_v2_lyon_latlon_commune.json" if confirms else "zones_v2_lyon_latlon.json"
        return httpx.Response(200, content=(VIGIEAU / name).read_bytes())

    service = make_service(tmp_path / "bad.db", vigieau=VigiEauCollector(http_client=Provider(answer=answer).client()))

    async def read() -> tuple[str, Any]:
        detail = await service.get_drought_zones(lat=DINARD_NODE[0], lon=DINARD_NODE[1], cell=CELL)
        return detail.status, detail.max_level

    if bad_moment == "empty after the node":
        await service.get_drought_zones(lat=DINARD_NODE[0], lon=DINARD_NODE[1])  # the node alone, well before the bad moment
        sim_clock.advance(40 * 60)
        state = bad_moment
        await read()
    elif bad_moment == "empty with the node":
        state = bad_moment
        assert (await read())[0] == "unavailable"
    else:
        state = "no zone yet"
        assert (await read())[0] == "confirmed_none"
        sim_clock.advance(61 * 60)
        state = bad_moment
        with pytest.raises(CollectorUnavailableError):  # the old "no zone" of the ground does not vouch for a node in the water
            await read()
    state = "well"
    sim_clock.advance(301)
    assert await read() == ("available", "vigilance")


@pytest.mark.asyncio
async def test_a_part_of_the_cell_that_cannot_be_read_costs_a_node_on_the_ground_nothing(tmp_path: Path) -> None:
    """Only the node is read, the others fail: on the ground (Nice) its answer stands; in the water (Dinard) nothing is known."""
    for name, node, node_stands in (("nice", NICE_NODE, True), ("dinard", DINARD_NODE, False)):
        asked = tuple(coord_str(v) for v in snap_to_grid(node[0], node[1], 0.02))

        def answer(request: httpx.Request, asked: tuple[str, ...] = asked) -> httpx.Response:
            params = request.url.params
            if (params["lat"], params["lon"]) != asked:
                return httpx.Response(500)
            file = "zones_v2_lyon_latlon_commune.json" if "commune" in params else "zones_v2_lyon_latlon.json"
            return httpx.Response(200, content=(VIGIEAU / file).read_bytes())

        service = make_service(tmp_path / f"{name}.db", vigieau=VigiEauCollector(http_client=Provider(answer=answer).client()))
        point = await service.build_point_response(lat=node[0], lon=node[1], cell=CELL)
        if node_stands:
            assert point.drought is not None and point.drought.status == "confirmed_none"
        else:
            assert point.drought is None


@pytest.mark.parametrize("node", [(46.15, 6.05), (46.2, 6.2), (47.6, 7.6), (49.95, 4.4)])
def test_the_gap_between_two_simplified_borders_is_not_the_sea(world: World, node: tuple[float, float]) -> None:
    assert not world.aggregator._cell_reaches_the_sea(node[0], node[1], CELL)
    assert world.aggregator._cell_reaches_the_sea(DINARD_NODE[0], DINARD_NODE[1], CELL)


@pytest.mark.asyncio
async def test_a_node_inland_in_no_zone_asks_nothing_more(tmp_path: Path) -> None:
    """Inland, an answer without a zone is VigiEau's word for the node: the zone of a neighbour is not borrowed."""
    provider = Provider(answer=_vigieau_at_dinard)
    service = make_service(tmp_path / "inland.db", vigieau=VigiEauCollector(http_client=provider.client()))
    detail = await service.get_drought_zones(lat=PARIS_NODE[0], lon=PARIS_NODE[1], cell=CELL)
    assert detail.status == "confirmed_none" and detail.cell_part is None
    assert provider.count == 2  # the node, alone then with a commune


def test_halluin_over_http(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    provider = Provider(answer=_vigieau_at_halluin)
    monkeypatch.setattr(world.aggregator, "vigieau", VigiEauCollector(http_client=provider.client()))

    assert world.client.get(f"/v1/point?lat={HALLUIN_NODE[0]}&lon={HALLUIN_NODE[1]}").json()["drought"] is None
    point = world.client.get(f"/v1/point?lat={HALLUIN_NODE[0]}&lon={HALLUIN_NODE[1]}&cell={CELL}")
    assert point.status_code == 200
    drought = point.json()["drought"]
    assert drought["status"] == "available" and drought["max_level"] == "vigilance"
    assert drought["cell_part"] == {"lat": 50.78, "lon": 3.12, "country": "FR"}

    detail = world.client.get(f"/v1/drought?lat={HALLUIN_NODE[0]}&lon={HALLUIN_NODE[1]}&cell={CELL}")
    assert detail.status_code == 200 and detail.json()["status"] == "available"
    assert detail.json()["cell_part"] == {"lat": 50.78, "lon": 3.12, "country": "FR"}
    # A plain answer says nothing of a part.
    assert world.client.get(f"/v1/drought?lat={HALLUIN_NODE[0]}&lon={HALLUIN_NODE[1]}").json()["cell_part"] is None
    assert world.client.get(f"/v1/drought?lat={HALLUIN_NODE[0]}&lon={HALLUIN_NODE[1]}&cell=0.5").status_code == 422
    assert world.client.get(f"/v1/point?lat={HALLUIN_NODE[0]}&lon={HALLUIN_NODE[1]}&cell=0.5").status_code == 422
    # `cell` goes with a position: a commune is a place of its own.
    assert world.client.get(f"/v1/drought?commune=59279&cell={CELL}").status_code == 422

"""The drought of the French communes whose grid node is on the ground of a neighbour (ADR 0092, amendment of 2026-12-28).

VigiEau is simulated by the IGN's departments: every point of France is in a zone, a point abroad in none, and asked again with a
commune it says "no restriction" there, as it can (ADR 0092). "No restriction" is therefore always false here.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from shapely.geometry import Point, shape
from shapely.ops import unary_union
from shapely.prepared import prep

from app.collectors.grid import snap_to_grid
from app.collectors.vigieau import VigiEauCollector
from app.services.aggregator import AggregatorService
from app.services.catnat import default_catnat_index
from app.services.geoindex import DATA_DIR
from tests.helpers import Provider, make_service

VIGIEAU = Path(__file__).resolve().parent / "fixtures" / "vigieau"
CELL = 0.05
# The part of their cell that is in France holds no node of VigiEau's grid: the drought is not known, and is not said to be none.
NO_NODE_IN_FRANCE = {"Saulnes", "Biriatou", "Latour-de-Carol", "Biederthal"}


def _ground_of_france() -> Any:
    features = json.loads(gzip.decompress((DATA_DIR / "departments-fr.geojson.gz").read_bytes()))["features"]
    return prep(unary_union([shape(item["geometry"]) for item in features if item.get("geometry")]))


@pytest.mark.asyncio
async def test_a_commune_whose_node_is_abroad_gets_the_drought_of_france(tmp_path: Path) -> None:
    france = _ground_of_france()

    def vigieau(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        name = "zones_v2_lyon_latlon_commune.json" if "commune" in params else "zones_v2_halluin_node_without_zone.json"
        if france.contains(Point(float(params["lon"]), float(params["lat"]))):
            name = "zones_v2_halluin_node_with_zone.json"
        return httpx.Response(200, content=(VIGIEAU / name).read_bytes())

    service: AggregatorService = make_service(
        tmp_path / "border.db", vigieau=VigiEauCollector(http_client=Provider(answer=vigieau).client())
    )
    communes = [c for c in default_catnat_index().by_code.values() if c.territory == "FR"]
    nodes = {c.name: snap_to_grid(c.lat, c.lon, CELL) for c in communes}
    countries = service.vigilances.countries

    def is_abroad(node: tuple[float, float]) -> bool:
        """The node VigiEau is asked at is outside the departments, and the cell's is on the ground of a neighbour."""
        lat, lon = snap_to_grid(*node, service.vigieau.grid_step_deg)
        neighbours = [c for c in countries.countries_for_point(*node) if c != "FR"]
        on_their_ground = any(countries.distance_to_country_deg(c, *node) == 0.0 for c in neighbours)
        return on_their_ground and not france.contains(Point(lon, lat))

    abroad = {name: node for name, node in nodes.items() if is_abroad(node)}
    assert {"Halluin", "Saulnes", "Russange", "Villing", "Biederthal"} <= set(abroad) and len(abroad) > 40

    unknown = set()
    for name, node in abroad.items():
        status = await service.get_drought_safe(*node, CELL)
        if status is None:
            unknown.add(name)
            continue
        assert status.status == "available" and status.max_level == "vigilance", name
        assert status.cell_part is not None and status.cell_part.country == "FR", name
    assert unknown == NO_NODE_IN_FRANCE


def _nothing_in_force(request: httpx.Request) -> httpx.Response:
    """VigiEau where nothing is in force: "not known" for the point alone, "no restriction" with a commune of its department."""
    name = "zones_v2_lyon_latlon_commune.json" if "commune" in request.url.params else "zones_v2_lyon_latlon.json"
    return httpx.Response(200, content=(VIGIEAU / name).read_bytes())


@pytest.mark.asyncio
@pytest.mark.parametrize("node", [(43.8, 7.5), (43.75, 7.4), (46.25, 6.1)], ids=["Menton", "Cap-d'Ail", "Ferney-Voltaire"])
async def test_a_node_that_only_the_simplified_borders_put_abroad_keeps_its_no_restriction(tmp_path: Path, node: tuple[float, float]) -> None:
    """The IGN's departments, which are finer, hold the node VigiEau is asked at."""
    service = make_service(tmp_path / "node.db", vigieau=VigiEauCollector(http_client=Provider(answer=_nothing_in_force).client()))
    assert service._on_uncovered_ground(*node)
    status = await service.get_drought_safe(*node, CELL)
    assert status is not None and status.status == "confirmed_none" and status.cell_part is None


@pytest.mark.asyncio
async def test_a_small_cell_off_the_quays_of_monaco_borrows_no_french_zone(tmp_path: Path) -> None:
    """43.73, 7.42 is a few metres outside the borders of Monaco, and now within 2 km of France."""

    def zone_around(request: httpx.Request) -> httpx.Response:
        if (request.url.params["lat"], request.url.params["lon"]) in (("43.74", "7.4"), ("43.74", "7.38")):
            return httpx.Response(200, content=(VIGIEAU / "zones_v2_halluin_node_with_zone.json").read_bytes())
        return _nothing_in_force(request)

    service = make_service(tmp_path / "quay.db", vigieau=VigiEauCollector(http_client=Provider(answer=zone_around).client()))
    status = await service.get_drought_safe(43.73, 7.42, 0.01)
    assert status is not None and status.max_level is None and status.cell_part is None
    # The coast of Èze, a kilometre away, still borrows the zone behind it.
    eze = await service.get_drought_safe(43.72, 7.38, 0.01)
    assert eze is not None and eze.max_level == "vigilance" and eze.cell_part is not None and eze.cell_part.country == "FR"


@pytest.mark.asyncio
async def test_the_detail_says_the_same_and_a_position_without_cell_is_read_as_before(tmp_path: Path) -> None:
    empty = json.loads((VIGIEAU / "zones_v2_halluin_node_without_zone.json").read_text(encoding="utf-8"))
    service = make_service(tmp_path / "saulnes.db", vigieau=VigiEauCollector(http_client=Provider(payload=empty).client()))
    node = (49.55, 5.85)  # Saulnes: in Belgium, within 2 km of France
    assert service.is_in_vigieau_coverage(*node) and service._on_uncovered_ground(*node)
    assert await service.get_drought_safe(*node, CELL) is None
    assert (await service.get_drought_zones(lat=node[0], lon=node[1], cell=CELL)).status == "outside_coverage"
    alone = await service.get_drought_safe(*node)
    assert alone is not None and alone.cell_part is None

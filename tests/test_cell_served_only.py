"""``cell`` is one of the grids the API serves, and a 422 does not repeat what it refuses (ADR 0092, amended on 2026-12-20).

With ``cell`` a client says that ``lat``, ``lon`` is the node of its grid cell. Any width up to 0.1° was taken, so with
``cell=0.0001`` any position with four decimals was a "node" and went through the check. Only ``0.01`` and ``0.05`` are taken now,
on the three routes that read ``cell`` (``/v1/point``, ``/v1/avalanches``, ``/v1/drought``).

The clients, read in their code on 2026-12-20, keep working:

* the site sends ``cell=0.05`` with the node of the weather grid, and ``cell=0.01`` with the node of a kept place for its rain;
* the Android app sends ``cell=0.01`` with its node, ``-0.00`` included;
* the Home Assistant integration (five decimals) and Méridien (three decimals) send no ``cell``. A position without ``cell`` is taken
  as before; their positions are a change of their own.

A 422 says which parameter it refuses, not its value, since the value may be a position.
"""

from __future__ import annotations

import pytest

from tests.conftest import World

# A raw position (the centre of Chamonix) and the nodes the clients send in their tests.
RAW = ("45.92431", "6.86942")
NODE_005 = ("44.9", "6.65")  # Briançon's node of the 0.05° grid (tests/test_cell_of_a_grid_node.py)
NODE_001 = ("47.75", "-3.37")  # the app's node of the 0.01° grid (KeptPlace1KmTest.kt of vigie-web)
ROUTES = ("/v1/point", "/v1/avalanches", "/v1/drought")


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("cell", ["0.0001", "0.001", "0.02", "0.025", "0.1", "0.5", "0", "-0.05", "nan", "inf"])
def test_a_cell_the_api_does_not_serve_is_refused(world: World, route: str, cell: str) -> None:
    response = world.client.get(f"{route}?lat={NODE_005[0]}&lon={NODE_005[1]}&cell={cell}")
    assert response.status_code == 422
    assert "cell must be 0.01 or 0.05" in response.text


@pytest.mark.parametrize("route", ROUTES)
def test_a_raw_position_does_not_pass_as_the_node_of_a_tiny_cell(world: World, route: str) -> None:
    """The case of the review: a raw position with four decimals and ``cell=0.0001`` answered 200 on the public API (it was a node
    of that grid)."""
    response = world.client.get(f"{route}?lat=45.9243&lon=6.8694&cell=0.0001")
    assert response.status_code == 422
    assert "45.9243" not in response.text and "6.8694" not in response.text


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("cell", ["0.01", "0.05"])
def test_a_raw_position_with_a_served_cell_is_still_refused_without_being_repeated(
    world: World, route: str, cell: str
) -> None:
    response = world.client.get(f"{route}?lat={RAW[0]}&lon={RAW[1]}&cell={cell}")
    assert response.status_code == 422
    assert "never a raw position" in response.text
    assert RAW[0] not in response.text and RAW[1] not in response.text


def test_the_site_sends_the_node_of_its_cell_of_the_weather_grid(world: World) -> None:
    """``pointQuery`` and ``cellQuery`` of ``src/lib/server/vigie.ts``: the node, ``String(0.05)``, the same parameters."""
    common = "marine=false&device_type=web&compact=false&max_hazards=1&radius_km=1"
    assert world.client.get(f"/v1/point?lat={NODE_005[0]}&lon={NODE_005[1]}&{common}&cell=0.05").status_code == 200
    assert world.client.get(f"/v1/avalanches?lat={NODE_005[0]}&lon={NODE_005[1]}&cell=0.05").status_code == 200
    assert world.client.get(f"/v1/drought?lat={NODE_005[0]}&lon={NODE_005[1]}&cell=0.05").status_code != 422
    # The rain of a kept place: its node of the 0.01° grid (``RAIN_GRID_DEG``).
    assert world.client.get(f"/v1/point?lat={NODE_001[0]}&lon={NODE_001[1]}&{common}&cell=0.01").status_code == 200


@pytest.mark.parametrize("node", [NODE_001, ("47.74", "0.00"), ("47.74", "-0.00")])
def test_the_app_sends_the_node_of_its_cell_of_the_rain_grid(world: World, node: tuple[str, str]) -> None:
    """``VigieRepository.kt`` and ``SeaMap.kt`` of vigie-web: ``%.2f`` of the node, ``cell=0.01``, ``compact=false``."""
    assert world.client.get(f"/v1/point?lat={node[0]}&lon={node[1]}&cell=0.01&compact=false").status_code == 200


def test_the_same_cell_written_otherwise_is_the_same_cell(world: World) -> None:
    assert world.client.get(f"/v1/avalanches?lat={NODE_005[0]}&lon={NODE_005[1]}&cell=0.050").status_code == 200
    assert world.client.get(f"/v1/avalanches?lat={NODE_005[0]}&lon={NODE_005[1]}&cell=5e-2").status_code == 200


def test_the_home_assistant_integration_sends_no_cell_and_keeps_working(world: World) -> None:
    """``custom_components/vigie/api.py``: five decimals, ``compact=false``, ``device_type=generic``, no ``cell``."""
    query = f"lat={RAW[0]}&lon={RAW[1]}"
    assert world.client.get(f"/v1/point?{query}&compact=false&marine=true&device_type=generic").status_code == 200
    assert world.client.get(f"/v1/avalanches?{query}").status_code == 200


def test_meridien_sends_no_cell_and_keeps_working(world: World) -> None:
    """Méridien (``THIRD_PARTY.md`` of its repository): ``GET /v1/point?lat=…&lon=…&compact=false``, three decimals."""
    assert world.client.get("/v1/point?lat=45.924&lon=6.869&compact=false").status_code == 200


def test_a_refused_place_of_the_list_is_named_by_its_rank_not_repeated(world: World) -> None:
    # Four numbers: a third is an altitude on /v1/points (tests/test_points_elevation.py), a fourth is refused everywhere.
    for route in ("/v1/points", "/v1/rain/soon"):
        response = world.client.get(f"{route}?at=44.9,6.65&at={RAW[0]},{RAW[1]},1,0")
        assert response.status_code == 422
        assert "Place 2 (at=)" in response.text
        assert RAW[0] not in response.text and RAW[1] not in response.text


def test_the_422_of_a_parameter_says_which_one_not_its_value(world: World) -> None:
    response = world.client.get(f"/v1/point?lat={RAW[0]}&lon=186.86942")
    assert response.status_code == 422
    assert "186.86942" not in response.text and RAW[0] not in response.text
    assert [error["loc"] for error in response.json()["detail"]] == [["query", "lon"]]
    assert all("input" not in error for error in response.json()["detail"])


# The guards a review of the change measured as missing (mutants that survived): the node checked on each axis alone, the tolerance
# of a node, the value of a refused cell, and a cell worked out by a client.
REFUSED_CELL = "cell must be 0.01 or 0.05, the grids the API serves (ADR 0092)"


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("cell", ["0.0123457", "0.0987654", "0.0500001"])
def test_a_refused_cell_is_not_repeated(world: World, route: str, cell: str) -> None:
    response = world.client.get(f"{route}?lat={NODE_005[0]}&lon={NODE_005[1]}&cell={cell}")
    assert response.status_code == 422
    assert response.json()["detail"] == REFUSED_CELL
    assert cell not in response.text and cell[3:] not in response.text


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize(
    ("cell", "node", "raw"),
    [("0.05", NODE_005, RAW), ("0.01", NODE_001, ("47.75431", "-3.37218"))],
)
def test_a_node_on_one_axis_alone_is_not_a_node(
    world: World, route: str, cell: str, node: tuple[str, str], raw: tuple[str, str]
) -> None:
    """The latitude of a node with a raw longitude, and the other way round: each axis is checked."""
    for lat, lon in ((node[0], raw[1]), (raw[0], node[1])):
        response = world.client.get(f"{route}?lat={lat}&lon={lon}&cell={cell}")
        assert response.status_code == 422, (lat, lon)
        assert "never a raw position" in response.text
        assert raw[0] not in response.text and raw[1] not in response.text


@pytest.mark.parametrize("cell", ["0.05", "0.01"])
@pytest.mark.parametrize("offset", ["0004", "000005", "0000001"])
def test_a_position_a_little_off_a_node_is_not_a_node(world: World, cell: str, offset: str) -> None:
    """44.9004 is 44 m from a node: four decimals near a node are still a position (the tolerance is a float's, 1e-9 degree)."""
    for lat, lon in ((f"44.9{offset}", "6.65"), ("44.9", f"6.65{offset}")):
        response = world.client.get(f"/v1/avalanches?lat={lat}&lon={lon}&cell={cell}")
        assert response.status_code == 422, (lat, lon, cell)


@pytest.mark.parametrize(("lat", "lon"), [("44.650000000000006", "6.65"), ("44.9", "6.6500000000001"), ("44.900000000001", "-0.0")])
def test_a_node_written_with_a_float_s_noise_is_a_node(world: World, lat: str, lon: str) -> None:
    assert world.client.get(f"/v1/avalanches?lat={lat}&lon={lon}&cell=0.05").status_code == 200


@pytest.mark.parametrize(("cell", "served"), [("0.05000000000000001", 0.05), ("0.010000000000000002", 0.01), ("0.049999999999999996", 0.05)])
def test_a_cell_worked_out_by_a_client_is_the_cell_it_means(world: World, cell: str, served: float) -> None:
    """``0.1 / 2`` and the like: a rounding error is not refused, and the answer (``query.cell``) gives the API's own width."""
    node = NODE_005 if served == 0.05 else NODE_001
    response = world.client.get(f"/v1/avalanches?lat={node[0]}&lon={node[1]}&cell={cell}")
    assert response.status_code == 200
    assert response.json()["query"]["cell"] == served
    assert world.client.get(f"/v1/point?lat={node[0]}&lon={node[1]}&cell={cell}&compact=false").status_code == 200
    drought = world.client.get(f"/v1/drought?lat={node[0]}&lon={node[1]}&cell={cell}")
    assert drought.status_code == 200
    assert drought.json()["query"]["cell"] == served


@pytest.mark.parametrize("cell", ["0.050000000025", "0.049999999975", "0.010000000005"])
def test_a_cell_within_the_tolerance_is_taken(world: World, cell: str) -> None:
    """Half the relative tolerance (``5e-10``) off is still the served width: a tolerance tighter than ``1e-9`` would refuse it."""
    response = world.client.get(f"/v1/avalanches?lat={NODE_005[0]}&lon={NODE_005[1]}&cell={cell}")
    assert response.status_code == 200


@pytest.mark.parametrize("cell", ["0.0500000001", "0.0500001", "0.04999", "0.0100001", "0.0099999", "0.050001"])
def test_a_cell_off_by_more_than_a_rounding_error_is_refused(world: World, cell: str) -> None:
    response = world.client.get(f"/v1/avalanches?lat={NODE_005[0]}&lon={NODE_005[1]}&cell={cell}")
    assert response.status_code == 422
    assert response.json()["detail"] == REFUSED_CELL

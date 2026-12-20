"""A VigiEau answer read in part is never "no restriction", and a commune of another department never confirms a point.

Two ways the API could say ``confirmed_none`` (``restrictions_in_force: false``) for a point where nothing is known:

1. **An answer that leaves water types out.** VigiEau answers for three water types (``AEP`` drinking water, ``SUP`` surface water,
   ``SOU`` groundwater). An answer that says ``confirmed_none`` for drinking water only says nothing of the two others. VigiEau says
   ``available`` for a type only when it has a zone of that type at the point (``buildZoneTypeAvailability`` of
   ``apps/backend/src/zones/zone-publication-reader.ts`` in ``MTES-MCT/vigieau``, read on 2026-12-18): ``available`` with no zone is
   an answer read in part too. "No restriction" needs ``confirmed_none`` for the three types.
2. **A commune of the department of the grid node, not of the point.** The point is snapped to a 0.02° grid. The town hall of
   Le Kremlin-Bicêtre (48.812, 2.357) is in the Val-de-Marne (94), and its grid node (48.82, 2.36) is in Paris (75), 290 m from the
   border by the IGN's departments (the node of Ivry-sur-Seine, used here until they were bundled, is in the 94 too, as VigiEau's
   recorded answer for it says): the commune found for the node is
   ``75056``, and VigiEau takes the department from the commune code. A point is asked again only with a commune of its own department,
   and an answer confirmed for one department is never served to a point of another one from the same cell.

The answers are the recorded ones of ``tests/fixtures/vigieau/`` (README there); where a test needs an answer VigiEau did not give on
the day, it is a recorded answer with water types taken out or statuses changed, and the test says so. No test reaches the network.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest

from app.collectors.grid import snap_to_grid
from app.collectors.vigieau import VigiEauCollector, commune_of_point, parse_zones_v2_payload, to_point_status
from app.services.forest_fire import department_of
from tests.helpers import Provider, make_service

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "vigieau"

LYON = (45.76, 4.84)
TOULOUSE = (43.60, 1.44)
IVRY = (48.812, 2.388)  # Ivry-sur-Seine, Val-de-Marne (94)
IVRY_NODE = (48.82, 2.38)  # the grid node of its cell, in the 94 too (100 m from Paris)
KREMLIN = (48.812, 2.357)  # the town hall of Le Kremlin-Bicêtre, Val-de-Marne (94)
KREMLIN_NODE = (48.82, 2.36)  # the grid node of its cell, in Paris (75)


def _fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _by_commune(with_commune: Any, without_commune: Any) -> Callable[[httpx.Request], httpx.Response]:
    """VigiEau as recorded: one answer when the request names a commune, another when it does not."""

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=with_commune if "commune" in request.url.params else without_commune)

    return answer


def _lyon_confirmed_none_with(**statuses: str) -> dict[str, Any]:
    """The recorded ``confirmed_none`` answer of Lyon (with its commune), with the given water types set to another status."""
    payload = copy.deepcopy(_fixture("zones_v2_lyon_latlon_commune.json"))
    for water_type, status in statuses.items():
        payload["availability"][water_type]["status"] = status
    return payload


def _drinking_water_only() -> dict[str, Any]:
    """The recorded ``confirmed_none`` answer of Lyon with ``SUP`` and ``SOU`` taken out: an answer cut short."""
    payload = copy.deepcopy(_fixture("zones_v2_lyon_latlon_commune.json"))
    payload["availability"] = {"AEP": payload["availability"]["AEP"]}
    return payload


# --- 1. an answer read in part ------------------------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_second_answer_for_drinking_water_only_is_not_no_restriction(tmp_path: Path) -> None:
    """The case of the review: unavailable for the point, then ``confirmed_none`` for ``AEP`` alone with the commune."""
    provider = Provider(answer=_by_commune(_drinking_water_only(), _fixture("zones_v2_lyon_latlon.json")))
    service = make_service(tmp_path / "cut.db", vigieau=VigiEauCollector(http_client=provider.client()))

    point = await service.build_point_response(lat=LYON[0], lon=LYON[1])

    assert provider.count == 2
    assert point.drought is not None
    assert point.drought.status == "unavailable"
    assert point.drought.restrictions_in_force is None
    assert point.drought.availability["AEP"].status == "confirmed_none"
    # The types the answer left out are listed as not known, so that a client that tells the types one by one never says "none" for them
    assert point.drought.availability["SUP"].status == "unavailable"
    assert point.drought.availability["SOU"].status == "unavailable"
    assert point.drought.availability["SUP"].as_of is None


@pytest.mark.asyncio
async def test_a_first_answer_for_drinking_water_only_is_not_no_restriction(tmp_path: Path) -> None:
    """Dated, so not asked again: the answer as it is must still not read as "no restriction", in ``/v1/point`` and in ``/v1/drought``."""
    provider = Provider(payload=_drinking_water_only())
    service = make_service(tmp_path / "cut-first.db", vigieau=VigiEauCollector(http_client=provider.client()))

    point = await service.build_point_response(lat=LYON[0], lon=LYON[1])
    drought = await service.get_drought_zones(lat=LYON[0], lon=LYON[1])

    assert provider.count == 1
    assert point.drought is not None
    assert point.drought.status == "unavailable"
    assert point.drought.restrictions_in_force is None
    assert drought.status == "unavailable"
    assert drought.restrictions_in_force is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "statuses",
    [
        {"AEP": "available", "SOU": "unavailable"},  # the mix of the review: available, confirmed_none and unavailable, no zone
        {"AEP": "available"},  # available with no zone of its type, and confirmed_none for the two others
    ],
    ids=["available-confirmed_none-unavailable", "available-confirmed_none"],
)
async def test_available_with_no_zone_is_not_no_restriction(tmp_path: Path, statuses: dict[str, str]) -> None:
    provider = Provider(payload=_lyon_confirmed_none_with(**statuses))
    service = make_service(tmp_path / "mix.db", vigieau=VigiEauCollector(http_client=provider.client()))

    point = await service.build_point_response(lat=LYON[0], lon=LYON[1])

    assert point.drought is not None
    assert point.drought.zones == []
    assert point.drought.status == "unavailable"
    assert point.drought.restrictions_in_force is None


def test_the_three_types_confirmed_none_is_still_no_restriction() -> None:
    parsed = parse_zones_v2_payload(_fixture("zones_v2_lyon_latlon_commune.json"))
    assert parsed.status == "confirmed_none"
    assert to_point_status(parsed).restrictions_in_force is False


def test_a_zone_still_makes_the_answer_available_whatever_the_types_left_out() -> None:
    """A zone is VigiEau's word that something is in force: the level of its zones is read, the types it does not list are unknown."""
    payload = copy.deepcopy(_fixture("zones_v2_paris.json"))
    payload["availability"] = {"SUP": payload["availability"]["SUP"]}
    parsed = parse_zones_v2_payload(payload)
    assert parsed.status == "available"
    assert len(parsed.zones) == 3
    assert parsed.availability["SUP"].status == "available"
    assert set(parsed.availability) == {"SUP"}, "a type with a zone is not listed as unknown"


def test_an_answer_with_no_availability_at_all_lists_none() -> None:
    """Nothing is listed when VigiEau says nothing of the availability: the answer is ``unavailable`` and its map stays empty."""
    parsed = parse_zones_v2_payload({"zones": []})
    assert parsed.status == "unavailable"
    assert parsed.availability == {}


# --- 2. a commune of another department ---------------------------------------------------------------------------------------------


def test_the_grid_node_of_le_kremlin_bicetre_is_in_another_department() -> None:
    """What the tests below rest on, read from the bundled shapes and the commune table."""
    assert department_of(*KREMLIN) == "94"
    assert snap_to_grid(*KREMLIN, 0.02) == KREMLIN_NODE
    assert department_of(*KREMLIN_NODE) == "75"
    assert commune_of_point(*KREMLIN_NODE) == "75056"


def _no_zone_then_confirmed_with_commune() -> Provider:
    """The recorded answers of Lyon stand in for a cell with no zone: ``unavailable`` for the point, ``confirmed_none`` with a commune."""
    return Provider(answer=_by_commune(_fixture("zones_v2_lyon_latlon_commune.json"), _fixture("zones_v2_lyon_latlon.json")))


@pytest.mark.asyncio
async def test_a_point_is_not_asked_again_with_a_commune_of_another_department(tmp_path: Path) -> None:
    provider = _no_zone_then_confirmed_with_commune()
    service = make_service(tmp_path / "kremlin.db", vigieau=VigiEauCollector(http_client=provider.client()))

    point = await service.build_point_response(lat=KREMLIN[0], lon=KREMLIN[1])

    assert point.drought is not None
    assert point.drought.status == "unavailable"
    assert point.drought.restrictions_in_force is None
    assert provider.count == 1, "no second request with 75056 for a point of the 94"
    assert provider.query(0) == {"lat": "48.82", "lon": "2.36"}
    assert provider.with_param("commune") == []


@pytest.mark.asyncio
async def test_a_confirmation_for_the_node_department_is_not_served_to_a_point_of_another_one(tmp_path: Path) -> None:
    provider = _no_zone_then_confirmed_with_commune()
    service = make_service(tmp_path / "paris-then-kremlin.db", vigieau=VigiEauCollector(http_client=provider.client()))

    paris = await service.build_point_response(lat=KREMLIN_NODE[0], lon=KREMLIN_NODE[1])
    kremlin = await service.build_point_response(lat=KREMLIN[0], lon=KREMLIN[1])

    assert paris.drought is not None and paris.drought.status == "confirmed_none"
    assert provider.query(1) == {"lat": "48.82", "lon": "2.36", "commune": "75056"}
    assert kremlin.drought is not None
    assert kremlin.drought.status == "unavailable"
    assert kremlin.drought.restrictions_in_force is None


@pytest.mark.asyncio
async def test_an_unknown_for_a_point_of_another_department_does_not_hold_back_the_node_department(tmp_path: Path) -> None:
    provider = _no_zone_then_confirmed_with_commune()
    service = make_service(tmp_path / "kremlin-then-paris.db", vigieau=VigiEauCollector(http_client=provider.client()))

    kremlin = await service.build_point_response(lat=KREMLIN[0], lon=KREMLIN[1])
    paris = await service.build_point_response(lat=KREMLIN_NODE[0], lon=KREMLIN_NODE[1])

    assert kremlin.drought is not None and kremlin.drought.status == "unavailable"
    assert paris.drought is not None and paris.drought.status == "confirmed_none"
    assert [request.url.params.get("commune") for request in provider.requests] == [None, None, "75056"]


# --- the recorded answers of 2026-12-18, replayed ------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_toulouse_replayed_stays_unavailable_with_its_types_told_one_by_one(tmp_path: Path) -> None:
    """Recorded at 16:55 UTC: no zone for the point; with ``31555``, ``confirmed_none`` for AEP and SUP and ``unavailable`` for SOU."""
    provider = Provider(answer=_by_commune(_fixture("zones_v2_toulouse_latlon_commune.json"), _fixture("zones_v2_lyon_latlon.json")))
    service = make_service(tmp_path / "toulouse.db", vigieau=VigiEauCollector(http_client=provider.client()))

    point = await service.build_point_response(lat=TOULOUSE[0], lon=TOULOUSE[1])

    assert provider.query(1) == {"lat": "43.6", "lon": "1.44", "commune": "31555"}
    assert point.drought is not None
    assert point.drought.status == "unavailable"
    assert point.drought.restrictions_in_force is None
    assert {wt: entry.status for wt, entry in point.drought.availability.items()} == {
        "AEP": "confirmed_none",
        "SUP": "confirmed_none",
        "SOU": "unavailable",
    }
    assert point.drought.availability["SOU"].as_of == "2026-08-20T09:43:35.465Z"


@pytest.mark.asyncio
async def test_lyon_replayed_still_reads_confirmed_none(tmp_path: Path) -> None:
    provider = _no_zone_then_confirmed_with_commune()
    service = make_service(tmp_path / "lyon.db", vigieau=VigiEauCollector(http_client=provider.client()))

    point = await service.build_point_response(lat=LYON[0], lon=LYON[1])

    assert provider.query(1) == {"lat": "45.76", "lon": "4.84", "commune": "69123"}
    assert point.drought is not None
    assert point.drought.status == "confirmed_none"
    assert point.drought.restrictions_in_force is False


@pytest.mark.asyncio
@pytest.mark.parametrize("where", [IVRY, IVRY_NODE], ids=["ivry", "node"])
async def test_ivry_replayed_reads_the_zones_of_the_94(tmp_path: Path, where: tuple[float, float]) -> None:
    """Recorded at 16:55 UTC for the node of the cell: three ``vigilance`` zones of the 94, so nothing to ask again."""
    provider = Provider(payload=_fixture("zones_v2_ivry_cell.json"))
    service = make_service(tmp_path / "ivry-cell.db", vigieau=VigiEauCollector(http_client=provider.client()))

    point = await service.build_point_response(lat=where[0], lon=where[1])

    assert provider.count == 1
    assert point.drought is not None
    assert point.drought.status == "available"
    assert point.drought.department == "94"
    assert point.drought.max_level == "vigilance"
    assert point.drought.restrictions_in_force is False
    assert {entry.status for entry in point.drought.availability.values()} == {"available"}

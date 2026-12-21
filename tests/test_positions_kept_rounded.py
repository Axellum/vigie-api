"""What leaves the API or stays in it is kept to 0.01°, about 1 km (ADR 0102): the position Géorisques is given, the zones and the
watched points written down. Each route is sent a point finer than that, and what goes out or is kept is read back. The answers are
still worked out at the position asked. A town of the coast whose node is at sea is answered at the first node around it that has a
report, from Géorisques' answers recorded at Étretat on 2026-12-20 (``tests/fixtures/georisques``)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from app.collectors.georisques import GeorisquesCollector
from app.kept_position import kept_degree
from app.services.place_risks import NEIGHBOUR_NOTE, NOTE, query_place_risks
from tests.conftest import World
from tests.helpers import Provider

FIXTURES = Path(__file__).parent / "fixtures" / "georisques"
# Public places, never a person's: the town hall of Nîmes, the summit of the Etna and the centre of Étretat, given to the metre.
NIMES = (43.836712, 4.360148)
ETNA = (37.751005, 14.993989)
ETRETAT = (49.7066, 0.205)
# The nodes of the cell of 0.01° of Étretat's town hall, in the order they are tried: the node, north, east, south, west, then the corners.
ETRETAT_EAST_CELL = ["0.2100,49.7100", "0.2100,49.7200", "0.2200,49.7100", "0.2100,49.7000", "0.2000,49.7100"] + [
    "0.2200,49.7200",
    "0.2200,49.7000",
    "0.2000,49.7000",
    "0.2000,49.7200",
]


def _load(name: str) -> object:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _georisques() -> Provider:
    def answer(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        files = {
            "resultats_rapport_risque": "rapport_nimes.json",
            "rga": "rga_nimes.json",
            "radon": "radon_30189.json",
            "zonage_sismique": "zonage_sismique_30189.json",
            "installations_classees": "icpe_nimes_5km.json",
        }
        return httpx.Response(200, json=_load(files[name]))

    return Provider(answer=answer)


def _etretat(reports: dict[str, str]) -> Provider:
    """Géorisques as recorded at Étretat: the report named for its position, else the 404 of the sea."""

    def answer(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        if name == "resultats_rapport_risque":
            report = reports.get(request.url.params["latlon"])
            if report is None:
                return httpx.Response(404, json=_load("rapport_etretat_sea_404.json")["body"])  # type: ignore[index]
            return httpx.Response(200, json=_load(report))
        files = {
            "rga": "rga_etretat.json",
            "radon": "radon_76254.json",
            "zonage_sismique": "zonage_sismique_76254.json",
            "installations_classees": "icpe_etretat_5km.json",
        }
        return httpx.Response(200, json=_load(files[name]))

    return Provider(answer=answer)


def _reports_asked(provider: Provider) -> list[str]:
    return [r.url.params["latlon"] for r in provider.requests if r.url.path.endswith("/resultats_rapport_risque")]


def _positions_sent(provider: Provider) -> set[str]:
    return {request.url.params["latlon"] for request in provider.requests if "latlon" in request.url.params}


def test_a_degree_is_kept_to_two_decimals_and_never_written_minus_zero() -> None:
    assert kept_degree(43.836712) == 43.84 and kept_degree(-1.444781) == -1.44
    assert repr(kept_degree(-0.004)) == "0.0"


@pytest.mark.asyncio
async def test_georisques_is_given_the_position_to_a_kilometre_by_default() -> None:
    provider = _georisques()
    answer = await query_place_risks(GeorisquesCollector(http_client=provider.client()), lat=NIMES[0], lon=NIMES[1])
    assert answer.status == "available" and answer.precision == "km"
    assert _positions_sent(provider) == {"4.3600,43.8400"}  # the report, the clays and the classified installations alike
    assert answer.report_url is not None and "lat=43.8400" in answer.report_url and "lon=4.3600" in answer.report_url
    assert (answer.lat, answer.lon) == NIMES  # the answer still names the position asked
    assert answer.note == NOTE  # its own node had a report: no word of a neighbour


@pytest.mark.asyncio
async def test_georisques_is_given_the_address_only_when_it_is_asked_for() -> None:
    provider = _georisques()
    collector = GeorisquesCollector(http_client=provider.client())
    answer = await query_place_risks(collector, lat=NIMES[0], lon=NIMES[1], precision="address")
    assert answer.precision == "address" and _positions_sent(provider) == {"4.3601,43.8367"}


@pytest.mark.asyncio
async def test_two_places_of_the_same_kilometre_are_one_reading() -> None:
    provider = _georisques()
    collector = GeorisquesCollector(http_client=provider.client())
    await query_place_risks(collector, lat=NIMES[0], lon=NIMES[1])
    before = len(provider.requests)
    await query_place_risks(collector, lat=NIMES[0] + 0.003, lon=NIMES[1] - 0.003)
    assert len(provider.requests) == before


@pytest.mark.asyncio
async def test_the_same_place_asked_in_km_then_at_the_address_is_two_readings_and_the_other_way_round() -> None:
    provider = _georisques()
    collector = GeorisquesCollector(http_client=provider.client())
    km = await query_place_risks(collector, lat=NIMES[0], lon=NIMES[1])
    address = await query_place_risks(collector, lat=NIMES[0], lon=NIMES[1], precision="address")
    assert km.report_url is not None and "lat=43.8400" in km.report_url
    assert address.report_url is not None and "lat=43.8367" in address.report_url and "lon=4.3601" in address.report_url
    provider = _georisques()
    collector = GeorisquesCollector(http_client=provider.client())
    address = await query_place_risks(collector, lat=NIMES[0], lon=NIMES[1], precision="address")
    km = await query_place_risks(collector, lat=NIMES[0], lon=NIMES[1])
    assert address.report_url is not None and "lat=43.8367" in address.report_url
    assert km.report_url is not None and "lat=43.8400" in km.report_url and "lon=4.3600" in km.report_url
    assert _reports_asked(provider) == ["4.3601,43.8367", "4.3600,43.8400"]


@pytest.mark.asyncio
async def test_a_town_of_the_coast_whose_node_is_at_sea_is_answered_at_the_first_node_around_it_that_has_a_report() -> None:
    # Recorded: the node of the centre of Étretat (49.71, 0.20) and the one to its north are at sea; the one to its east is the town.
    provider = _etretat({"0.2100,49.7100": "rapport_etretat.json"})
    answer = await query_place_risks(GeorisquesCollector(http_client=provider.client()), lat=ETRETAT[0], lon=ETRETAT[1])
    assert _reports_asked(provider) == ["0.2000,49.7100", "0.2000,49.7200", "0.2100,49.7100"]
    assert answer.status == "available" and answer.precision == "km"
    assert answer.commune is not None and (answer.commune.name, answer.commune.insee) == ("Étretat", "76254")
    assert answer.queried is not None and (answer.queried.lat, answer.queried.lon) == (49.71, 0.21)
    assert answer.report_url is not None and "lat=49.7100" in answer.report_url and "lon=0.2100" in answer.report_url
    assert _positions_sent(provider) <= {"0.2000,49.7100", "0.2000,49.7200", "0.2100,49.7100"}
    assert (answer.lat, answer.lon) == ETRETAT
    # The note says the report is that of a neighbouring point, which may be in another commune.
    assert answer.note == NOTE + NEIGHBOUR_NOTE and "about 1 km away" in answer.note


@pytest.mark.asyncio
async def test_a_cell_of_the_coast_visited_again_asks_georisques_nothing() -> None:
    # Its 404 of the sea are kept like its reports: a second visit of the same cell, from another point of it, asks nothing.
    for reports, status in (({"0.2100,49.7100": "rapport_etretat.json"}, "available"), ({}, "outside_coverage")):
        provider = _etretat(reports)
        collector = GeorisquesCollector(http_client=provider.client())
        first = await query_place_risks(collector, lat=ETRETAT[0], lon=ETRETAT[1])
        asked = len(provider.requests)
        again = await query_place_risks(collector, lat=49.7051, lon=0.2049)
        assert (first.status, again.status) == (status, status)
        assert asked > 0 and len(provider.requests) == asked
        assert again.queried == first.queried and again.note == first.note


@pytest.mark.asyncio
async def test_the_nodes_around_are_tried_in_the_same_order_wherever_the_position_lies_in_its_cell() -> None:
    # Two corners of the same cell, all of it at sea for Géorisques: the nine requests are the same, in the same order.
    asked = []
    for lat, lon in ((49.7051, 0.2051), (49.7149, 0.2149)):
        provider = _etretat({})
        answer = await query_place_risks(GeorisquesCollector(http_client=provider.client()), lat=lat, lon=lon)
        assert answer.status == "outside_coverage"
        assert answer.queried is not None and (answer.queried.lat, answer.queried.lon) == (49.71, 0.21)
        asked.append(_reports_asked(provider))
    assert asked == [ETRETAT_EAST_CELL, ETRETAT_EAST_CELL]
    # At the address, only the position is asked.
    provider = _etretat({})
    answer = await query_place_risks(GeorisquesCollector(http_client=provider.client()), lat=ETRETAT[0], lon=ETRETAT[1], precision="address")
    assert answer.status == "outside_coverage" and _reports_asked(provider) == ["0.2050,49.7066"]


def test_the_route_gives_georisques_the_kilometre_by_default_and_the_address_when_asked(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.main import aggregator

    provider = _georisques()
    monkeypatch.setattr(aggregator, "georisques", GeorisquesCollector(http_client=provider.client()))
    km = world.client.get("/v1/risks/place", params={"lat": NIMES[0], "lon": NIMES[1]})
    assert km.status_code == 200 and km.json()["precision"] == "km" and km.json()["queried"] == {"lat": 43.84, "lon": 4.36}
    assert _positions_sent(provider) == {"4.3600,43.8400"}
    address = world.client.get("/v1/risks/place", params={"lat": NIMES[0], "lon": NIMES[1], "precision": "address"})
    assert address.json()["precision"] == "address" and address.json()["queried"] == {"lat": 43.8367, "lon": 4.3601}
    assert _positions_sent(provider) == {"4.3600,43.8400", "4.3601,43.8367"}


def test_the_route_says_which_precision_served_and_refuses_another(world: World) -> None:
    barcelona = world.client.get("/v1/risks/place", params={"lat": 41.385064, "lon": 2.173404})  # outside: Géorisques is not asked
    assert barcelona.status_code == 200 and barcelona.json()["precision"] == "km"
    asked = world.client.get("/v1/risks/place", params={"lat": 41.385064, "lon": 2.173404, "precision": "address"})
    assert asked.json()["precision"] == "address"
    assert world.client.get("/v1/risks/place", params={"lat": 41.385064, "lon": 2.173404, "precision": "street"}).status_code == 422


def test_a_zone_is_written_down_to_a_kilometre(world: World) -> None:
    zone = {"id": "z_kept", "name": "Nîmes", "lat": NIMES[0], "lon": NIMES[1], "utc_offset_s": 3600, "alert_radius_km": 50.0}
    created = world.client.post("/v1/zones", json=zone)
    assert created.status_code == 200 and (created.json()["lat"], created.json()["lon"]) == (43.84, 4.36)
    [kept] = [z for z in world.client.get("/v1/zones").json() if z["id"] == "z_kept"]
    assert (kept["lat"], kept["lon"]) == (43.84, 4.36)


def test_a_watched_point_is_written_down_to_a_kilometre(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_ENABLE_WATCHED_POINTS_WRITE", "1")
    body = {"id": "etna", "name": "Etna", "kind": "volcano", "lat": ETNA[0], "lon": ETNA[1], "radius_km": 30.0}
    created = world.client.post("/v1/watched-points", json=body)
    assert created.status_code == 200 and (created.json()["lat"], created.json()["lon"]) == (37.75, 14.99)
    [kept] = [p for p in world.client.get("/v1/watched-points").json() if p["id"] == "etna"]
    assert (kept["lat"], kept["lon"]) == (37.75, 14.99)

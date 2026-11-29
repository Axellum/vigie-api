"""The known risks of a place (``GET /v1/risks/place``, ADR 0057): Géorisques' report, clays, radon, seismic zone and classified installations,
read from answers recorded on 2026-11-29 (``tests/fixtures/georisques``: Nîmes, and Feyzin for its Seveso sites)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from app.collectors.georisques import GeorisquesCollector, parse_report, parse_sites, parse_status, report_url
from app.services.place_risks import query_place_risks
from tests.helpers import Provider

FIXTURES = Path(__file__).parent / "fixtures" / "georisques"
NIMES = (43.8367, 4.3601)
FEYZIN = (45.672, 4.858)


def _load(name: str) -> object:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _georisques(sites: str = "icpe_nimes_5km.json", report: str | None = "rapport_nimes.json", fail: bool = False) -> Provider:
    """Géorisques' API v1 as recorded: the answer by the end of the path."""

    def answer(request: httpx.Request) -> httpx.Response:
        if fail:
            return httpx.Response(503, text="Service Unavailable")
        name = request.url.path.rsplit("/", 1)[-1]
        if name == "resultats_rapport_risque":
            if report is None:
                return httpx.Response(404, json=_load("rapport_barcelona_404.json")["body"])  # type: ignore[index]
            return httpx.Response(200, json=_load(report))
        files = {"rga": "rga_nimes.json", "radon": "radon_30189.json", "zonage_sismique": "zonage_sismique_30189.json", "installations_classees": sites}
        return httpx.Response(200, json=_load(files[name]))

    return Provider(answer=answer)


def test_a_status_is_read_with_its_level_and_kept_as_written() -> None:
    assert parse_status("Risque Existant - faible") == parse_status("Risque Existant - faible")
    status = parse_status("Risque Existant - important")
    assert (status.status, status.level, status.text) == ("existing", "high", "Risque Existant - important")
    assert parse_status("Risque Inconnu").status == "unknown" and parse_status("Risque Inconnu").level is None
    assert parse_status("Risque non Concerne").status == "not_concerned"
    assert parse_status("Risque non Connu").status == "not_known"  # read at Biarritz, kept apart from « Risque Inconnu »
    assert parse_status(None).status == "absent"
    odd = parse_status("Risque à l'étude")
    assert odd.status == "other" and odd.text == "Risque à l'étude"


def test_the_report_gives_the_commune_and_the_risks_but_not_the_address() -> None:
    name, insee, natural, technological = parse_report(_load("rapport_nimes.json"))
    assert (name, insee) == ("Nîmes", "30189")
    assert len(natural) == 12 and len(technological) == 6
    by_id = {r.key: r for r in natural + technological}
    clay = by_id["clay_shrink_swell"]
    assert (clay.at_place.status, clay.at_place.level, clay.in_commune.level) == ("existing", "moderate", "high")
    assert by_id["flood"].at_place.status == "existing" and by_id["ground_movement"].at_place.status == "unknown"
    assert by_id["avalanche"].present is False and by_id["avalanche"].at_place.status == "absent"
    assert by_id["industrial_sites"].in_commune.status == "concerned" and by_id["industrial_sites"].at_place.status == "not_concerned"


def test_the_seveso_sites_are_counted_and_the_nearest_found() -> None:
    total, sites = parse_sites(_load("icpe_feyzin_5km.json"))
    assert total == 207 and len(sites) == 207
    assert sum(1 for s in sites if s.seveso == "high") == 10 and sum(1 for s in sites if s.seveso == "low") == 4


def test_the_link_to_the_report_names_the_commune_and_the_position_only() -> None:
    url = report_url("Nîmes", "30189", *NIMES)
    assert url is not None and "codeInsee=30189" in url and "lat=43.8367" in url and "adresse=" not in url
    assert report_url(None, None, *NIMES) is None


@pytest.mark.asyncio
async def test_the_answer_of_a_place_in_france() -> None:
    provider = _georisques()
    answer = await query_place_risks(GeorisquesCollector(http_client=provider.client()), lat=NIMES[0], lon=NIMES[1])
    assert answer.status == "available" and answer.commune is not None and answer.commune.insee == "30189"
    assert answer.seismic_zone is not None and answer.seismic_zone.zone == 2
    assert answer.radon_class == 1 and answer.clay is not None and answer.clay.code == 2
    assert answer.industrial_sites is not None and answer.industrial_sites.total == 92
    assert answer.industrial_sites.seveso_high == 0 and answer.industrial_sites.nearest_seveso is None
    assert "Géorisques" in answer.attribution and "Licence Ouverte 2.0" in answer.attribution
    text = answer.model_dump_json()
    assert "Trésorerie" not in text  # the street address of the report is never given
    assert {request.url.host for request in provider.requests} == {"www.georisques.gouv.fr"}
    assert len(provider.requests) == 5


@pytest.mark.asyncio
async def test_a_place_is_read_once_a_week() -> None:
    provider = _georisques()
    collector = GeorisquesCollector(http_client=provider.client())
    await query_place_risks(collector, lat=NIMES[0], lon=NIMES[1])
    await query_place_risks(collector, lat=NIMES[0] + 0.00001, lon=NIMES[1])  # the same place to 10 m
    assert len(provider.requests) == 5


@pytest.mark.asyncio
async def test_the_nearest_seveso_site() -> None:
    provider = _georisques(sites="icpe_feyzin_5km.json")
    answer = await query_place_risks(GeorisquesCollector(http_client=provider.client()), lat=FEYZIN[0], lon=FEYZIN[1])
    sites = answer.industrial_sites
    assert sites is not None and (sites.seveso_high, sites.seveso_low) == (10, 4)
    assert sites.nearest_seveso is not None and sites.nearest_seveso.distance_km < 5
    assert "industrial_sites.nearest_seveso" in answer.derived


@pytest.mark.asyncio
async def test_outside_france_no_request_is_sent() -> None:
    provider = _georisques()
    answer = await query_place_risks(GeorisquesCollector(http_client=provider.client()), lat=41.3851, lon=2.1734)  # Barcelona
    assert answer.status == "outside_coverage" and provider.count == 0


@pytest.mark.asyncio
async def test_a_position_georisques_has_no_report_for_is_outside_without_opening_the_circuit() -> None:
    provider = _georisques(report=None)
    collector = GeorisquesCollector(http_client=provider.client())
    for step in range(4):
        answer = await query_place_risks(collector, lat=NIMES[0] + step / 100, lon=NIMES[1])
        assert answer.status == "outside_coverage"
    assert collector.get_health().circuit_state.value == "CLOSED"


@pytest.mark.asyncio
async def test_georisques_down_is_unavailable() -> None:
    provider = _georisques(fail=True)
    answer = await query_place_risks(GeorisquesCollector(http_client=provider.client()), lat=NIMES[0], lon=NIMES[1])
    assert answer.status == "unavailable" and answer.natural == []

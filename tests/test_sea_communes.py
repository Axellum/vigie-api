"""The communes of the coast (``GET /v1/sea/communes``, ``app/services/sea_communes.py``) and how their file is built.

The files are the real ones: a rebuild of the places without the communes, or the other way round, fails here.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import sea_communes, sea_places
from app.services.geodesy import haversine_km
from tools import build_sea_communes as tool


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


def test_the_two_files_hold_the_same_places() -> None:
    places = sea_places.place_file()["places"]
    file = sea_communes.commune_file()
    assert set(file["communes"]) == {tool.bathing_commune(p["ref"]) for p in places if p["type"] == "bathing"}
    assert set(file["ports"]) == {p["id"] for p in places if p["type"] == "port"}


def test_every_bathing_site_is_in_one_commune_and_only_one() -> None:
    every = [b.place.id for c in sea_communes.search().communes for b in sea_communes.find(c.id).bathing]
    known = [e.place.id for e in sea_places.entries() if e.place.type == "bathing"]
    assert sorted(every) == sorted(known)


def test_the_list_is_by_name_and_keeps_those_with_enough_sites(client: TestClient) -> None:
    everyone = client.get("/v1/sea/communes").json()
    several = client.get("/v1/sea/communes", params={"min_bathing": 3}).json()
    assert everyone["count"] == len(everyone["communes"]) > several["count"] == len(several["communes"]) > 200
    assert all(c["bathing"] >= 3 for c in several["communes"])
    assert len({c["id"] for c in everyone["communes"]}) == everyone["count"]
    names = [sea_places.fold(c["name"]) for c in everyone["communes"]]
    assert names == sorted(names)
    assert client.get("/v1/sea/communes", params={"min_bathing": 0}).status_code == 422


def test_hossegor_has_its_seven_sites_with_the_beach_beside_and_no_port(client: TestClient) -> None:
    response = client.get("/v1/sea/communes/soorts-hossegor-40304")
    body = response.json()
    assert "max-age" in response.headers["cache-control"]
    assert (body["commune"]["name"], body["commune"]["department"], body["commune"]["bathing"]) == (
        "Soorts-Hossegor",
        "Landes",
        7,
    )
    # The nearest port is that of the commune across the channel: it is not Hossegor's.
    assert body["ports"] == [] and body["commune"]["ports"] == 0
    beaches = {b["place"]["name"]: b["beach"]["name"] for b in body["bathing"]}
    assert beaches["Blanche (Lac Marin)"] == "Plage Blanche"
    assert beaches["La Graviere"] == "Plage de la Gravière"
    exposure = {b["beach"]["name"]: b["beach"]["exposure"] for b in body["bathing"]}
    assert exposure["Plage de la Gravière"] == "open" and exposure["Plage Blanche"] == "sheltered"  # the ocean, the marine lake
    assert "geo.api.gouv.fr" in body["attribution"] and "OpenStreetMap" in body["attribution"]
    assert "IGN" in body["attribution"] and "beach" in body["derived"]


def test_the_credit_says_when_the_communes_were_read() -> None:
    assert f"read on {sea_communes.commune_file()['read_utc'][:10]}" in sea_communes.search().attribution


def test_a_port_is_in_its_own_commune(client: TestClient) -> None:
    ports = client.get("/v1/sea/communes/capbreton-40065").json()["ports"]
    assert len(ports) == 1 and ports[0]["type"] == "port"


def test_the_ports_of_monaco_are_in_no_french_commune() -> None:
    ports = sea_communes.commune_file()["ports"]
    assert {ports[port] for port in tool.MONACO} == {None}


def test_the_code_decides_not_the_name(client: TestClient) -> None:
    wanted = client.get("/v1/sea/communes/soorts-hossegor-40304").json()
    for spelling in ("40304", "hossegor-40304", "SOORTS-HOSSEGOR-40304"):
        assert client.get(f"/v1/sea/communes/{spelling}").json() == wanted
    # Two communes of one name are two pages.
    names = [c for c in sea_communes.search().communes if c.name == "Sainte-Anne"]
    assert {c.department for c in names} == {"Guadeloupe", "Martinique"}
    assert client.get("/v1/sea/communes/ajaccio-2a004").json()["commune"]["code"] == "2A004"


@pytest.mark.parametrize("wrong", ["75056", "paris-75056", "soorts-hossegor", "40304-hossegor", "x" * 300, "é-40304"])
def test_an_unknown_commune_is_a_404(client: TestClient, wrong: str) -> None:
    assert client.get(f"/v1/sea/communes/{wrong}").status_code == 404


def test_the_beach_beside_is_near_and_real() -> None:
    from app.services import beaches

    known = {e.beach.id: e.beach for e in beaches.beach_entries()}
    near = [b for c in sea_communes.search().communes for b in sea_communes.find(c.id).bathing if b.beach]
    assert len(near) > 1000
    for b in near:
        assert b.beach is not None
        beach = known[b.beach.id]
        assert (beach.lat, beach.lon, beach.water, beach.exposure) == (b.beach.lat, b.beach.lon, b.beach.water, b.beach.exposure)
        assert haversine_km(b.place.lat, b.place.lon, beach.lat, beach.lon) <= sea_communes.BEACH_KM


def test_the_slug_keeps_every_letter_of_a_french_name() -> None:
    assert sea_communes.slug("Schœlcher") == "schoelcher"
    assert sea_communes.slug("L'Île-d'Yeu") == "l-ile-d-yeu"


# ------------------------------------------------------------------------------------------------------------- the build tool


def test_a_port_on_land_takes_the_commune_of_its_point() -> None:
    assert tool.port_commune(44.0, -1.0, lambda lat, lon: "40001") == "40001"


def test_a_port_in_the_water_takes_the_only_commune_beside_it() -> None:
    def shore(lat: float, lon: float) -> str | None:
        return "40001" if lon > -0.998 else None

    assert tool.port_commune(44.0, -1.0, shore) == "40001"


def test_a_port_between_two_communes_or_far_from_land_has_none() -> None:
    def two_banks(lat: float, lon: float) -> str | None:
        return "40001" if lon > -0.9999 else "40002" if lon < -1.0001 else None

    assert tool.port_commune(44.0, -1.0, two_banks) is None
    assert tool.port_commune(44.0, -1.0, lambda lat, lon: None) is None


def test_a_commune_the_service_does_not_know_stops_the_build() -> None:
    places = [{"id": "bathing-x-0000", "type": "bathing", "ref": "40999/1", "lat": 44.0, "lon": -1.0}]
    with pytest.raises(SystemExit, match="40999"):
        tool.build(places, {}, lambda lat, lon: None, "2026-12-26T00:00:00Z")

"""The beaches and the ski areas of France (``app/data/beaches.json.gz``, ``app/data/ski-areas.json.gz``, ``app/services/beaches.py``).

The files are the real ones: their shape is checked here, and a few beaches and ski areas everybody knows are looked for, so a rebuild
that loses a territory or a mountain range fails. How the files are built is in ``test_build_beaches_ski_areas.py``.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.attribution import CREDITS
from app.main import app
from app.services import beaches
from tools.build_beaches_ski_areas import TERRITORIES
from tools.build_spots import slug

SAINTE_ANNE = (14.4412, -60.8799)  # Martinique
VAL_THORENS = (45.2975, 6.5800)  # the resort, inside its ski area
ANNECY_LAKE = (45.86, 6.17)


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


def territory(lat: float, lon: float) -> str | None:
    for name, (south, west, north, east) in TERRITORIES.items():
        if south <= lat <= north and west <= lon <= east:
            return name
    return None


# ------------------------------------------------------------------------------------------------------------------- beaches


def test_the_beach_file_holds_both_sources_and_the_counts_add_up() -> None:
    data = beaches._read(beaches.BEACHES_FILE)
    listed = data["beaches"]
    assert data["count"] == len(listed) == data["counts"]["ign"] + data["counts"]["osm"]
    assert data["counts"]["sea"] + data["counts"]["inland"] == len(listed)
    assert len(listed) > 2000 and data["counts"]["ign"] > 1000 and data["counts"]["osm"] > 500
    assert data["counts"]["sea"] > data["counts"]["inland"] > 100  # the lakes and rivers are there, the sea first
    assert data["osm_data_utc"].startswith("2026-") and data["ign_read_utc"].startswith("2026-")


def test_every_beach_is_unique_named_and_in_a_territory_the_bd_topo_covers() -> None:
    listed = beaches._read(beaches.BEACHES_FILE)["beaches"]
    assert len({b["id"] for b in listed}) == len(listed)
    for b in listed:
        assert b["id"].startswith("beach-") and b["name"] == b["name"].strip() and "  " not in b["name"]
        assert b["water"] in {"sea", "inland"} and b["source"] in {"ign", "osm"} and b["ref"]
        assert territory(b["lat"], b["lon"]) is not None, b


def test_every_territory_has_sea_beaches() -> None:
    sea = [territory(b["lat"], b["lon"]) for b in beaches._read(beaches.BEACHES_FILE)["beaches"] if b["water"] == "sea"]
    for name in ("metropolitan France", "French West Indies", "French Guiana", "La Réunion", "Mayotte"):
        assert sea.count(name) >= 5, name
    assert sea.count("metropolitan France") > 1000 and sea.count("French West Indies") > 200


def test_the_beaches_around_sainte_anne_in_martinique_are_sea_beaches_nearest_first() -> None:
    answer = beaches.search_beaches(SAINTE_ANNE, 5, None, None, None, 500, 0)
    distances = [b.distance_km for b in answer.beaches]
    assert answer.count >= 6 and distances == sorted(distances) and all(d is not None and d <= 5 for d in distances)  # type: ignore[type-var]
    assert all(b.water == "sea" for b in answer.beaches)
    assert any("Salines" in b.name for b in answer.beaches)


def test_martinique_has_the_beaches_of_both_sources() -> None:
    island = beaches.search_beaches(None, 10, (-61.3, 14.3, -60.7, 14.9), None, None, 500, 0)
    sources = [b.source for b in island.beaches]
    assert island.count > 60 and sources.count("osm") > sources.count("ign") > 0  # the IGN alone names few beaches here


def test_the_beaches_of_a_lake_are_inland() -> None:
    answer = beaches.search_beaches(ANNECY_LAKE, 8, None, None, None, 500, 0)
    assert answer.count >= 3 and all(b.water == "inland" for b in answer.beaches)


def test_the_water_the_box_and_the_word_narrow_the_answer() -> None:
    inland = beaches.search_beaches(None, 10, None, None, "inland", 500, 0)
    assert inland.count > 100 and all(b.water == "inland" for b in inland.beaches)
    assert all(b.distance_km is None for b in inland.beaches)
    keys = [slug(b.name) for b in beaches.search_beaches(None, 10, None, None, None, 500, 0).beaches]
    assert keys == sorted(keys)  # by name without a point
    box = (-61.3, 14.3, -60.7, 14.9)  # Martinique
    boxed = beaches.search_beaches(None, 10, box, None, None, 500, 0)
    assert boxed.count > 50 and all(-61.3 <= b.lon <= -60.7 and 14.3 <= b.lat <= 14.9 for b in boxed.beaches)
    a = beaches.search_beaches(None, 10, None, "BORGNÈSE", None, 500, 0)
    b = beaches.search_beaches(None, 10, None, "borgnese", None, 500, 0)
    assert a.count == b.count >= 1 and [x.id for x in a.beaches] == [x.id for x in b.beaches]


def test_beach_pages_follow_one_another_without_a_gap() -> None:
    first = beaches.search_beaches(SAINTE_ANNE, 20, None, None, None, 5, 0)
    second = beaches.search_beaches(SAINTE_ANNE, 20, None, None, None, 5, 5)
    everything = beaches.search_beaches(SAINTE_ANNE, 20, None, None, None, 500, 0)
    assert [b.id for b in first.beaches + second.beaches] == [b.id for b in everything.beaches[:10]]
    assert first.count == second.count == everything.count and second.offset == 5 and first.returned == 5


def test_a_beach_answer_credits_both_sources_and_says_it_is_no_forecast() -> None:
    answer = beaches.search_beaches(SAINTE_ANNE, 5, None, None, None, 3, 0)
    assert CREDITS["ign_bdtopo"].text in answer.attribution and CREDITS["osm_beaches_ski"].text in answer.attribution
    assert "ODbL" in answer.licence and "Licence Ouverte" in answer.licence
    assert "not a forecast" in answer.note and "water" in answer.derived and "distance_km" in answer.derived


# ----------------------------------------------------------------------------------------------------------------- ski areas


def test_the_ski_area_file_holds_named_areas_with_their_lifts() -> None:
    data = beaches._read(beaches.SKI_AREAS_FILE)
    areas = data["areas"]
    assert data["count"] == len(areas) > 200 and data["lifts"] > 2000
    assert 0 <= data["lifts_in_no_area"] < data["lifts"] / 4  # most lifts are in a named area
    assert sum(1 for a in areas if a["lifts"]) > 150
    assert data["osm_data_utc"].startswith("2026-") and data["ign_read_utc"].startswith("2026-")


def test_the_heights_are_the_ground_at_the_lift_stations_from_the_rge_alti() -> None:
    data = beaches._read(beaches.SKI_AREAS_FILE)
    assert data["heights"] == "rge_alti"  # ADR 0059
    ends = data["lift_ends"]
    assert sum(ends.values()) == 2 * data["lifts"] and ends["rge_alti"] > 0.95 * sum(ends.values())
    # The top of the Aiguille du Midi's cable car: the ground at its upper station (the BD TOPO's line said 3,788 m).
    aiguille = beaches.search_ski_areas(None, 30, None, "aiguille du midi", 5, 0).areas[0]
    assert aiguille.top_m is not None and 3760 <= aiguille.top_m <= 3780


def test_every_ski_area_is_unique_and_its_heights_and_lifts_agree() -> None:
    areas = beaches._read(beaches.SKI_AREAS_FILE)["areas"]
    assert len({a["id"] for a in areas}) == len(areas)
    for a in areas:
        assert a["id"].startswith("ski-") and a["name"] == a["name"].strip() and a["source"] == "osm"
        assert sum(a["lift_kinds"].values()) == a["lifts"]
        assert (a["foot_m"] is None) == (a["top_m"] is None)
        if a["top_m"] is not None:
            assert (
                a["lifts"] > 0 and -100 < a["foot_m"] <= a["top_m"] < 4000
            )  # nothing in France is lifted above 3,900 m
        west, south, east, north = a["bbox"]
        assert west <= a["lon"] <= east and south <= a["lat"] <= north
        assert a["shape"]["type"] in {"Polygon", "MultiPolygon"}


def test_val_thorens_is_the_area_the_resort_stands_in_and_goes_above_3000_m() -> None:
    answer = beaches.search_ski_areas(VAL_THORENS, 30, None, None, 500, 0)
    first = answer.areas[0]
    assert first.distance_km == 0 and first.lifts >= 10 and first.top_m is not None and first.top_m > 3000
    distances = [a.distance_km for a in answer.areas]
    assert distances == sorted(distances) and answer.count > 3  # type: ignore[type-var]


@pytest.mark.parametrize("word", ["chamonix", "val thorens", "tignes", "font romeu", "superbagneres"])
def test_ski_areas_everybody_knows_are_there(word: str) -> None:
    assert beaches.search_ski_areas(None, 30, None, word, 5, 0).count >= 1


def test_a_ski_area_answer_credits_its_sources_and_has_no_outline() -> None:
    answer = beaches.search_ski_areas(VAL_THORENS, 10, None, None, 3, 0)
    assert CREDITS["ign_bdtopo"].text in answer.attribution and CREDITS["osm_beaches_ski"].text in answer.attribution
    assert CREDITS["ign_rge_alti"].text in answer.attribution  # the heights (ADR 0059)
    assert "shape" not in answer.areas[0].model_dump()  # the outline stays in the file, to tell the distance


# ------------------------------------------------------------------------------------------------------------------ the routes


def test_the_beach_route_answers_with_the_licence_and_a_day_of_cache(client: TestClient) -> None:
    response = client.get(
        "/v1/beaches", params={"near_lat": SAINTE_ANNE[0], "near_lon": SAINTE_ANNE[1], "radius_km": 5, "limit": 3}
    )
    assert response.status_code == 200 and response.headers["cache-control"] == "public, max-age=86400"
    body = response.json()
    assert (
        body["returned"] == 3
        and body["count"] >= 3
        and body["beaches"][0]["distance_km"] <= body["beaches"][1]["distance_km"]
    )
    assert set(body["beaches"][0]) == {"id", "name", "lat", "lon", "water", "distance_km", "source", "ref"}
    sea = client.get("/v1/beaches", params={"water": "sea", "bbox": "-61.3,14.3,-60.7,14.9", "limit": 500}).json()
    assert sea["count"] > 50 and {b["water"] for b in sea["beaches"]} == {"sea"}


def test_the_ski_area_route_answers_with_heights_and_a_day_of_cache(client: TestClient) -> None:
    response = client.get("/v1/ski/areas", params={"near_lat": VAL_THORENS[0], "near_lon": VAL_THORENS[1], "limit": 2})
    assert response.status_code == 200 and response.headers["cache-control"] == "public, max-age=86400"
    first = response.json()["areas"][0]
    assert (
        first["distance_km"] == 0
        and first["top_m"] > 3000
        and set(first["lift_kinds"]) == {"drag", "chair", "gondola", "other"}
    )


@pytest.mark.parametrize("route", ["/v1/beaches", "/v1/ski/areas"])
@pytest.mark.parametrize(
    "params",
    [
        {"near_lat": 44.6},
        {"near_lon": -1.1},
        {"near_lat": 44.6, "near_lon": -1.1, "radius_km": 201},
        {"near_lat": 44.6, "near_lon": -1.1, "radius_km": 0},
        {"near_lat": 91, "near_lon": 0},
        {"bbox": "1,2,3"},
        {"bbox": "5,44,4,45"},
        {"limit": 0},
        {"limit": 501},
        {"offset": -1},
        {"q": "x" * 81},
    ],
)
def test_a_wrong_filter_is_a_422(client: TestClient, route: str, params: dict[str, str | int | float]) -> None:
    assert client.get(route, params=params).status_code == 422


def test_a_wrong_water_is_a_422(client: TestClient) -> None:
    assert client.get("/v1/beaches", params={"water": "ocean"}).status_code == 422


def test_the_routes_are_in_the_api_description(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert paths["/v1/beaches"]["get"]["tags"] == ["Sea"] and paths["/v1/ski/areas"]["get"]["tags"] == ["Weather"]

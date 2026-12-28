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
from tools.build_beaches_ski_areas_abroad import COUNTRIES as ABROAD_COUNTRIES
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


def test_what_is_no_beach_is_not_listed_and_the_real_ones_beside_a_lake_or_a_river_are() -> None:
    """The scenery of a theme park, a riding track, a field, a beach that is no more (ADR 0049, corrected on 2026-12-28)."""
    france = {(b["source"], b["ref"]): b for b in beaches._read(beaches.BEACHES_FILE)["beaches"]}
    names = {b["name"] for b in france.values()}
    assert ("osm", "node/11551971751") not in france  # Cannonball Cove, in a theme park east of Paris
    assert not names & {
        "Cannonball Cove",
        "Bussy Plage",
        "Valence Plage",
        "Zone de Pêche",
        "Dunes du Crohot Noir",
        "la Grévière",
        "Plage des naufragés",
        "Ancienne Plage de Médan",
    }
    assert not [n for n in names if "n'existe plus" in n.lower().replace("’", "'")]
    # east of Paris: the lake of Jablines, the Marne; and a pool of a river in Ardèche, no official site near it, where one swims
    assert {"Plage Nord", "Plage Sud", "Meaux plage", "site de baignade de Puanson"} <= names
    near_paris = beaches.search_beaches((48.9, 2.75), 15, None, None, None, 20, 0)
    assert near_paris.count >= 3 and all(b.water == "inland" for b in near_paris.beaches)
    # a lake beside a river with a tide: the IGN's sea limit goes up the Garonne and the Loire
    assert (
        france[("osm", "node/9399118364")]["water"] == "inland" and "exposure" not in france[("osm", "node/9399118364")]
    )
    abroad = {b["ref"]: b["name"] for b in beaches._read(beaches.BEACHES_ABROAD_FILE)["beaches"]}
    assert "way/162398299" not in abroad  # Plaza de Toros
    assert "way/827012307" not in abroad  # Beachvolleybalterrein Drogenbrood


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


def test_the_ski_areas_of_france_drawn_as_relations_are_there_with_their_lifts() -> None:
    # until 2026-12-01 the French build left the members of a relation out too, and the 15 areas drawn as one were missing
    areas = beaches._read(beaches.SKI_AREAS_FILE)["areas"]
    relations = {a["name"]: a for a in areas if a["ref"].startswith("relation/")}
    assert len(relations) >= 15 and all(a["shape"]["coordinates"] for a in relations.values())
    for name in ("Chamrousse", "Flaine", "Le Grand Massif", "Le Grand Sancy", "Les Portes du Soleil"):
        assert relations[name]["lifts"] >= 15 and relations[name]["top_m"] is not None, name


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
    assert set(body["beaches"][0]) == {
        "id", "name", "lat", "lon", "water", "exposure", "distance_km", "source", "ref", "country",
    }  # fmt: skip
    assert {b["country"] for b in body["beaches"]} == {"FR"}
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
    assert paths["/v1/beaches/map"]["get"]["tags"] == ["Sea"]
    assert "304" in paths["/v1/beaches/map"]["get"]["responses"]


def test_the_beach_map_route_serves_all_beaches_as_positional_rows_with_etag_and_304(client: TestClient) -> None:
    response = client.get("/v1/beaches/map")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=86400"
    etag = response.headers["etag"]
    assert etag.startswith('"')

    body = response.json()
    assert body["status"] == "ok"
    assert isinstance(body["generated_utc"], int)
    assert body["osm_data_utc"].startswith("2026-") and body["ign_read_utc"].startswith("2026-")
    assert body["fields"] == ["id", "name", "lat", "lon", "water", "country", "flag"]
    expected_count = len(beaches.beach_entries())
    assert body["count"] == len(body["beaches"]) == expected_count > 20_000
    assert CREDITS["ign_bdtopo"].text in body["attribution"]
    assert CREDITS["osm_beaches_ski"].text in body["attribution"]
    assert "not a forecast" in body["note"] and "always null today" in body["note"]

    for row in body["beaches"][:200]:
        assert len(row) == 7
        assert isinstance(row[0], str) and row[0].startswith("beach-")
        assert isinstance(row[1], str) and row[1]
        assert isinstance(row[2], (int, float)) and isinstance(row[3], (int, float))
        assert row[4] in {"sea", "inland"}
        assert isinstance(row[5], str) and len(row[5]) == 2
    assert all(row[6] is None for row in body["beaches"])

    not_modified = client.get("/v1/beaches/map", headers={"If-None-Match": etag})
    assert not_modified.status_code == 304 and not_modified.content == b""

    cached_body, cached_etag = beaches.beach_map_answer()
    again_body, again_etag = beaches.beach_map_answer()
    assert cached_body is again_body and cached_etag == again_etag == etag


# ------------------------------------------------------------------------------------------------------------ outside France


ZERMATT = (46.0207, 7.7491)  # the village, under its ski area
SAN_SEBASTIAN = (43.3183, -1.9812)  # La Concha


def built_in_order(countries: list[str]) -> bool:
    """The countries of a file are countries of the build, in its order (a later build adds the others)."""
    return list(countries) == [c for c in ABROAD_COUNTRIES if c in countries]


def test_the_files_abroad_hold_the_countries_built_and_the_counts_add_up() -> None:
    data = beaches._read(beaches.BEACHES_ABROAD_FILE)
    assert built_in_order(data["countries"]) and {"BE", "LU", "CH"} <= set(
        data["countries"]
    )  # the French-speaking neighbours
    assert set(data["by_country"]) == set(data["countries"]) and data["count"] == len(data["beaches"])
    assert data["counts"]["sea"] + data["counts"]["inland"] == data["count"]
    assert sum(n["beaches"] for n in data["by_country"].values()) == data["count"]
    assert data["osm_data_utc"].startswith("2026-")
    ski = beaches._read(beaches.SKI_AREAS_ABROAD_FILE)
    assert ski["countries"] == data["countries"] and ski["count"] == len(ski["areas"])
    assert sum(n["ski_areas"] for n in ski["by_country"].values()) == ski["count"]
    assert ski["heights"] == "copernicus_dem_glo90" and sum(ski["lift_ends"].values()) == 2 * ski["lifts"]


def test_every_beach_abroad_is_unique_and_none_is_one_of_france() -> None:
    abroad = beaches._read(beaches.BEACHES_ABROAD_FILE)["beaches"]
    countries = set(beaches._read(beaches.BEACHES_ABROAD_FILE)["countries"])
    french = {b["ref"] for b in beaches._read(beaches.BEACHES_FILE)["beaches"]}
    assert len({b["id"] for b in abroad}) == len(abroad) and not french & {b["ref"] for b in abroad}
    for b in abroad:
        assert b["id"].startswith("beach-") and b["name"] == b["name"].strip() and b["source"] == "osm"
        assert (
            b["country"] in countries
            and b["water"] in {"sea", "inland"}
            and b["ref"].split("/")[0] in {"node", "way", "relation"}
        )
    ids = [e.beach.id for e in beaches.beach_entries()]
    assert len(set(ids)) == len(ids)  # France's ids and the others' never meet


def test_every_ski_area_abroad_is_unique_and_its_heights_and_lifts_agree() -> None:
    areas = beaches._read(beaches.SKI_AREAS_ABROAD_FILE)["areas"]
    ski_countries = set(beaches._read(beaches.SKI_AREAS_ABROAD_FILE)["countries"])
    french = {a["ref"] for a in beaches._read(beaches.SKI_AREAS_FILE)["areas"]}
    assert len({a["id"] for a in areas}) == len(areas) and not french & {a["ref"] for a in areas}
    for a in areas:
        assert a["country"] in ski_countries and a["source"] == "osm" and sum(a["lift_kinds"].values()) == a["lifts"]
        assert (a["foot_m"] is None) == (a["top_m"] is None)
        if a["top_m"] is not None:
            assert (
                a["lifts"] > 0 and -100 < a["foot_m"] <= a["top_m"] < 4100
            )  # the highest lift station of the countries asked: below 4,000 m
        west, south, east, north = a["bbox"]
        assert west <= a["lon"] <= east and south <= a["lat"] <= north


def test_zermatt_is_next_to_its_ski_area_with_heights_from_the_copernicus_dem() -> None:
    answer = beaches.search_ski_areas(ZERMATT, 10, None, None, 50, 0)
    nearest = answer.areas[0]  # the village lies just outside the outline OpenStreetMap draws
    assert (
        "Zermatt" in nearest.name and nearest.country == "CH" and (nearest.distance_km or 0) < 1 and nearest.lifts > 20
    )
    assert nearest.top_m is not None and 3500 < nearest.top_m < 4000  # the Matterhorn glacier paradise is at 3,883 m
    assert CREDITS["copernicus_dem"].text in answer.attribution and "Copernicus" in answer.licence


def test_the_beaches_of_san_sebastian_are_spanish_sea_beaches() -> None:
    answer = beaches.search_beaches(SAN_SEBASTIAN, 3, None, None, None, 50, 0)
    assert answer.count >= 2 and {b.country for b in answer.beaches} == {"ES"}
    assert any("Concha" in b.name and b.water == "sea" for b in answer.beaches)


def test_the_beaches_of_countries_without_a_coast_are_all_inland() -> None:
    alps = [e.beach for e in beaches.beach_entries() if e.beach.country in {"CH", "AT", "AD"}]
    assert len(alps) > 100 and all(
        b.water == "inland" for b in alps
    )  # lakes and rivers: no coastline in these countries


@pytest.mark.parametrize(
    ("word", "country"),
    [
        ("arlberg", "AT"),
        ("ordino", "AD"),
        ("sierra nevada", "ES"),
        ("garmisch", "DE"),
        ("baqueira", "ES"),
        ("tremblant", "CA"),  # Quebec
        ("mont-sainte-anne", "CA"),  # Quebec
        ("whistler", "CA"),
        ("hemsedal", "NO"),
        ("serra da estrela", "PT"),
        ("cairngorm", "GB"),
        ("vail", "US"),
        ("breckenridge", "US"),
        ("alyeska", "US"),  # Alaska
    ],
)
def test_ski_areas_abroad_everybody_knows_are_there(word: str, country: str) -> None:
    answer = beaches.search_ski_areas(None, 30, None, word, 50, 0)
    assert any(a.country == country for a in answer.areas), [(a.name, a.country) for a in answer.areas]


@pytest.mark.parametrize(
    ("word", "name"),
    [
        ("grandvalira", "Grandvalira"),  # Andorra
        ("avoriaz", "Avoriaz"),  # a relation: given to Switzerland, with 2 lifts, until 2026-12-01
        ("portes du soleil", "Les Portes du Soleil"),  # a relation across the border
        ("candanchu", "Estación de esquí de Candanchú"),  # a relation of Spain whose outline reaches France
    ],
)
def test_an_area_across_the_border_that_the_files_of_france_hold_is_listed_once_as_french(word: str, name: str) -> None:
    # its OpenStreetMap outline reaches France, so the French build holds it (with the IGN's lifts, those of France only) and the
    # build abroad leaves it out
    found = [a for a in beaches.search_ski_areas(None, 30, None, word, 50, 0).areas if a.name == name]
    assert [a.country for a in found] == ["FR"]


def test_the_routes_give_the_country_outside_france(client: TestClient) -> None:
    body = client.get("/v1/ski/areas", params={"near_lat": ZERMATT[0], "near_lon": ZERMATT[1], "radius_km": 5}).json()
    assert body["areas"] and all(set(a) >= {"country", "foot_m", "top_m"} for a in body["areas"])
    assert body["osm_data_utc"] <= beaches._read(beaches.SKI_AREAS_ABROAD_FILE)["osm_data_utc"]
    beach = client.get(
        "/v1/beaches", params={"near_lat": SAN_SEBASTIAN[0], "near_lon": SAN_SEBASTIAN[1], "radius_km": 3}
    ).json()
    assert beach["beaches"] and beach["beaches"][0]["country"] == "ES"


def test_the_ski_areas_drawn_as_relations_are_there_with_their_outline() -> None:
    # until 2026-12-01 the question left the members of a relation out, and every area drawn as one was missing (Hemsedal among them)
    areas = beaches._read(beaches.SKI_AREAS_ABROAD_FILE)["areas"]
    relations = [a for a in areas if a["ref"].startswith("relation/")]
    assert len(relations) > 150 and all(a["shape"]["coordinates"] for a in relations)
    hemsedal = [a for a in relations if a["name"].startswith("Hemsedal")]
    assert len(hemsedal) == 1 and hemsedal[0]["lifts"] > 10 and 1000 < (hemsedal[0]["top_m"] or 0) < 1600


def test_no_place_of_a_territory_with_a_code_of_its_own_is_given_the_country() -> None:
    # OpenStreetMap's areas of the United Kingdom, the Netherlands and Norway hold the Caribbean islands, Tristan da Cunha, Svalbard...
    found = [e.beach for e in beaches.beach_entries()] + [e.area for e in beaches.area_entries()]
    for code, (south, west, north, east) in {
        "GB": (49.8, -8.7, 61.0, 2.0),
        "NL": (50.7, 3.2, 53.7, 7.3),
        "NO": (57.9, 4.0, 71.3, 31.3),
    }.items():
        mine = [p for p in found if p.country == code]
        assert mine and all(south <= p.lat <= north and west <= p.lon <= east for p in mine), code
    assert not [
        b for b in beaches.search_beaches(None, 30, None, "arashi", None, 50, 0).beaches if b.country == "NL"
    ]  # Aruba


def test_the_beaches_of_greece_with_names_in_greek_are_not_taken_for_one_another() -> None:
    # the merge used to compare names by their ASCII letters only: every Greek name was the same, and 1,058 beaches were lost
    greek = [e.beach for e in beaches.beach_entries() if e.beach.country == "GR"]
    assert len(greek) > 2500 and sum(1 for b in greek if b.water == "sea") > 2500
    assert len({b.name for b in greek}) > 2000


def test_the_united_states_are_there_state_by_state_hawaii_and_alaska_included() -> None:
    # asked state by state (51 parts with the District of Columbia): a territory such as Puerto Rico is not a state and is not asked
    us = [e.beach for e in beaches.beach_entries() if e.beach.country == "US"]
    assert len(us) > 4000 and sum(1 for b in us if b.water == "sea") > 2000
    assert any(b.lat < 23 and b.lon < -150 for b in us) and any(b.lat > 55 for b in us)  # Hawaii, Alaska
    assert not [b for b in us if b.lat < 20 and b.lon > -70]  # Puerto Rico, the US Virgin Islands
    hanauma = [b for b in beaches.search_beaches(None, 30, None, "hanauma", None, 50, 0).beaches if b.country == "US"]
    assert hanauma and all(b.water == "sea" for b in hanauma)
    top = [a for a in beaches.search_ski_areas(None, 30, None, "breckenridge", 50, 0).areas if a.country == "US"]
    assert top and 3500 < (top[0].top_m or 0) < 4000 and top[0].lifts > 20


def test_read_is_uncached_while_catalog_is_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    assert not hasattr(beaches._read, "cache_info")
    # Warm up compact catalog caches.
    beaches.search_beaches(SAINTE_ANNE, 5, None, None, None, 5, 0)
    beaches.search_ski_areas(VAL_THORENS, 10, None, None, 5, 0)

    read_calls = 0
    real_read = beaches._read

    def counting_read(path):  # type: ignore[no-untyped-def]
        nonlocal read_calls
        read_calls += 1
        return real_read(path)

    monkeypatch.setattr(beaches, "_read", counting_read)
    beach_answer = beaches.search_beaches(SAINTE_ANNE, 5, None, None, None, 5, 0)
    ski_answer = beaches.search_ski_areas(VAL_THORENS, 10, None, None, 5, 0)
    assert read_calls == 0
    assert beach_answer.osm_data_utc.startswith("2026-") and beach_answer.ign_read_utc.startswith("2026-")
    assert ski_answer.osm_data_utc.startswith("2026-") and ski_answer.ign_read_utc.startswith("2026-")

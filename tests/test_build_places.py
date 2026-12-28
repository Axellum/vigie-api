"""The tool that builds the catalogue of the places of the coast (``tools/build_places.py``), played on tiny synthetic inputs.

Nothing is downloaded: the sources are written here in the shape the real ones have (Sandre GeoJSON, the CSV of the bathing sites,
the answers of Overpass), and what the tool keeps, drops and merges is checked. The real file is checked in ``test_sea_places.py``.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

import pytest

from tools import build_places as tool

COAST = [
    {"geometry": [{"lat": 45.0, "lon": 0.0}, {"lat": 45.0, "lon": 0.5}]}
]  # a coast running east-west for about 39 km


def node(element_id: int, lat: float, lon: float, **tags: str) -> dict[str, Any]:
    return {"type": "node", "id": element_id, "lat": lat, "lon": lon, "tags": tags}


def port(code: str, name: str, lat: float, lon: float, *uses: str) -> dict[str, Any]:
    props: dict[str, Any] = {"CdPort": code, "NomPort": name}
    for i in range(1, 7):
        props[f"MnActivitePortuaire_{i}"] = uses[i - 1] if i <= len(uses) else None
    return {"properties": props, "geometry": {"type": "Point", "coordinates": [lon, lat]}}


def bathing_row(
    index: int, name: str, lat: float, lon: float, water: str = "COTIERE", department: str = "33", quality: str = "Bon"
) -> dict[str, str]:
    return {
        "index": str(index), "code_geographique": "33009", "libelle_geographique": "Arcachon", "departement": department,
        "nom_site": name, "latitude": str(lat), "longitude": str(lon), "type_eau_norm": water, "qualite": quality,
    }  # fmt: skip


@pytest.fixture
def catalogue() -> list[dict[str, Any]]:
    ports = tool.read_ports(
        {
            "features": [
                port("1", "port du Chenal Vieux", 45.005, 0.10, "Plaisance", "Pêche"),
                port("2", "Port de commerce", 45.005, 0.20, "Commerce"),
                port("3", "port des collines", 45.3, 0.10, "Plaisance"),  # 33 km from the coast
                port("4", "port lointain", -21.3, 55.5, "Plaisance"),  # overseas
            ]
        }
    )
    bathing = tool.read_bathing(
        [
            bathing_row(1, "PLAGE DU MOULLEAU", 45.002, 0.30),
            bathing_row(2, "PLAN D'EAU", 45.4, 0.30, water="INTERIEURE"),
            bathing_row(3, "PLAGE TAHITI", -17.5, -149.5, department="987"),
            bathing_row(4, "ANSE SANS CLASSE", 45.001, 0.40, quality="Non classé"),
            bathing_row(5, "ANSE DUFOUR", 14.5258, -61.0895, department="972"),  # Martinique: kept
            bathing_row(6, "ANSE AILLEURS", 16.2, -61.5, department="972"),  # Guadeloupe's box under Martinique's code
            bathing_row(7, "RIVIERE DU GALION", 14.73, -60.93, water="INTERIEURE", department="972"),  # a river
        ]
    )
    osm = {
        "marina": [
            node(
                10, 45.010, 0.105, leisure="marina", name="Marina du Chenal"
            ),  # 1.2 km from Sandre port 1: the same port
            node(11, 45.001, 0.35, leisure="marina", name="Marina des Pins"),
            node(12, 45.001, 0.45, leisure="marina"),  # no name
            node(13, 45.0012, 0.3505, leisure="marina", name="Marina des Pins bis"),  # 40 m from 11: one marina
            node(14, 45.001, 0.38, leisure="marina", name="Port de Valras-Plage"),  # a port named after a beach town
            node(15, 45.001, 0.39, leisure="marina", name="École de voile"),  # a school, a beach, a mooring: not ports
            node(16, 45.001, 0.40, leisure="marina", name="La plage des Pins"),
            node(17, 45.001, 0.41, leisure="marina", name="Mouillage de la Roche"),
        ],
        "slipway": [
            node(20, 45.001, 0.15, leisure="slipway"),
            node(
                21, 45.0011, 0.1501, leisure="slipway", name="Cale de la Pointe"
            ),  # 15 m from 20: one slipway, the named one
            node(22, 45.001, 0.25, leisure="slipway", access="private"),
            node(23, 45.2, 0.25, leisure="slipway"),  # 22 km from the coast
        ],
        "anchorage": [
            node(30, 44.99, 0.20, **{"seamark:type": "anchorage"}),
            node(31, 44.99, 0.30, **{"seamark:type": "mooring", "mooring": "private", "name": "Bouées privées"}),
            node(32, 44.99, 0.40, **{"seamark:type": "mooring", "mooring": "declaration", "name": "Zone de la Roche"}),
        ],
        "divespot": [
            node(40, 45.0, 0.05, **{"scuba_diving:divespot": "yes", "name": "L'Épave"}),
            node(41, 45.0, 0.06, **{"scuba_diving:divespot": "yes"}),
        ],
    }
    localities = tool.Grid()
    localities.add(45.01, 0.12, "Saint-Pierre")
    localities.add(14.53, -61.09, "Les Anses-d'Arlet")
    return tool.build(ports, bathing, osm, tool.coastline_grid(COAST), localities)


def by_ref(places: list[dict[str, Any]], source: str, ref: str) -> dict[str, Any] | None:
    return next((p for p in places if p["source"] == source and p["ref"] == ref), None)


def test_only_the_pleasure_ports_of_the_coast_of_metropolitan_france_are_kept(catalogue: list[dict[str, Any]]) -> None:
    ports = [p for p in catalogue if p["source"] == "sandre"]
    assert [p["name"] for p in ports] == [
        "Port du Chenal Vieux"
    ]  # the commerce port, the inland one and the overseas one are out
    assert ports[0]["uses"] == ["fishing", "leisure"] and ports[0]["near"] == "Saint-Pierre"


def test_an_openstreetmap_marina_next_to_a_sandre_port_is_that_port_and_an_unnamed_one_is_dropped(
    catalogue: list[dict[str, Any]],
) -> None:
    marinas = [p for p in catalogue if p["type"] == "port" and p["source"] == "osm"]
    # Not "Marina du Chenal" (the Sandre port), the unnamed one, "bis" (40 m away), the school, the beach and the mooring.
    assert [p["name"] for p in marinas] == ["Marina des Pins", "Port de Valras-Plage"]


def test_slipways_are_merged_and_the_closed_and_the_inland_ones_are_dropped(catalogue: list[dict[str, Any]]) -> None:
    slipways = [p for p in catalogue if p["type"] == "slipway"]
    assert [p["ref"] for p in slipways] == [
        "node/21"
    ]  # 20 and 21 are one (the named one wins); 22 is private; 23 is inland
    assert slipways[0]["name"] == "Cale de la Pointe"


def test_anchorages_keep_the_charted_areas_and_the_authorised_moorings_only(catalogue: list[dict[str, Any]]) -> None:
    anchorages = {p["ref"]: p for p in catalogue if p["type"] == "anchorage"}
    assert set(anchorages) == {"node/30", "node/32"}  # a private mooring is not listed
    assert (
        anchorages["node/30"]["name"] is None
    )  # an unnamed area is listed, and called after the nearest locality by its user


def test_dive_sites_must_have_a_name(catalogue: list[dict[str, Any]]) -> None:
    assert [p["name"] for p in catalogue if p["type"] == "dive"] == ["L'Épave"]


def test_bathing_sites_are_the_coastal_ones_of_france_and_its_overseas_departments_with_a_tidy_name(
    catalogue: list[dict[str, Any]],
) -> None:
    sites = {p["name"]: p for p in catalogue if p["type"] == "bathing"}
    # Not Tahiti (French Polynesia is not in the file's departments), not a site outside the box of its department, not a river.
    assert set(sites) == {"Plage du Moulleau", "Anse sans Classe", "Anse Dufour"}
    assert sites["Plage du Moulleau"]["quality"] == "good" and sites["Plage du Moulleau"]["commune"] == "Arcachon"
    assert sites["Anse sans Classe"]["quality"] == "unclassified"
    assert sites["Anse Dufour"]["quality"] == "good" and sites["Anse Dufour"]["near"] == "Les Anses-d'Arlet"


def test_a_bathing_site_the_file_puts_far_from_its_commune_is_put_back() -> None:
    """Pors Don of Ploubazlanec, whose position in the file is 35 km away by Ploumanac'h."""
    (ref, (at, near)), = tool.MOVED.items()
    commune, number = ref.split("/")
    row = {**bathing_row(int(number), "PORS DON", 48.8289, -3.4954, department="22"), "code_geographique": commune}  # vie-privee-ok
    fresh = tool.read_bathing([row])
    assert [(site["ref"], site["at"]) for site in fresh] == [(ref, at)]
    old = {"places": [{"type": "bathing", "ref": ref, "near": "Ploumanac'h"}]}
    assert [site["near"] for site in tool.with_new_bathing(old, fresh, tool.Grid())] == [near]
    with gzip.open(tool.OUTPUT, "rt", encoding="utf-8") as handle:
        [place] = [p for p in json.load(handle)["places"] if p["ref"] == ref]
    assert (place["lat"], place["lon"], place["near"]) == (*at, near)


def commune_square(code: str, south: float, west: float) -> dict[str, Any]:
    ring = [[west, south], [west + 0.1, south], [west + 0.1, south + 0.1], [west, south + 0.1], [west, south]]
    return {"properties": {"code": code}, "geometry": {"type": "Polygon", "coordinates": [ring]}}


def test_a_bathing_site_out_of_its_commune_goes_to_the_only_beach_of_its_name_there() -> None:
    outlines = tool.outlines_of({"features": [commune_square("33009", 45.0, 0.0)]})  # 11 km by 8, its north at 45.1
    assert tool.out_of_km(outlines["33009"], (45.05, 0.05)) == 0.0
    assert tool.out_of_km(outlines["33009"], (45.11, 0.05)) == pytest.approx(1.11, abs=0.01)
    beaches = [
        {"name": "Plage de l'Anse Rouge", "lat": 45.02, "lon": 0.03},
        {"name": "Anse Rouge", "lat": 45.4, "lon": 0.05},  # the beach of the same name of another commune, beside the wrong position
        {"name": "Plage des Dunes", "lat": 45.01, "lon": 0.02},
        {"name": "Les Dunes", "lat": 45.09, "lon": 0.08},  # not the same name: "Les" is part of it
        {"name": "Plage du Port", "lat": 45.01, "lon": 0.02},
        {"name": "Port", "lat": 45.09, "lon": 0.08},  # two beaches of the name in the commune: which one is not known
    ]
    sites = tool.read_bathing([
        bathing_row(1, "ANSE ROUGE", 45.401, 0.05),  # 33 km out
        bathing_row(2, "PLAGE DES DUNES", 45.11, 0.05),  # 1.1 km out, off the shore: kept where it is
        bathing_row(3, "PLAGE DU PORT", 45.5, 0.05),
        bathing_row(4, "PLAGE INCONNUE", 45.5, 0.05),
    ])  # fmt: skip
    kept, left_out = tool.put_back(sites, outlines, beaches)
    assert {s["ref"]: s["at"] for s in kept} == {"33009/1": (45.02, 0.03), "33009/2": (45.11, 0.05)}
    assert [s["ref"] for s in left_out] == ["33009/3", "33009/4"]
    # the locality beside it is asked again, where it now is; that of a site that did not move is kept as it was
    localities = tool.Grid()
    localities.add(45.021, 0.031, "Le Bourg")
    old = {"places": [{"type": "bathing", "ref": f"33009/{i}", "near": "Ailleurs"} for i in (1, 2)]}
    assert {s["ref"]: s["near"] for s in tool.with_new_bathing(old, kept, localities)} == {
        "33009/1": "Le Bourg", "33009/2": "Ailleurs",
    }  # fmt: skip


def test_the_two_sites_the_file_puts_out_of_their_commune_are_at_their_beach_in_the_shipped_catalogue() -> None:
    with gzip.open(tool.OUTPUT, "rt", encoding="utf-8") as handle:
        places = {p["ref"]: p for p in json.load(handle)["places"] if p["type"] == "bathing"}
    with gzip.open(tool.BEACHES, "rt", encoding="utf-8") as handle:
        beaches = {b["ref"]: b for b in json.load(handle)["beaches"]}
    # Marigot of Pointe-Noire (Guadeloupe), put 11 km away in Vieux-Habitants, and Tahiti Plage of Sada (Mayotte), 7 km away in Tsingoni
    for ref, beach, near in (("97121/3176", "way/481960649", "Pointe-Noire"), ("97616/3339", "PAIOROGR0000001600001366", "Sada")):
        site, there = places[ref], beaches[beach]
        assert (site["lat"], site["lon"], site["near"]) == (there["lat"], there["lon"], near)


def test_only_the_bathing_sites_are_kept_overseas() -> None:
    assert tool.read_ports({"features": [port("4", "port lointain", 14.6, -61.07, "Plaisance")]}) == []
    marina = node(10, 14.6, -61.07, leisure="marina", name="Marina du Marin")
    assert tool.osm_items([marina], "port", tool.keep_marina) == []
    localities = tool.read_localities([node(1, 14.47, -60.87, place="town", name="Sainte-Anne"), node(2, -17.5, -149.5, place="town", name="Papeete")])
    assert localities.nearest((14.47, -60.87), 1.0) == (0.0, "Sainte-Anne") and localities.nearest((-17.5, -149.5), 1.0) is None


def test_the_bathing_sites_are_read_again_without_touching_the_other_places(
    catalogue: list[dict[str, Any]], tmp_path: Path
) -> None:
    path = tmp_path / "places.json.gz"
    tool.write(path, catalogue, "2026-11-08T11:26:36Z")
    old = json.loads(gzip.decompress(path.read_bytes()))
    fresh = tool.read_bathing([
        bathing_row(1, "PLAGE DU MOULLEAU", 45.002, 0.30, quality="Excellent"),
        bathing_row(8, "ANSE NOIRE", 14.5275, -61.0874, department="972"),
    ])  # fmt: skip
    localities = tool.Grid()
    localities.add(14.53, -61.09, "Les Anses-d'Arlet")
    tool.write(path, tool.with_new_bathing(old, fresh, localities), old["osm_data_utc"])
    new = json.loads(gzip.decompress(path.read_bytes()))
    assert [p for p in new["places"] if p["type"] != "bathing"] == [p for p in old["places"] if p["type"] != "bathing"]
    sites = {p["name"]: p for p in new["places"] if p["type"] == "bathing"}
    assert set(sites) == {"Plage du Moulleau", "Anse Noire"}
    assert sites["Plage du Moulleau"]["quality"] == "excellent" and sites["Anse Noire"]["near"] == "Les Anses-d'Arlet"
    assert sites["Plage du Moulleau"]["near"] == next(p["near"] for p in old["places"] if p["ref"] == "33009/1")  # kept as it was
    assert "(14.35,-61.25,14.9,-60.75)" in tool.overseas_places_query() and "area.fr" not in tool.overseas_places_query()
    assert new["counts"]["bathing"] == 2 and new["count"] == len(new["places"])


def test_ids_are_unique_stable_and_say_what_the_place_is(catalogue: list[dict[str, Any]]) -> None:
    ids = [p["id"] for p in catalogue]
    assert len(set(ids)) == len(ids)
    port_id = by_ref(catalogue, "sandre", "1")["id"]  # type: ignore[index]
    assert port_id.startswith("port-port-du-chenal-vieux-") and len(port_id.rsplit("-", 1)[1]) == 4
    unnamed = by_ref(catalogue, "osm", "node/30")["id"]  # type: ignore[index]
    assert unnamed.startswith("anchorage-")  # no locality within 6 km: the id still says the kind


def test_the_catalogue_is_ordered_by_kind_then_name(catalogue: list[dict[str, Any]]) -> None:
    kinds = [p["type"] for p in catalogue]
    assert kinds == sorted(kinds, key=tool.TYPES.index)


def test_the_file_is_the_same_bytes_every_time_and_holds_no_unknown_key(
    catalogue: list[dict[str, Any]], tmp_path: Path
) -> None:
    first, second = tmp_path / "a.json.gz", tmp_path / "b" / "c.json.gz"
    tool.write(first, catalogue, "2026-11-08T11:26:36Z")
    tool.write(second, catalogue, "2026-11-08T11:26:36Z")
    assert first.read_bytes() == second.read_bytes()
    data = json.loads(gzip.decompress(first.read_bytes()))
    assert (
        data["count"] == len(catalogue)
        and data["counts"]["dive"] == 1
        and data["osm_data_utc"] == "2026-11-08T11:26:36Z"
    )
    assert {k for p in data["places"] for k in p} <= {
        "id",
        "type",
        "name",
        "near",
        "lat",
        "lon",
        "commune",
        "uses",
        "quality",
        "source",
        "ref",
    }


def test_two_places_cannot_share_an_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tool, "place_id", lambda item: "dive-a-0000")
    osm = {"marina": [], "slipway": [], "anchorage": [], "divespot": [
        node(40, 45.0, 0.05, **{"scuba_diving:divespot": "yes", "name": "A"}),
        node(41, 45.0, 0.20, **{"scuba_diving:divespot": "yes", "name": "B"}),
    ]}  # fmt: skip
    with pytest.raises(ValueError, match="two places with the id dive-a-0000"):
        tool.build([], [], osm, tool.coastline_grid(COAST), tool.Grid())


@pytest.mark.parametrize(
    ("raw", "tidy"),
    [
        ("PLAGE DU MOULLEAU", "Plage du Moulleau"),
        ("L'ÎLE D'YEU - PLAGE DES CONCHES", "L'Île d'Yeu - Plage des Conches"),
        ("Port de Bouc", "Port de Bouc"),  # already written with lower-case letters: left alone
        ("ST-MALO", "St-Malo"),
    ],
)
def test_tidy_name(raw: str, tidy: str) -> None:
    assert tool.tidy_name(raw) == tidy


def test_the_coast_is_found_within_2_km_and_not_beyond() -> None:
    coast = tool.coastline_grid(COAST)
    assert coast.nearest((45.015, 0.25), tool.COAST_KM) is not None  # 1.7 km north of the line
    assert coast.nearest((45.025, 0.25), tool.COAST_KM) is None  # 2.8 km
    assert coast.nearest((45.0, 0.2501), tool.COAST_KM) is not None  # on a long segment, between its two vertices

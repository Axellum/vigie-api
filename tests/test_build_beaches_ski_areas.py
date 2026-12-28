"""The tool that builds the beaches and the ski areas (``tools/build_beaches_ski_areas.py``), played on tiny synthetic inputs.

Nothing is downloaded: the sources are written here in the shape the real ones have (the GeoJSON pages of the IGN's WFS, the answers
of Overpass), and what the tool keeps, merges, sorts and counts is checked. The real files are checked in ``test_beaches_ski_areas.py``.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from tools import build_beaches_ski_areas as tool

COAST = [[(45.0, 0.0), (45.0, 0.5)]]  # a coast running east-west for about 39 km, as ``lines_of`` gives it


def no_water(at: tuple[float, float]) -> list[tool.Water]:
    return []


def a_lake(at: tuple[float, float]) -> list[tool.Water]:
    return [(0.0, 50_000.0, "Lac")]


def ign_beach(ref: str, name: str | None, lat: float, lon: float) -> dict[str, Any]:
    return {
        "properties": {"cleabs": ref, "nature": "Plage", "toponyme": name},
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
    }


def osm_beach(element_id: int, name: str, lat: float, lon: float, **tags: str) -> dict[str, Any]:
    return {
        "type": "way",
        "id": element_id,
        "center": {"lat": lat, "lon": lon},
        "tags": {"natural": "beach", "name": name, **tags},
    }


def lift(ref: str, nature: str, *points: tuple[float, float, float]) -> dict[str, Any]:
    return {
        "properties": {"cleabs": ref, "nature": nature},
        "geometry": {"type": "LineString", "coordinates": [[lon, lat, z] for lat, lon, z in points]},
    }


def square(south: float, west: float, north: float, east: float) -> list[dict[str, float]]:
    return [
        {"lat": south, "lon": west}, {"lat": south, "lon": east}, {"lat": north, "lon": east},
        {"lat": north, "lon": west}, {"lat": south, "lon": west},
    ]  # fmt: skip


def ski_way(element_id: int, name: str, ring: list[dict[str, float]]) -> dict[str, Any]:
    return {"type": "way", "id": element_id, "geometry": ring, "tags": {"landuse": "winter_sports", "name": name}}


# --------------------------------------------------------------------------------------------------------------------- beaches


def test_the_name_of_a_beach_is_compared_without_plage_de() -> None:
    assert tool.beach_key("Plage de l'Anse Figuier") == tool.beach_key("Anse Figuier") == "anse-figuier"
    assert tool.beach_key("Plage des Salines") == "salines"
    assert tool.beach_key("Plage") == "plage"  # nothing left: the name itself


def test_unnamed_ign_beaches_and_private_or_disused_osm_beaches_are_left_out() -> None:
    ign = tool.ign_beaches(
        {"features": [ign_beach("B1", "Plage du Centre", 45.0, 0.1), ign_beach("B2", None, 45.0, 0.2)]}
    )
    assert [b["ref"] for b in ign] == ["B1"] and ign[0]["source"] == "ign"
    osm = tool.osm_beaches([
        osm_beach(1, "Plage A", 45.0, 0.1),
        osm_beach(2, "Plage B", 45.0, 0.2, access="private"),
        osm_beach(3, "Plage C", 45.0, 0.3, disused="yes"),
    ])  # fmt: skip
    assert [b["ref"] for b in osm] == ["way/1"]


def test_the_name_of_a_whole_stretch_of_coast_is_not_a_beach() -> None:
    ign = tool.ign_beaches({
        "features": [
            ign_beach("B1", "Côte d'Opale", 50.77, 1.60),
            ign_beach("B2", "Plages du Débarquement", 49.39, -0.78),
            ign_beach("B3", "Plages du Prado", 43.25, 5.37),  # a group of beaches of one town: kept
            ign_beach("B4", "Plage de la Côte des Basques", 43.48, -1.57),  # "Côte" inside a beach's name: kept
        ]
    })  # fmt: skip
    assert [b["ref"] for b in ign] == ["B3", "B4"]


def test_an_osm_beach_that_is_an_ign_beach_is_dropped_and_the_others_are_kept() -> None:
    ign = tool.ign_beaches({"features": [ign_beach("B1", "Anse Figuier", 45.0, 0.1)]})
    osm = tool.osm_beaches([
        osm_beach(1, "Plage de l'Anse Figuier", 45.0, 0.11),  # same name, 0.8 km away: the IGN's
        osm_beach(2, "Plage du Phare", 45.0, 0.1015),  # another name but 0.12 km away: the IGN's
        osm_beach(3, "Plage du Phare", 45.0, 0.2),  # 8 km away: kept
        osm_beach(4, "Plage du Phare", 45.0, 0.205),  # the same beach drawn in two pieces: one
    ])  # fmt: skip
    kept = tool.merge_beaches(ign, osm)
    assert [b["ref"] for b in kept] == ["B1", "way/3"]


def test_a_beach_by_the_coastline_is_a_sea_beach_and_one_away_from_it_is_inland() -> None:
    ign = tool.ign_beaches({
        "features": [
            ign_beach("B1", "Plage du Bourg", 45.005, 0.2),  # 0.6 km from the coast
            ign_beach("B2", "Plage du Lac", 45.05, 0.2),  # 5.6 km
            ign_beach("B3", "Plage du Milieu", 45.005, 0.25),  # by the middle of a long segment, far from both of its ends
        ]
    })  # fmt: skip
    kept, dry = tool.build_beaches(
        ign, [], COAST, surfaces=lambda at: a_lake(at) if at[0] > 45.04 else [], streams=no_water
    )
    beaches = {b["ref"]: b for b in kept}
    assert dry == []
    assert [beaches[r]["water"] for r in ("B1", "B2", "B3")] == ["sea", "inland", "sea"]
    assert beaches["B1"]["id"].startswith("beach-plage-du-bourg-")
    assert tool.beach_record(beaches["B1"]) == {
        "id": beaches["B1"]["id"], "name": "Plage du Bourg", "lat": 45.005, "lon": 0.2, "water": "sea", "source": "ign",
        "ref": "B1",
    }  # fmt: skip


def test_a_name_that_says_the_beach_is_no_more_or_closed_is_left_out() -> None:
    names = ["Ancienne Plage de Médan", "ancienne base nautique", "Hondartza (Vers 1970 - N'existe plus aujourd'hui)",
             "Plage des Salins - Accès Règlementé", "Colony Beach (closed)"]  # fmt: skip
    kept = ["Plage de l'Ancien Port", "Ancien Moulin", "Plage privée des Marines", "Old Orchard Beach"]
    osm = tool.osm_beaches([osm_beach(i, name, 45.0, 0.1) for i, name in enumerate(names + kept, 1)])
    assert [b["name"] for b in osm] == kept
    ign = tool.ign_beaches({"features": [ign_beach(name, name, 45.0, 0.1) for name in names + kept]})
    assert sorted(b["name"] for b in ign) == sorted(kept)


@pytest.mark.parametrize(
    ("surfaces", "streams", "in_a_park", "beside"),
    [
        ([], [], False, False),  # a field, a garden: nothing within 150 m
        ([(114.0, 970_000.0, "Plan d'eau de gravière")], [], False, True),  # the middle of a large strand by a lake
        ([(151.0, 970_000.0, "Lac")], [], False, False),  # a meadow by a river, the water too far
        ([(120.0, 4_089.0, "Retenue")], [], False, False),  # the sand of a riding school, a pond farther on
        ([(4.0, 900.0, "Retenue")], [(30.0, 0.0, "")], False, True),  # the pool of a small river
        ([], [(15.0, 0.0, "Ecoulement naturel")], False, True),  # a stream the BD TOPO draws as a line only
        ([], [(60.0, 0.0, "Ecoulement naturel")], False, False),
        ([(0.0, 7_771.0, "Retenue")], [(5.0, 0.0, "")], True, False),  # the pirates' cove of a theme park
        ([(20.0, 850_000.0, "Lac")], [], True, True),  # the beach of a lake inside a leisure park
    ],
)
def test_a_beach_that_is_not_by_the_sea_is_kept_only_beside_water(
    surfaces: list[tool.Water], streams: list[tool.Water], in_a_park: bool, beside: bool
) -> None:
    osm = tool.osm_beaches([osm_beach(1, "Plage A", 45.2, 0.1)])  # 22 km from the coast
    kept, dry = tool.build_beaches(
        [],
        osm,
        COAST,
        surfaces=lambda at: surfaces,
        streams=lambda at: streams,
        parks={"way/1"} if in_a_park else set(),
    )
    assert ([b["water"] for b in kept], [b["ref"] for b in dry]) == ((["inland"], []) if beside else ([], ["way/1"]))


@pytest.mark.parametrize(
    ("surfaces", "streams", "site_km", "tags", "kept"),
    [
        ([(4.0, 11_900.0, "Retenue")], [], 5.4, {}, False),  # the pond of a town, deck chairs three weeks a year (Bussy Plage)
        ([(10.0, 13_300.0, "Réservoir-bassin"), (90.0, 9_000.0, "Mare")], [], None, {}, False),  # the ponds of a park
        ([(4.0, 11_900.0, "Retenue")], [], 0.9, {}, True),  # the ministry watches its water
        ([(4.0, 700.0, "Retenue")], [], 6.6, {"sport": "swimming"}, True),  # a pool of a river where one swims
        ([(4.0, 700.0, "Retenue")], [], 6.6, {"sport": "volleyball"}, False),
        ([(4.0, 700.0, "Retenue")], [(40.0, 0.0, "")], None, {}, True),  # a river beside it
        ([(4.0, 14_100.0, "Ecoulement naturel")], [], None, {}, True),  # a river itself
        ([(4.0, 11_900.0, "Retenue"), (140.0, 970_000.0, "Lac")], [], None, {}, True),  # a lake a little farther
        ([(4.0, 32_000.0, "Retenue")], [], None, {}, True),  # a small lake
    ],
)
def test_a_pond_makes_a_beach_only_where_something_says_that_one_bathes(
    surfaces: list[tool.Water], streams: list[tool.Water], site_km: float | None, tags: dict[str, str], kept: bool
) -> None:
    osm = tool.osm_beaches([osm_beach(1, "Plage A", 45.2, 0.1, **tags)])
    rows = [{"latitude": "", "longitude": ""}]  # a site without a position is passed over
    if site_km is not None:
        rows.append({"latitude": str(45.2 + site_km / 111.195), "longitude": "0.1"})
    found, left_out = tool.build_beaches(
        [], osm, COAST, surfaces=lambda at: surfaces, streams=lambda at: streams, bathing=tool.official_sites(rows, at_least=0)
    )
    assert [b["ref"] for b in found] == (["way/1"] if kept else [])
    assert [b["why"] for b in left_out] == ([] if kept else ["only a pond beside it, and no bathing site"])
    assert not kept or "swimming" not in tool.beach_record(found[0])


def test_a_file_of_the_official_sites_cut_short_is_refused() -> None:
    rows = [{"latitude": "45.0", "longitude": "0.1"}] * (tool.OFFICIAL_MIN - 1) + [{"latitude": "", "longitude": ""}]
    with pytest.raises(RuntimeError, match="2999 with a position, 3000 at least expected"):
        tool.official_sites(rows)
    assert tool.official_sites([*rows, rows[0]]).nearest((45.0, 0.1), 0.1) is not None


def test_a_beach_on_the_shore_is_kept_without_asking_for_its_water() -> None:
    def never(at: tuple[float, float]) -> list[tool.Water]:
        raise AssertionError("asked")

    kept, dry = tool.build_beaches([], tool.osm_beaches([osm_beach(1, "Plage A", 45.002, 0.1)]), COAST, never, never)
    assert [b["water"] for b in kept] == ["sea"] and dry == []


@pytest.mark.parametrize(
    ("water", "said"),
    [
        ([(0.0, 70_806.0, "Réservoir-bassin")], "inland"),  # a lake behind the quays of a tidal river
        ([(0.0, 900.0, "Mare")], "sea"),  # a pond in the dunes
        ([(80.0, 70_806.0, "Retenue")], "sea"),  # a lake behind the beach
        ([(0.0, 9e8, "Estuaire")], "sea"),
        ([], "sea"),  # a wide beach at low tide
    ],
)
def test_a_beach_on_a_lake_less_than_a_kilometre_from_the_tide_is_not_by_the_sea(
    water: list[tool.Water], said: str
) -> None:
    osm = tool.osm_beaches([osm_beach(1, "Plage A", 45.005, 0.1)])  # 0.56 km from the limit at high water
    [beach], dry = tool.build_beaches([], osm, COAST, surfaces=lambda at: water, streams=no_water)
    assert beach["water"] == said and dry == []


def test_the_waters_are_measured_in_metres_from_the_point_nearest_first() -> None:
    def square_of(west: float, south: float, side: float) -> dict[str, Any]:
        ring = [[west, south], [west + side, south], [west + side, south + side], [west, south + side], [west, south]]
        return {"type": "Polygon", "coordinates": [ring]}

    features = [
        {"properties": {"nature": "Lac"}, "geometry": square_of(0.001, 45.0, 0.001)},
        {
            "properties": {"nature": None},
            "geometry": {"type": "LineString", "coordinates": [[0.0, 45.0005, 12.5], [0.1, 45.0005, 9.0]]},
        },
        {"properties": {"nature": "Mare"}, "geometry": square_of(-0.0005, 44.9995, 0.001)},  # around the point (vie-privee-ok)
    ]
    pond, stream, lake = tool.waters_at(features, (45.0, 0.0))
    assert pond[0] == 0.0 and pond[2] == "Mare" and stream[1] == 0.0 and stream[2] == ""
    assert stream[0] == pytest.approx(55.6, abs=0.1) and lake[0] == pytest.approx(78.6, abs=0.1)
    assert lake[1] == pytest.approx(78.6 * 111.2, rel=0.01)  # its area in m²


def test_an_answer_of_overpass_cut_short_is_refused_before_anything_is_built(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def overpass(query: str, *args: object, **kwargs: object) -> dict[str, object]:
        return {"elements": [], **({"remark": "runtime error: Query timed out"} if "theme_park" in query else {})}

    monkeypatch.setattr(tool, "wfs", lambda *args: {})
    (tmp_path / "qsb.csv").write_text("nom_site;latitude;longitude\n", encoding="utf-8")  # there already: not downloaded
    monkeypatch.setattr("tools.build_beaches_ski_areas_abroad.overpass_gently", overpass)
    out = [tmp_path / "beaches.json.gz", tmp_path / "ski-areas.json.gz"]
    with pytest.raises(RuntimeError, match="parks: Overpass says .*timed out.*not whole"):
        tool.main(["--cache-dir", str(tmp_path), "--beaches", str(out[0]), "--ski-areas", str(out[1])])
    assert not any(f.exists() for f in out)


def test_the_waters_around_a_point_are_asked_of_the_bd_topo_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []

    def download(url: str, path: Path, params: dict[str, str]) -> Path:
        asked.append(params["CQL_FILTER"])
        path.parent.mkdir(parents=True, exist_ok=True)
        lake = {"type": "Polygon", "coordinates": [[[0.1, 45.2], [0.11, 45.2], [0.11, 45.21], [0.1, 45.2]]]}
        feature = {"properties": {"nature": "Lac"}, "geometry": lake}
        path.write_text(
            json.dumps({"features": [feature], "numberMatched": 1, "timeStamp": "2026-12-28T08:00:00Z"}),
            encoding="utf-8",
        )
        return path

    monkeypatch.setattr(tool, "download", download)
    found = tool.ask_waters(tool.WFS_WATERS, "ign-waters", tmp_path, offline=False)((45.2, 0.1))
    assert [w[2] for w in found] == ["Lac"] and asked == [
        "DWITHIN(geometrie,POINT(45.2 0.1),150,meters)"
    ]  # latitude first
    assert (
        tool.ask_waters(tool.WFS_WATERS, "ign-waters", tmp_path, offline=True)((45.2, 0.1)) == found and len(asked) == 1
    )


def test_only_the_beaches_of_the_territories_the_bd_topo_covers_are_kept() -> None:
    osm = tool.osm_beaches([
        osm_beach(1, "Plage des Salines", 14.40, -60.87),  # Martinique
        osm_beach(2, "Plage de Boucan Canot", -21.03, 55.22),  # La Réunion
        osm_beach(3, "Plage de Matira", -16.54, -151.73),  # French Polynesia: no IGN coastline there
        osm_beach(4, "Baie des Citrons", -22.30, 166.44),  # New Caledonia: neither
    ])  # fmt: skip
    kept, dry = tool.build_beaches([], osm, [], surfaces=a_lake, streams=no_water)
    assert [b["ref"] for b in kept] == ["way/2", "way/1"] and dry == []  # sorted by name


def test_the_lines_of_the_coast_are_read_from_lines_and_multilines() -> None:
    features = [
        {"geometry": {"type": "LineString", "coordinates": [[0.1, 45.0], [0.2, 45.1]]}},
        {
            "geometry": {
                "type": "MultiLineString",
                "coordinates": [[[1.0, 46.0], [1.1, 46.0]], [[2.0, 47.0], [2.1, 47.1]]],
            }
        },
    ]
    assert tool.lines_of(features) == [
        [(45.0, 0.1), (45.1, 0.2)], [(46.0, 1.0), (46.0, 1.1)], [(47.0, 2.0), (47.1, 2.1)],
    ]  # fmt: skip


def _page(cache: Path, name: str, index: int, refs: list[str], matched: int, stamp: str) -> None:
    features = [{"properties": {"cleabs": ref}, "geometry": None} for ref in refs]
    page = {"features": features, "numberMatched": matched, "timeStamp": stamp}
    (cache / f"{name}-{index:03d}.json").write_text(json.dumps(page), encoding="utf-8")


def test_the_wfs_is_read_page_after_page_and_dated_by_its_oldest_answer(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tool, "WFS_PAGE", 2)
    _page(tmp_path, "coast", 0, ["A", "B"], 3, "2026-11-28T15:53:10Z")
    _page(tmp_path, "coast", 1, ["C"], 3, "2026-11-28T15:53:02Z")
    read = tool.wfs({}, tmp_path, "coast", offline=True)
    assert [f["properties"]["cleabs"] for f in read["features"]] == ["A", "B", "C"]
    assert read["timeStamp"] == "2026-11-28T15:53:02Z"


def test_a_wfs_answer_with_features_missing_is_refused(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tool, "WFS_PAGE", 2)
    _page(tmp_path, "coast", 0, ["A", "B"], 5, "2026-11-28T15:53:10Z")
    _page(tmp_path, "coast", 1, [], 5, "2026-11-28T15:53:11Z")  # the service stopped early
    with pytest.raises(ValueError, match="2 features read of 5"):
        tool.wfs({}, tmp_path, "coast", offline=True)


# ------------------------------------------------------------------------------------------------------------------ ski areas


def test_the_lifts_for_skiers_are_kept_with_their_measured_heights() -> None:
    lifts = tool.ign_lifts({
        "features": [
            lift("L1", "Télésiège", (45.30, 6.58, 2100.0), (45.31, 6.59, 2600.0)),
            lift("L2", "Téléski", (45.30, 6.58, -1000.0), (45.301, 6.581, -1000.0)),  # no height measured
            lift("L3", "Câble transporteur", (45.30, 6.58, 1500.0), (45.31, 6.59, 1600.0)),  # goods: not a lift
            lift("L4", "Tyrolienne géante", (45.30, 6.58, 1500.0), (45.31, 6.59, 1400.0)),  # a zip line: not a lift
        ]
    })  # fmt: skip
    assert [(x["ref"], x["kind"], x["heights"]) for x in lifts] == [
        ("L1", "chair", [2100.0, 2600.0]),
        ("L2", "drag", []),
    ]


def test_a_ski_area_counts_the_lifts_inside_it_and_takes_their_lowest_and_highest_points() -> None:
    lifts = tool.ign_lifts({
        "features": [
            lift("L1", "Télésiège", (45.30, 6.58, 2100.0), (45.31, 6.59, 2600.0)),
            lift("L2", "Téléski", (45.302, 6.582, -1000.0), (45.303, 6.583, -1000.0)),
            lift("L3", "Télécabine, téléphérique", (45.20, 6.40, 1300.0), (45.21, 6.41, 1900.0)),  # in no area
        ]
    })  # fmt: skip
    elements = [
        ski_way(1, "Val Haut", square(45.29, 6.57, 45.32, 6.60)),
        ski_way(2, "Plateau Nordique", square(45.40, 6.70, 45.41, 6.71)),  # no lift
        {
            "type": "node",
            "id": 3,
            "lat": 45.5,
            "lon": 6.5,
            "tags": {"landuse": "winter_sports", "name": "A point"},
        },  # no outline
        ski_way(4, "Not closed", square(45.29, 6.57, 45.32, 6.60)[:-1]),
    ]
    areas, outside = tool.build_ski_areas(elements, lifts)
    by_name = {a["name"]: a for a in areas}
    assert set(by_name) == {"Val Haut", "Plateau Nordique"} and outside == 1
    val = by_name["Val Haut"]
    assert (val["lifts"], val["foot_m"], val["top_m"]) == (2, 2100, 2600)
    assert val["lift_kinds"] == {"drag": 1, "chair": 1, "gondola": 0, "other": 0}
    assert val["ref"] == "way/1" and val["id"].startswith("ski-val-haut-") and val["bbox"] == [6.57, 45.29, 6.6, 45.32]
    assert 45.29 < val["lat"] < 45.32 and 6.57 < val["lon"] < 6.60 and val["shape"]["type"] == "Polygon"
    nordic = by_name["Plateau Nordique"]
    assert (nordic["lifts"], nordic["foot_m"], nordic["top_m"]) == (0, None, None)  # unknown, never a guess


def _alti_answer(cache: Path, points: list[tuple[float, float]], heights: list[float]) -> None:
    """Write in the cache the answer the altimetry service gives for one question of these points."""
    params = {
        "lon": "|".join(f"{lon:.7f}" for lon, _ in points), "lat": "|".join(f"{lat:.7f}" for _, lat in points),
        "resource": tool.ALTI_RESOURCE, "zonly": "true",
    }  # fmt: skip
    key = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[:16]
    (cache / f"ign-alti-{key}.json").write_text(json.dumps({"elevations": heights}), encoding="utf-8")


def test_the_heights_of_a_lift_are_the_ground_at_its_two_ends(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(tool, "ALTI_BATCH", 2)
    lifts = tool.ign_lifts({
        "features": [
            # The BD TOPO's line: 2,100 m at the bottom, 2,690 m in the middle, 2,600 m at the top.
            lift("L1", "Télésiège", (45.30, 6.58, 2100.0), (45.305, 6.585, 2690.0), (45.31, 6.59, 2600.0)),
            lift("L2", "Téléski", (45.30, 6.58, -1000.0), (45.301, 6.581, 1500.0)),  # the bottom not measured by the BD TOPO
        ]
    })  # fmt: skip
    _alti_answer(tmp_path, [(6.58, 45.30), (6.59, 45.31)], [2093.4, 2594.1])
    _alti_answer(tmp_path, [(6.58, 45.30), (6.581, 45.301)], [-99999.0, 1488.2])  # no RGE ALTI at one end
    counts = tool.ground_heights(lifts, tmp_path, offline=True)
    assert [x["heights"] for x in lifts] == [[2093.4, 2594.1], [1488.2]]
    assert counts == {"rge_alti": 3, "bd_topo": 0, "none": 1}
    areas, _ = tool.build_ski_areas([ski_way(1, "Val Haut", square(45.29, 6.57, 45.32, 6.60))], lifts)
    assert (areas[0]["foot_m"], areas[0]["top_m"]) == (1488, 2594)  # the ground at the stations, not the line's 2,690 m


def test_the_bd_topo_height_of_an_end_is_kept_where_the_rge_alti_has_none(tmp_path: Path) -> None:
    lifts = tool.ign_lifts({"features": [lift("L1", "Téléski", (45.30, 6.58, 1500.0), (45.301, 6.581, 1600.0))]})
    _alti_answer(tmp_path, [(6.58, 45.30), (6.581, 45.301)], [1497.0, -99999.0])
    assert tool.ground_heights(lifts, tmp_path, offline=True) == {"rge_alti": 1, "bd_topo": 1, "none": 0}
    assert lifts[0]["heights"] == [1497.0, 1600.0]


def test_offline_the_heights_must_be_in_the_cache_and_an_answer_must_hold_every_point(tmp_path: Path) -> None:
    lifts = tool.ign_lifts({"features": [lift("L1", "Téléski", (45.30, 6.58, 1500.0), (45.301, 6.581, 1600.0))]})
    with pytest.raises(FileNotFoundError, match="altimetry service"):
        tool.ground_heights(lifts, tmp_path, offline=True)
    _alti_answer(tmp_path, [(6.58, 45.30), (6.581, 45.301)], [1497.0])
    with pytest.raises(ValueError, match="1 heights for 2 points"):
        tool.ground_heights(lifts, tmp_path, offline=True)


def test_a_multipolygon_ski_area_is_assembled_from_its_outer_ways() -> None:
    ring = square(45.0, 6.0, 45.1, 6.1)
    relation = {
        "type": "relation", "id": 9, "tags": {"landuse": "winter_sports", "name": "Grand Domaine"},
        "members": [
            {"type": "way", "role": "outer", "geometry": ring[:3]},
            {"type": "way", "role": "outer", "geometry": ring[2:]},
        ],
    }  # fmt: skip
    shape = tool.area_shape(relation)
    assert shape is not None and abs(shape.area - 0.01) < 1e-9


def answered(*elements: dict[str, Any], remark: str | None = None) -> dict[str, Any]:
    """An answer of Overpass, in the shape the real ones have."""
    answer = {"osm3s": {"timestamp_osm_base": "2026-12-01T10:00:00Z"}, "elements": list(elements)}
    return {**answer, "remark": remark} if remark else answer


def bare_relation(element_id: int, name: str) -> dict[str, Any]:
    """A ski area drawn as a relation as the ``ski`` question gives it: ``out geom tags`` leaves its members out."""
    return {
        "type": "relation",
        "id": element_id,
        "tags": {"landuse": "winter_sports", "name": name, "type": "multipolygon"},
    }


def test_the_ski_areas_drawn_as_relations_are_asked_again_by_identifier_with_their_members() -> None:
    query = tool.outlines_query([13766277, 8763133, 13766277])
    assert (
        query.endswith(";relation(id:8763133,13766277);out geom;") and tool.outlines_query([8763133, 13766277]) == query
    )
    # the tags level leaves the members out: on 2026-12-01 the 15 relations of France came without them
    assert "tags" not in query
    assert "area" not in query and f"[timeout:{tool.OUTLINES_TIMEOUT_S}]" in query  # by identifier: a light question
    # the question of the places is unchanged: its answer in the cache stays good
    assert tool.osm_queries()["ski"].endswith("out geom tags;")


def test_a_relation_without_its_members_takes_the_one_with_its_outline_and_counts_its_lifts(tmp_path: Path) -> None:
    lifts = tool.ign_lifts({"features": [lift("L1", "Télésiège", (45.03, 6.03, 1500.0), (45.07, 6.07, 2100.0))]})
    ring = square(45.0, 6.0, 45.1, 6.1)
    massif = {
        **bare_relation(7, "Grand Massif"),
        "members": [{"type": "way", "ref": 70, "role": "outer", "geometry": ring}],
    }
    lost = bare_relation(8, "Lost Outline")  # Overpass gives back no members for it: it stays without an outline
    village = ski_way(1, "Village", square(45.2, 6.2, 45.21, 6.21))
    asked: list[str] = []

    def ask(query: str, cache: Path, timeout_s: float) -> dict[str, Any]:
        asked.append(query)
        return answered(massif, bare_relation(8, "Lost Outline"))

    elements, dates, line = tool.ski_elements(
        answered(bare_relation(7, "Grand Massif"), lost, village), tmp_path, offline=False, ask=ask
    )
    assert asked == [tool.outlines_query([7, 8])] and dates == ["2026-12-01T10:00:00Z"]
    assert elements == [massif, lost, village] and line == "ski areas: 1 of 2 relations with their outline"
    areas, outside = tool.build_ski_areas(elements, lifts)
    assert [(a["name"], a["ref"], a["lifts"], a["foot_m"], a["top_m"]) for a in areas] == [
        ("Grand Massif", "relation/7", 1, 1500, 2100), ("Village", "way/1", 0, None, None),
    ] and outside == 0  # fmt: skip


def test_a_relation_that_came_with_its_members_or_an_answer_without_relations_asks_nothing(tmp_path: Path) -> None:
    whole = {
        **bare_relation(7, "Grand Massif"),
        "members": [{"type": "way", "role": "outer", "geometry": square(45, 6, 45.1, 6.1)}],
    }

    def ask(*_: Any, **__: Any) -> dict[str, Any]:
        raise AssertionError("nothing to ask")

    answer = answered(whole, ski_way(1, "Village", square(45.2, 6.2, 45.21, 6.21)))
    assert tool.ski_elements(answer, tmp_path, offline=False, ask=ask)[:2] == (answer["elements"], [])


def test_offline_the_outlines_must_be_in_the_cache_and_an_answer_cut_short_is_refused(tmp_path: Path) -> None:
    answer = answered(bare_relation(7, "Grand Massif"))

    def ask(query: str, cache: Path, timeout_s: float) -> dict[str, Any]:
        return answered(remark='runtime error: Query timed out in "query" at line 1 after 301 seconds.')

    with pytest.raises(FileNotFoundError, match="outlines of the ski areas"):
        tool.ski_elements(answer, tmp_path, offline=True, ask=ask)
    with pytest.raises(RuntimeError, match="not whole"):
        tool.ski_elements(answer, tmp_path, offline=False, ask=ask)
    # in the cache under the name ``overpass`` and ``overpass_gently`` give it: a build from the cache reads it
    name = f"overpass-{hashlib.sha256(tool.outlines_query([7]).encode()).hexdigest()[:16]}.json"
    (tmp_path / name).write_text(json.dumps(answered()), encoding="utf-8")
    assert tool.ski_elements(answer, tmp_path, offline=True, ask=lambda *_a, **_k: answered())[0] == [
        answer["elements"][0]
    ]

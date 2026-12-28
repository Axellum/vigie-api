"""The country of the places of France along its land borders.

Natural Earth draws the land borders of France up to 4.3 km off (ADR 0096). The 2 km margin of ``countries_for_point`` did not make up
for it: Menton's Garavan was in Italy only and Cap-d'Ail in Monaco only, so their warnings were asked of the neighbour alone and the
French history of natural disasters answered "outside coverage". The ground missed is now added, from the IGN's departments
(``with_missed_french_ground`` in ``tools/build_geometries.py``).
"""

from __future__ import annotations

import gzip
import json
from typing import Any

import pytest
from shapely.geometry import Point, box, mapping, shape

from app.services.catnat import default_catnat_index, query_catnat_history
from app.services.geoindex import DATA_DIR, default_countries
from tools import build_geometries as tool


@pytest.mark.parametrize(
    ("place", "lat", "lon", "neighbour"),
    [
        ("Menton, plage Hawaï (Garavan)", 43.7848, 7.5243, "IT"),  # vie-privee-ok
        ("Cap-d'Ail, the commune", 43.7256, 7.4008, "MC"),  # vie-privee-ok
        ("Cap-d'Ail, plage Mala", 43.7229, 7.3899, "MC"),  # vie-privee-ok
        ("Châtel, Super-Châtel", 46.264, 6.8565, "CH"),
        ("Bray-Dunes, Le Perroquet", 51.089, 2.544, "BE"),
        ("Mondorff, the commune", 49.504, 6.2571, "LU"),
    ],
)
def test_a_french_place_beside_a_border_is_in_france_too(place: str, lat: float, lon: float, neighbour: str) -> None:
    found = default_countries().countries_for_point(lat, lon)
    assert "FR" in found, place
    assert set(found) <= {"FR", neighbour}, place


def test_every_commune_of_metropolitan_france_is_in_france() -> None:
    countries = default_countries()
    communes = [commune for commune in default_catnat_index().by_code.values() if commune.territory == "FR"]
    assert len(communes) > 34_000
    abroad = [commune.name for commune in communes if "FR" not in countries.countries_for_point(commune.lat, commune.lon)]
    assert abroad == []


def test_the_natural_disasters_of_cap_d_ail_are_answered() -> None:
    answer = query_catnat_history(lat=43.7256, lon=7.4008)  # vie-privee-ok
    assert answer.status == "available"
    assert answer.commune is not None and answer.commune.name == "Cap-d'Ail"


@pytest.mark.parametrize(
    ("place", "lat", "lon", "countries"),
    [
        ("Ventimiglia", 43.7912, 7.6076, ["IT"]),  # vie-privee-ok
        ("Geneva, the lake front", 46.2100, 6.1500, ["CH"]),  # vie-privee-ok
        ("Tournai", 50.6071, 3.3893, ["BE"]),  # vie-privee-ok
        ("Figueres", 42.2667, 2.9610, ["ES"]),  # vie-privee-ok
        ("the middle of Lake Geneva, off Évian: French water, no department", 46.4300, 6.5800, ["FR"]),  # vie-privee-ok
        ("5 km off Bray-Dunes", 51.1300, 2.4800, ["FR"]),  # vie-privee-ok
        ("off Cerbère", 42.4600, 3.2000, ["FR"]),  # vie-privee-ok
        ("Brest, a coast far from any border", 48.3900, -4.4900, ["FR"]),  # vie-privee-ok
    ],
)
def test_the_country_of_the_other_places_does_not_change(place: str, lat: float, lon: float, countries: list[str]) -> None:
    assert default_countries().countries_for_point(lat, lon) == countries, place


def test_what_changes_beyond_the_border_is_the_margin_and_the_nearest_coast() -> None:
    """The 2 km margin now starts at the true border: a town abroad within it gets both countries. At sea, the nearest coast answers."""
    countries = default_countries()
    assert set(countries.countries_for_point(49.4960, 5.9851)) == {"LU", "FR"}  # Esch-sur-Alzette vie-privee-ok
    assert countries.countries_for_point(43.70, 7.56) == ["FR"]  # off Menton: it was Italy's


def test_the_shape_of_france_is_valid() -> None:
    features = json.loads(gzip.decompress((DATA_DIR / "countries.geojson.gz").read_bytes()))["features"]
    france = shape(next(item["geometry"] for item in features if item["properties"]["country"] == "FR"))
    assert france.is_valid and all(part.area > 0 for part in france.geoms)


def _country(code: str, geometry: Any) -> dict[str, Any]:
    return {"type": "Feature", "properties": {"country": code, "name": code}, "geometry": mapping(geometry)}


def test_only_the_ground_the_margin_misses_is_added() -> None:
    """France drawn 0.01 degree short of its border in the north, 0.04 in the south: only the south needs ground, and Germany keeps its own."""
    france = box(0, 40, 4.96, 45).union(box(0, 45, 4.99, 49))
    germany, away = _country("DE", box(4.96, 39, 9, 50)), _country("PT", box(-9, 37, -7, 42))
    built = tool.with_missed_french_ground([germany, _country("FR", france), away], [{"geometry": mapping(box(0, 40, 5, 49))}])
    assert built[0] == germany and built[2] == away
    drawn = shape(built[1]["geometry"])
    assert drawn.covers(france) and drawn.distance(Point(4.99, 42)) == 0
    added = drawn.difference(france)
    assert added.bounds[0] >= 4.979 and added.bounds[2] <= 5 and added.bounds[3] <= 45.001


def test_the_bundled_file_says_where_its_borders_come_from() -> None:
    collection = json.loads(gzip.decompress((DATA_DIR / "countries.geojson.gz").read_bytes()))
    assert "Natural Earth" in collection["note"] and "IGN" in collection["note"] and "Licence Ouverte 2.0" in collection["note"]

"""MGI / Austria Lambert (EPSG:31287) to WGS 84: the points PROJ gave on 2026-11-30, and the refusals.

The reference values were computed with pyproj 3.8.0 (PROJ 9.8.1) and the operation "Inverse of Austria Lambert + MGI to WGS 84 (3)"
(``EPSG:19947`` and ``EPSG:1618``), outside this repository (PROJ is not a dependency).
"""

from __future__ import annotations

import math

import pytest

from app.collectors.austria_lambert import geometry_to_wgs84, to_wgs84

# (easting, northing) -> (longitude, latitude), from PROJ.
PROJ_POINTS = [
    ((400000, 400000), (13.3325941282, 47.4994821366)),  # the false origin
    ((625350, 482209), (16.3655767545, 48.1996084625)),  # a vertex of Wien-Innere Stadt (getWarningsForCoords)
    ((603302, 318030), (15.9935394279, 46.7306966436)),  # the first vertex of the warning of 2026-11-30
    ((110000, 330000), (9.5308958349, 46.8056777918)),  # the west of Vorarlberg
    ((690000, 480000), (17.2329284881, 48.1538450722)),  # the east of Burgenland
    ((250000, 350000), (11.3583908125, 47.0323908993)),  # Tyrol
]


def metres_between(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat = math.radians((a[1] + b[1]) / 2)
    return math.hypot((a[0] - b[0]) * 111_320 * math.cos(lat), (a[1] - b[1]) * 110_540)


@pytest.mark.parametrize(("projected", "expected"), PROJ_POINTS)
def test_a_point_lands_where_proj_puts_it(projected: tuple[float, float], expected: tuple[float, float]) -> None:
    assert metres_between(to_wgs84(*projected), expected) < 0.001


def test_a_geometry_keeps_its_type_and_its_nesting() -> None:
    polygon = {"type": "Polygon", "coordinates": [[[400000, 400000], [625350, 482209], [603302, 318030], [400000, 400000]]]}
    converted = geometry_to_wgs84(polygon)
    assert converted["type"] == "Polygon" and len(converted["coordinates"][0]) == 4
    assert metres_between(tuple(converted["coordinates"][0][1]), PROJ_POINTS[1][1]) < 0.001
    multipoint = geometry_to_wgs84({"type": "MultiPoint", "coordinates": [[110000, 330000]]})
    assert metres_between(tuple(multipoint["coordinates"][0]), PROJ_POINTS[3][1]) < 0.001


@pytest.mark.parametrize(
    "geometry",
    [
        {"type": "LineString", "coordinates": [[400000, 400000], [400001, 400001]]},  # a type that is not read
        {"type": "Point", "coordinates": [16.37, 48.21]},  # degrees, not metres: not a position of Austria in EPSG:31287
        {"type": "Point", "coordinates": [400000]},
        {"type": "Point", "coordinates": ["400000", "400000"]},
        {"type": "Polygon", "coordinates": "nothing"},
        None,
    ],
)
def test_what_is_not_a_position_of_austria_in_epsg_31287_is_refused(geometry: object) -> None:
    with pytest.raises(ValueError):
        geometry_to_wgs84(geometry)

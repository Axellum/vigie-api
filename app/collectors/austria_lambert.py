"""MGI / Austria Lambert (``EPSG:31287``) to WGS 84 longitude and latitude, for the warnings of GeoSphere Austria.

GeoSphere's Warn API says it "returns GEOJSON in MGI/EPSG 31287 (Austria Lambert) projection!"
(https://openapi.hub.geosphere.at/warnapi/v1/openapi.json, read on 2026-11-30); its own warning map reads the same answers with
``dataProjection: 'EPSG:31287'``. No address of the API gives WGS 84, so the polygons are brought to it here, with the operation
PROJ 9.8 ranks first for ``EPSG:31287`` to ``EPSG:4326`` over the whole of Austria:

1. the inverse of the projection "Austria Lambert" (``EPSG:19947``, method Lambert Conic Conformal 2SP, ``EPSG:9802``) on the Bessel
   1841 ellipsoid (``EPSG:7004``): latitude of false origin 47.5°, longitude of false origin 13°20' (13.3333333333333°), standard
   parallels 49° and 46°, false easting and northing 400,000 m;
2. "MGI to WGS 84 (3)" (``EPSG:1618``, accuracy 1.5 m), a Position Vector transformation (``EPSG:9606``): translations 577.326,
   90.129 and 463.919 m, rotations 5.137, 1.474 and 5.297 arc-seconds, scale difference 2.4232 ppm.

The parameters were read from the EPSG dataset of PROJ 9.8.1 (pyproj 3.8.0) on 2026-11-30. This module does not depend on PROJ:
``tests/test_austria_lambert.py`` holds points PROJ transformed with this operation the same day, and the results here agree with
them to within a millimetre (on the 1,397 vertices of the answer of 2026-11-30: 4e-9 m at most). In Styria PROJ may choose a
regional operation instead ("MGI to WGS 84 (8)", accuracy 0.5 m): the two differed by 0.73 m at most on the same vertices.
GeoSphere simplifies its shapes with a tolerance of 375 m and rounds them to the metre (the same page), so neither difference
matters.
"""

from __future__ import annotations

import math
from typing import Any

# The Bessel 1841 and WGS 84 ellipsoids (EPSG:7004 and EPSG:7030): semi-major axis and inverse flattening.
BESSEL_A = 6377397.155
BESSEL_RF = 299.1528128
WGS84_A = 6378137.0
WGS84_RF = 298.257223563

# Austria Lambert (EPSG:19947).
LAT_ORIGIN = 47.5
LON_ORIGIN = 13.3333333333333
LAT_1 = 49.0
LAT_2 = 46.0
FALSE_EASTING = 400_000.0
FALSE_NORTHING = 400_000.0

# MGI to WGS 84 (3) (EPSG:1618), Position Vector convention.
TX, TY, TZ = 577.326, 90.129, 463.919  # metres
RX, RY, RZ = 5.137, 1.474, 5.297  # arc-seconds
SCALE_PPM = 2.4232

# The bounds a coordinate of GeoSphere's answers must fall within (Austria and a margin), in metres of EPSG:31287: a pair
# outside them is not a position of Austria in this system, and the shape is refused rather than drawn somewhere else.
EASTING_RANGE = (50_000.0, 750_000.0)
NORTHING_RANGE = (200_000.0, 650_000.0)

_ARCSEC = math.pi / (180.0 * 3600.0)


def _e2(rf: float) -> float:
    f = 1.0 / rf
    return f * (2.0 - f)


_BESSEL_E2 = _e2(BESSEL_RF)
_BESSEL_E = math.sqrt(_BESSEL_E2)
_WGS84_E2 = _e2(WGS84_RF)


def _m(phi: float) -> float:
    return math.cos(phi) / math.sqrt(1.0 - _BESSEL_E2 * math.sin(phi) ** 2)


def _t(phi: float) -> float:
    s = _BESSEL_E * math.sin(phi)
    return math.tan(math.pi / 4.0 - phi / 2.0) / ((1.0 - s) / (1.0 + s)) ** (_BESSEL_E / 2.0)


_PHI_F, _PHI_1, _PHI_2 = (math.radians(v) for v in (LAT_ORIGIN, LAT_1, LAT_2))
_LAMBDA_F = math.radians(LON_ORIGIN)
_N = (math.log(_m(_PHI_1)) - math.log(_m(_PHI_2))) / (math.log(_t(_PHI_1)) - math.log(_t(_PHI_2)))
_F = _m(_PHI_1) / (_N * _t(_PHI_1) ** _N)
_R_F = BESSEL_A * _F * _t(_PHI_F) ** _N


def _inverse_lambert(easting: float, northing: float) -> tuple[float, float]:
    """MGI latitude and longitude (radians) of a point of Austria Lambert (EPSG guidance note 7-2, the LCC 2SP inverse)."""
    dx = easting - FALSE_EASTING
    dy = _R_F - (northing - FALSE_NORTHING)
    r = math.copysign(math.hypot(dx, dy), _N)
    theta = math.atan2(dx, dy) if _N > 0 else math.atan2(-dx, -dy)
    t = (r / (BESSEL_A * _F)) ** (1.0 / _N)
    phi = math.pi / 2.0 - 2.0 * math.atan(t)
    for _ in range(20):
        s = _BESSEL_E * math.sin(phi)
        following = math.pi / 2.0 - 2.0 * math.atan(t * ((1.0 - s) / (1.0 + s)) ** (_BESSEL_E / 2.0))
        if abs(following - phi) < 1e-14:
            phi = following
            break
        phi = following
    return phi, theta / _N + _LAMBDA_F


def _geocentric(phi: float, lam: float, a: float, e2: float) -> tuple[float, float, float]:
    nu = a / math.sqrt(1.0 - e2 * math.sin(phi) ** 2)
    return nu * math.cos(phi) * math.cos(lam), nu * math.cos(phi) * math.sin(lam), nu * (1.0 - e2) * math.sin(phi)


def _geodetic(x: float, y: float, z: float, a: float, e2: float) -> tuple[float, float]:
    lam = math.atan2(y, x)
    p = math.hypot(x, y)
    phi = math.atan2(z, p * (1.0 - e2))
    for _ in range(20):
        nu = a / math.sqrt(1.0 - e2 * math.sin(phi) ** 2)
        following = math.atan2(z + e2 * nu * math.sin(phi), p)
        if abs(following - phi) < 1e-14:
            phi = following
            break
        phi = following
    return phi, lam


def _helmert(x: float, y: float, z: float) -> tuple[float, float, float]:
    """MGI geocentric coordinates to WGS 84 ones (Position Vector transformation, EPSG:9606)."""
    rx, ry, rz = RX * _ARCSEC, RY * _ARCSEC, RZ * _ARCSEC
    m = 1.0 + SCALE_PPM * 1e-6
    return (
        m * (x - rz * y + ry * z) + TX,
        m * (rz * x + y - rx * z) + TY,
        m * (-ry * x + rx * y + z) + TZ,
    )


def to_wgs84(easting: float, northing: float) -> tuple[float, float]:
    """WGS 84 longitude and latitude (degrees) of a point of MGI / Austria Lambert.

    Raises ``ValueError`` for a pair that is not a position of Austria in this system (outside ``EASTING_RANGE`` and
    ``NORTHING_RANGE``, or not a number).
    """
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in (easting, northing)):
        raise ValueError("not a coordinate of EPSG:31287")
    if not (EASTING_RANGE[0] <= easting <= EASTING_RANGE[1] and NORTHING_RANGE[0] <= northing <= NORTHING_RANGE[1]):
        raise ValueError(f"({easting}, {northing}) is not a position of Austria in EPSG:31287")
    phi, lam = _inverse_lambert(float(easting), float(northing))
    x, y, z = _helmert(*_geocentric(phi, lam, BESSEL_A, _BESSEL_E2))
    lat, lon = _geodetic(x, y, z, WGS84_A, _WGS84_E2)
    return math.degrees(lon), math.degrees(lat)


def geometry_to_wgs84(geometry: Any) -> dict[str, Any]:
    """A GeoJSON Polygon, MultiPolygon, Point or MultiPoint of EPSG:31287 with its coordinates in WGS 84.

    Raises ``ValueError`` for any other type, a malformed one, or a coordinate outside Austria.
    """
    if not isinstance(geometry, dict):
        raise ValueError("not a GeoJSON geometry")
    kind, coordinates = geometry.get("type"), geometry.get("coordinates")
    depth = {"Point": 0, "MultiPoint": 1, "Polygon": 2, "MultiPolygon": 3}.get(kind if isinstance(kind, str) else "")
    if depth is None:
        raise ValueError(f"a geometry of type {kind!r} is not read")
    return {"type": kind, "coordinates": _convert(coordinates, depth)}


def _convert(value: Any, depth: int) -> Any:
    if not isinstance(value, list):
        raise ValueError("malformed coordinates")
    if depth == 0:
        if len(value) < 2:
            raise ValueError("a position needs two numbers")
        lon, lat = to_wgs84(value[0], value[1])
        return [lon, lat]
    return [_convert(item, depth - 1) for item in value]

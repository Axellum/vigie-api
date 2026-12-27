"""Does a beach by the sea face the open sea? (``exposure`` of ``app/data/beaches.json.gz``, written by ``build_beaches_ski_areas.py``.)

A beach within 1 km of the coastline is a ``sea`` beach, but the coastline also goes around the marine lake of Hossegor, the bay of
Arcachon, the lagoons and the rias: the waves of the ocean and its tide are not those of such a beach. The shape of the coast tells them
apart, never the name of the beach:

1. the shore of the beach is the nearest point of the IGN's land and sea limit at high water, ``SHORE_KM`` away at most;
2. one stands in the water in front of it (``PROBES_KM`` away, no land and no reef crossed) and looks every ``STEP_DEG`` degrees;
3. the **wide sea** is the water a ship reaches from offshore without a passage narrower than ``PASSAGE_KM``;
4. a look is **clear** when it goes ``CLEAR_KM`` without land and meets the wide sea within ``NEAR_KM``;
5. ``open``: ``OPEN_DEG`` degrees of clear looks at least, from the best of the probes;
6. ``sheltered``: no look at all meets the wide sea within ``NEAR_KM``, and no shore within ``NO_OPEN_KM`` of the beach is open (a pool behind
   a bar of sand does not shelter a beach of the ocean);
7. a look that crosses a reef of OpenStreetMap within ``CLEAR_KM`` (``REEFS``: the West Indies, La Réunion, Mayotte) is not clear; a beach
   that only reefs close is left without an answer, not called sheltered;
8. anything else has **no answer**: between the two, two shores that disagree, no shore near, no water in front.

Nothing is guessed: a client shows the waves of an ``open`` beach only (ADR 0131), and its tide there or where ADR 0139 says it holds.
"""

from __future__ import annotations

import gzip
import json
import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, Literal, Optional

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon, box, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import polygonize, unary_union
from shapely.strtree import STRtree

Exposure = Literal["open", "sheltered"]
Line = Sequence[tuple[float, float]]  # (lon, lat)

SHORE_KM = 0.3
NO_OPEN_KM = 0.5
ALSO_KM = 0.1  # a shore this much farther than the nearest one counts as well
SAME_SHORE_KM = 0.05
PROBES_KM = (0.08, 0.15, 0.3)
STEP_DEG = 5
CLEAR_KM = 20.0
NEAR_KM = 10.0
PASSAGE_KM = 3.0
OPEN_DEG = 45
ISLET_KM = 0.15  # a rock narrower than this closes nothing
OFFSHORE_KM2 = 500.0  # a piece of wide water smaller than this is not offshore
KM_PER_DEG = 111.195

# The IGN's limit stops at the borders: each end is joined to another across the neighbour's land, so that the land is a surface. The
# land of the neighbours themselves comes from ``app/data/countries.geojson.gz`` (``NEIGHBOURS``).
BORDERS: tuple[Line, ...] = (
    ((2.545364, 51.089152), (4, 49), (2, 46), (0.3, 42.9), (-1.5, 43.15), (-1.738622, 43.325739)),  # vie-privee-ok
    ((3.174709, 42.434984), (2.8, 42.5), (2.5, 43.6), (5.5, 45), (7.5, 44.2), (7.529932, 43.784261)),  # vie-privee-ok
    ((-54.250859, 5.890017), (-54.3, 3), (-51.6, 3), (-51.227961, 4.166396)),  # vie-privee-ok
    ((-63.014651, 18.05297), (-63.089142, 18.042057)),  # vie-privee-ok
    ((-63.13642, 18.050811), (-63.133953, 18.052316)),  # vie-privee-ok
    ((-61.0906, 14.600263), (-61.06, 14.63), (-61.040414, 14.604551)),  # vie-privee-ok
)
NEIGHBOURS = {"SX", "ES", "IT", "BE", "MC", "GB", "JE", "GG", "SR", "BR", "KN", "AI", "LC", "DM"}
COUNTRIES_FILE = Path(__file__).resolve().parents[1] / "app" / "data" / "countries.geojson.gz"

# South, west, north, east.
REEFS = ((14.2, -63.3, 18.3, -60.6), (-21.6, 55.0, -20.7, 56.0), (-13.2, 44.8, -12.4, 45.5))


def reefs_query(timeout_s: int) -> str:
    """The reefs of OpenStreetMap around the French islands that have some."""
    asked = "".join(f'nwr["natural"="reef"]({s},{w},{n},{e});' for s, w, n, e in REEFS)
    return f"[out:json][timeout:{timeout_s}];({asked});out geom;"


def reef_lines(elements: Iterable[dict[str, Any]]) -> list[Line]:
    """The outlines of the reefs of an answer of ``reefs_query``; a reef that is a point alone has none."""
    found: list[Line] = []
    for element in elements:
        for part in [element, *element.get("members", [])]:
            line = [(p["lon"], p["lat"]) for p in part.get("geometry", []) if p]
            if len(line) > 1:
                found.append(line)
    return found


def neighbours() -> list[BaseGeometry]:
    with gzip.open(COUNTRIES_FILE, "rt", encoding="utf-8") as handle:
        features = json.load(handle)["features"]
    return [shape(f["geometry"]) for f in features if f["properties"]["country"] in NEIGHBOURS]


def land_of(coast: Iterable[Line], borders: Iterable[Line] = BORDERS) -> list[Polygon]:
    """The land the coastline bounds. A surface inside an even number of others is land, inside an odd number water (a lagoon)."""
    rounded = [LineString([(round(x, 6), round(y, 6)) for x, y in line]) for line in [*coast, *borders]]
    faces = list(polygonize(shapely.get_parts(unary_union([line for line in rounded if line.length > 0]))))
    tree = STRtree([Polygon(face.exterior) for face in faces])
    inside, around = tree.query([face.representative_point() for face in faces], predicate="within")
    depth = np.bincount(inside[inside != around], minlength=len(faces))
    return [face for face, count in zip(faces, depth, strict=True) if count % 2 == 0]


def _polygons(geometry: BaseGeometry) -> list[Polygon]:
    return [part for part in shapely.get_parts(geometry) if part.geom_type == "Polygon"]


def _rings(polygons: Iterable[Polygon]) -> list[BaseGeometry]:
    return [ring for polygon in polygons for ring in (polygon.exterior, *polygon.interiors)]


def _segments(lines: Iterable[BaseGeometry]) -> np.ndarray:
    """``x1, y1, x2, y2`` of every segment of the lines."""
    pieces = [np.hstack([(at := shapely.get_coordinates(line))[:-1], at[1:]]) for line in lines]
    return np.concatenate(pieces) if pieces else np.empty((0, 4))


class _Sea:
    """The sea around one degree of latitude and longitude, in kilometres from its corner."""

    def __init__(
        self, corner: tuple[int, int], land: STRtree, others: list[BaseGeometry], reefs: list[BaseGeometry]
    ) -> None:
        self.lat, self.lon = corner
        self._x_km = KM_PER_DEG * math.cos(math.radians(self.lat + 0.5))
        frame = box(self.lon - 1, self.lat - 0.6, self.lon + 2, self.lat + 1.6)

        def cut(shapes: Iterable[BaseGeometry]) -> list[Polygon]:
            return [p for s in shapes for p in _polygons(self.km(shapely.make_valid(s).intersection(frame)))]

        near = land.geometries.take(land.query(frame, predicate="intersects"))
        own = [p for p in cut(near) if p.length / math.pi >= ISLET_KM]
        everything = own + cut(o for o in others if o.intersects(frame))
        self._land = STRtree(everything)
        self._shore = _segments(_rings(own))
        self._shore_lines = shapely.linestrings(self._shore.reshape(-1, 2, 2))
        self._shore_tree = STRtree(self._shore_lines)
        self._walls = _segments(ring.simplify(0.01) for ring in _rings(everything))
        self._reefs = _segments(self.km(r).simplify(0.01) for r in reefs if r.intersects(frame))
        self._reef_tree = STRtree(shapely.linestrings(self._reefs.reshape(-1, 2, 2)))

        # Water at least half a passage from any land, offshore, then grown back: a passage narrower than that lets nothing through.
        filled = unary_union([p.simplify(0.03).buffer(0) for p in everything])
        offshore = [
            p
            for p in _polygons(self.km(frame).difference(filled.buffer(PASSAGE_KM / 2, quad_segs=8)))
            if p.area >= OFFSHORE_KM2
        ]
        self._wide = unary_union(offshore).buffer(PASSAGE_KM / 2 + 0.02, quad_segs=8)
        shapely.prepare(self._wide)

        angles = np.radians(np.arange(0, 360, STEP_DEG))
        self._looks = np.c_[np.sin(angles), np.cos(angles)]

    def km(self, geometry: BaseGeometry) -> BaseGeometry:
        return shapely.transform(
            geometry, lambda at: np.c_[(at[:, 0] - self.lon) * self._x_km, (at[:, 1] - self.lat) * KM_PER_DEG]
        )

    def _reach(self, at: np.ndarray, walls: np.ndarray, far: float) -> np.ndarray:
        """How far each look goes from ``at`` before it meets a segment of ``walls`` (``far`` at most)."""
        x1, y1, x2, y2 = (walls - np.tile(at, 2)).T
        close = (
            (np.minimum(x1, x2) < far)
            & (np.maximum(x1, x2) > -far)
            & (np.minimum(y1, y2) < far)
            & (np.maximum(y1, y2) > -far)
        )
        x1, y1, x2, y2 = x1[close], y1[close], x2[close], y2[close]
        reach = np.full(len(self._looks), far)
        for i, (ux, uy) in enumerate(self._looks):
            side1, side2 = ux * y1 - uy * x1, ux * y2 - uy * x2
            cross = (side1 < 0) != (side2 < 0)
            part = side1[cross] / (side1[cross] - side2[cross])
            ahead = x1[cross] * ux + y1[cross] * uy
            ahead += part * ((x2 - x1)[cross] * ux + (y2 - y1)[cross] * uy)
            reach[i] = min([far, *ahead[ahead > 0]])
        return reach

    def _look(self, at: np.ndarray) -> tuple[int, int]:
        """The degrees of clear looks, and those of the looks that meet the wide sea."""
        reach = self._reach(at, self._walls, CLEAR_KM)
        along = np.arange(0, NEAR_KM + 0.01, 0.1)
        x, y = at[0] + self._looks[:, :1] * along, at[1] + self._looks[:, 1:] * along
        meets = (shapely.contains_xy(self._wide, x.ravel(), y.ravel()).reshape(x.shape) & (along < reach[:, None])).any(
            axis=1
        )
        clear = meets & (reach >= CLEAR_KM) & (self._reach(at, self._reefs, CLEAR_KM) >= CLEAR_KM)
        return int(clear.sum()) * STEP_DEG, int(meets.sum()) * STEP_DEG

    def _dry(self, at: np.ndarray) -> bool:
        return len(self._land.query(Point(at), predicate="intersects")) > 0

    def _from_shore(self, foot: np.ndarray, segment: int) -> Optional[tuple[int, int]]:
        """The best look from the water in front of a point of the shore; ``None`` when there is no water there."""
        x1, y1, x2, y2 = self._shore[segment]
        across = np.array([y2 - y1, x1 - x2]) / math.hypot(x2 - x1, y2 - y1)
        best: Optional[tuple[int, int]] = None
        for side in (across, -across):
            if self._dry(foot + side * 0.01):
                continue
            for away in PROBES_KM:
                at = foot + side * away
                way = LineString([foot + side * 0.004, at])
                if len(self._shore_tree.query(way, predicate="intersects")) or self._dry(at):
                    break
                if len(self._reef_tree.query(way, predicate="intersects")):
                    # The water beyond a reef is not that of the beach; and what only a reef closes is not sheltered.
                    clear, meets = best or (0, 0)
                    best = clear, max(meets, STEP_DEG)
                    break
                best = max(best or (0, 0), self._look(at))
        return best

    def exposure(self, lat: float, lon: float, shore_km: float = SHORE_KM) -> Optional[Exposure]:
        at = self.km(Point(lon, lat))
        near = self._shore_tree.query(at.buffer(max(shore_km + ALSO_KM, NO_OPEN_KM)), predicate="intersects")
        away = shapely.distance(self._shore_lines[near], at)
        if not len(near) or away.min() > shore_km:
            return None
        feet: list[Point] = []
        found: list[Optional[Exposure]] = []
        order = np.lexsort((near, np.round(away, 4)))  # the same order on every machine
        for index in order:
            # A sheltered shore is believed once every shore around has been looked at.
            limit = max(away.min() + ALSO_KM, NO_OPEN_KM) if found[:1] == ["sheltered"] else away.min() + ALSO_KM
            if away[index] > limit:
                break
            line = self._shore_lines[near[index]]
            foot = line.interpolate(line.project(at))
            if any(foot.distance(other) < SAME_SHORE_KM for other in feet):
                continue
            feet.append(foot)
            # Two segments meet at a corner of the shore: one looks out from both.
            sides = near[np.abs(away - away[index]) < 1e-4]
            sides = sides[shapely.distance(self._shore_lines[sides], foot) < 1e-4]
            looks = [self._from_shore(np.array([foot.x, foot.y]), int(side)) for side in sides]
            seen = max((look for look in looks if look is not None), default=None)
            if seen is not None:
                found.append("open" if seen[0] >= OPEN_DEG else "sheltered" if seen[1] == 0 else None)
        if not found or {"open", "sheltered"} <= set(found):
            return None
        return found[0]


def exposures(
    beaches: Sequence[tuple[float, float, float]],
    coast: Iterable[Line],
    reefs: Iterable[Line] = (),
    borders: Iterable[Line] = BORDERS,
    others: Optional[list[BaseGeometry]] = None,
) -> list[Optional[Exposure]]:
    """The exposure of each beach by the sea (latitude, longitude, how far its shore may be in kilometres), in their order."""
    land = STRtree(land_of(coast, borders))
    abroad = neighbours() if others is None else others
    reef_shapes: list[BaseGeometry] = [LineString(line) for line in reefs]
    places: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i, (lat, lon, _) in enumerate(beaches):
        places[(math.floor(lat), math.floor(lon))].append(i)
    answer: list[Optional[Exposure]] = [None] * len(beaches)
    for corner, inside in sorted(places.items()):
        sea = _Sea(corner, land, abroad, reef_shapes)
        for i in inside:
            answer[i] = sea.exposure(*beaches[i])
    return answer

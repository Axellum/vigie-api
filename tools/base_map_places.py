"""The places the base map of the site names, read from its tiles, and the cells of them to add to the list of towns (ADR 0090).

The maps of the site draw a pill per town the base map names in view, and read the weather of its cell from ``GET /v1/towns/weather``
when the list holds the cell, from ``GET /v1/points`` when it does not (``towns.json`` of the site). The list of ADR 0052 is the
communes of France of 10,000 inhabitants and Natural Earth's main places: of the 42 cells a view of France asks, 22 are in it. This
module finds the cells the map asks that the list lacks, and which of them are worth a place in a read that has a ceiling.

What is read: the ``place`` layer of the tiles of the site's own base map (``/data/basemap/<date>/light/{z}/{x}/{y}.pbf``, the tiles of
OpenFreeMap, data © OpenStreetMap contributors, pruned by ``scripts/build-basemap.mjs`` of vigie-web): the whole world up to zoom 5,
metropolitan France and the overseas departments up to zoom 8 (``src/lib/basemap-coverage.json``). Beyond those zooms the site reads
OpenFreeMap's own tiles, which this tool does not read: a place only they name is left to ``GET /v1/points``.

Which cells: the views a visitor opens are replayed offline, the way ``townMarkers.ts`` of the site picks the towns of a view (the class
and the zoom from which the map names it, the most important first, a pill whose box would touch a kept one left out, 95 at most).
A cell that holds a pill in many of the views is worth more than one that holds a pill in a few. The cells of the list are left as
they are; the cells that are missing are taken best first, until the read would need one more batch than ``MAX_BATCHES``.
Nothing is read from the Internet but the tiles, once, when the tool is run.
"""

from __future__ import annotations

import hashlib
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Optional

import httpx

# What the base map holds, as ``src/lib/basemap-coverage.json`` of vigie-web says (checked by the count of tiles of its manifest).
WORLD_MAX_ZOOM = 5
FRANCE_MAX_ZOOM = 8
FRANCE_BOXES: dict[str, tuple[float, float, float, float]] = {  # west, south, east, north
    "metropole": (-5.6, 41.2, 9.9, 51.3),
    "guadeloupe": (-63.2, 15.8, -60.9, 18.2),
    "martinique": (-61.3, 14.3, -60.7, 14.95),
    "guyane": (-54.7, 2.1, -51.5, 5.9),
    "reunion": (55.1, -21.45, 55.9, -20.8),
    "mayotte": (44.9, -13.1, 45.35, -12.6),
}
TILE_COUNT = 1586  # the tiles of the base map (one theme); the manifest of the folder says so

# From ``townMarkers.ts`` of the site: the zoom from which the map names each kind of place, and the order of a view's pills.
FROM_ZOOM = {"city": 3.0, "town": 5.0, "village": 6.5}
CLASS_ORDER = {"city": 0, "town": 1, "village": 2}
TOWNS_IN_VIEW = 95
PILL_H = 38
POINT_FROM_BOTTOM = 7
PILL_MIN_W, PILL_MAX_W, PILL_LETTER_W, PILL_PAD = 54, 126, 5.6, 6
VIEWPORT = (1440, 900)  # px: a desktop window, the one the bench of the site uses (a phone shows fewer pills)

USER_AGENT = "vigie-api build_towns (https://github.com/Axellum/vigie-api)"


# ---------------------------------------------------------------------------------------------------------------- the tiles


def _box_tiles(box: tuple[float, float, float, float], z: int) -> Iterator[tuple[int, int]]:
    """The tiles of a box at a zoom, the way ``tilesOf`` of ``scripts/build-basemap.mjs`` counts them."""
    west, south, east, north = box
    n = 2**z

    def x_of(lon: float) -> int:
        return min(n - 1, max(0, math.floor((lon + 180) / 360 * n)))

    def y_of(lat: float) -> int:
        r = math.radians(lat)
        return min(n - 1, max(0, math.floor((1 - math.log(math.tan(r) + 1 / math.cos(r)) / math.pi) / 2 * n)))

    for x in range(x_of(west), x_of(east) + 1):
        for y in range(y_of(north), y_of(south) + 1):
            yield x, y


def tile_list() -> list[tuple[int, int, int]]:
    """Every tile of the base map as ``(z, x, y)``, without repeats, in the order ``build-basemap.mjs`` lists them."""
    seen: set[tuple[int, int, int]] = set()
    out: list[tuple[int, int, int]] = []

    def add(z: int, x: int, y: int) -> None:
        if (z, x, y) not in seen:
            seen.add((z, x, y))
            out.append((z, x, y))

    for z in range(WORLD_MAX_ZOOM + 1):
        for x in range(2**z):
            for y in range(2**z):
                add(z, x, y)
    for z in range(WORLD_MAX_ZOOM + 1, FRANCE_MAX_ZOOM + 1):
        for box in FRANCE_BOXES.values():
            for x, y in _box_tiles(box, z):
                add(z, x, y)
    return out


def download_tiles(base_url: str, cache_dir: Path, tiles: Optional[list[tuple[int, int, int]]] = None) -> Path:
    """Download the tiles into ``cache_dir`` (one file each; a tile already there is kept), one request at a time."""
    tiles = tile_list() if tiles is None else tiles
    todo = [t for t in tiles if not _tile_path(cache_dir, *t).exists()]
    if not todo:
        return cache_dir
    print(f"downloading {len(todo)} tiles of {base_url}", file=sys.stderr)
    with httpx.Client(timeout=60.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
        for z, x, y in todo:
            response = client.get(f"{base_url}/{z}/{x}/{y}.pbf")
            if response.status_code == 404:  # an empty tile is not served: it holds no place
                continue
            response.raise_for_status()
            path = _tile_path(cache_dir, z, x, y)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(response.content)
    return cache_dir


def _tile_path(cache_dir: Path, z: int, x: int, y: int) -> Path:
    return cache_dir / str(z) / str(x) / f"{y}.pbf"


def tiles_digest(cache_dir: Path, tiles: Optional[list[tuple[int, int, int]]] = None) -> str:
    """One SHA-256 for the whole set: of the lines ``z/x/y <sha256 of the tile>``, sorted (a tile that is absent is not listed)."""
    lines = []
    for z, x, y in tile_list() if tiles is None else tiles:
        path = _tile_path(cache_dir, z, x, y)
        if path.exists():
            lines.append(f"{z}/{x}/{y} {hashlib.sha256(path.read_bytes()).hexdigest()}")
    return hashlib.sha256("\n".join(sorted(lines)).encode()).hexdigest()


# --------------------------------------------------------------------------------------------- the place layer of a tile


def _varint(buf: bytes, i: int) -> tuple[int, int]:
    shift = 0
    result = 0
    while True:
        byte = buf[i]
        i += 1
        result |= (byte & 0x7F) << shift
        if byte < 0x80:
            return result, i
        shift += 7


def _fields(buf: bytes) -> Iterator[tuple[int, Any]]:
    """The fields of a protocol buffer message as ``(number, value)``: an int for a varint, bytes for the rest."""
    i = 0
    while i < len(buf):
        key, i = _varint(buf, i)
        number, wire = key >> 3, key & 7
        if wire == 0:
            value, i = _varint(buf, i)
        elif wire == 2:
            size, i = _varint(buf, i)
            value = buf[i : i + size]
            i += size
        elif wire == 1:
            value = buf[i : i + 8]
            i += 8
        elif wire == 5:
            value = buf[i : i + 4]
            i += 4
        else:
            raise ValueError(f"unsupported wire type {wire}")
        yield number, value


def _unzigzag(n: int) -> int:
    return (n >> 1) ^ -(n & 1)


def _packed(buf: bytes) -> Iterator[int]:
    i = 0
    while i < len(buf):
        value, i = _varint(buf, i)
        yield value


def _value(buf: bytes) -> Any:
    """A value of a layer's table: a string, a number or a boolean (the other kinds give ``None``)."""
    for number, raw in _fields(buf):
        if number == 1:
            return raw.decode("utf-8")
        if number in (4, 5):
            return raw
        if number == 6:
            return _unzigzag(raw)
        if number == 7:
            return bool(raw)
    return None


@dataclass(frozen=True)
class Place:
    """A town, a city or a village of the base map: where it is drawn and what the map says of it."""

    id: int
    cls: str
    name: str
    name_en: Optional[str]
    name_latin: Optional[str]
    name_fr: Optional[str]
    rank: Optional[int]
    capital: Optional[int]
    lat: float
    lon: float

    @property
    def order(self) -> float:
        """The order of the site's pills: the capitals, then the cities, the towns, the villages, each by its rank."""
        rank = self.rank if self.rank is not None else 99
        return (0 if self.capital == 2 else 1) * 1e6 + CLASS_ORDER[self.cls] * 1e4 + rank * 10


def read_places(tile: bytes, z: int, x: int, y: int) -> list[Place]:
    """The cities, towns and villages of the ``place`` layer of a tile (the other kinds of place, the other layers and the lines
    and the areas are left out), with their position."""
    places: list[Place] = []
    for number, layer in _fields(tile):
        if number != 3:
            continue
        name = ""
        keys: list[str] = []
        values: list[Any] = []
        features: list[bytes] = []
        extent = 4096
        for lnumber, lvalue in _fields(layer):
            if lnumber == 1:
                name = lvalue.decode("utf-8")
            elif lnumber == 2:
                features.append(lvalue)
            elif lnumber == 3:
                keys.append(lvalue.decode("utf-8"))
            elif lnumber == 4:
                values.append(_value(lvalue))
            elif lnumber == 5:
                extent = lvalue
        if name != "place":
            continue
        for feature in features:
            fid = 0
            ftype = 0
            tags: list[int] = []
            geometry: list[int] = []
            for fnumber, fvalue in _fields(feature):
                if fnumber == 1:
                    fid = fvalue
                elif fnumber == 2:
                    tags = list(_packed(fvalue))
                elif fnumber == 3:
                    ftype = fvalue
                elif fnumber == 4:
                    geometry = list(_packed(fvalue))
            if ftype != 1 or len(geometry) < 3 or geometry[0] & 7 != 1:
                continue  # not a point
            props = {keys[tags[i]]: values[tags[i + 1]] for i in range(0, len(tags) - 1, 2)}
            cls = props.get("class")
            label = props.get("name")
            if cls not in FROM_ZOOM or not isinstance(label, str) or not label:
                continue
            px, py = _unzigzag(geometry[1]), _unzigzag(geometry[2])
            n = 2**z
            lon = (x + px / extent) / n * 360 - 180
            lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + py / extent) / n))))

            def text(key: str, props: dict[str, Any] = props) -> Optional[str]:
                value = props.get(key)
                return value if isinstance(value, str) and value else None

            def whole(key: str, props: dict[str, Any] = props) -> Optional[int]:
                value = props.get(key)
                return value if isinstance(value, int) and not isinstance(value, bool) else None

            places.append(
                Place(fid, cls, label, text("name_en"), text("name:latin"), text("name:fr"), whole("rank"), whole("capital"), lat, lon)
            )
    return places


def read_all(cache_dir: Path, tiles: Optional[list[tuple[int, int, int]]] = None) -> dict[int, dict[int, Place]]:
    """The places of every tile, by zoom of the tile then by id (a place is in the tile of each zoom and in the neighbours of its
    tile: the first one found stays)."""
    by_zoom: dict[int, dict[int, Place]] = {}
    for z, x, y in tile_list() if tiles is None else tiles:
        path = _tile_path(cache_dir, z, x, y)
        if not path.exists():
            continue
        data = path.read_bytes()
        for place in read_places(data, z, x, y):
            by_zoom.setdefault(z, {}).setdefault(place.id, place)
    return by_zoom


# ------------------------------------------------------------------------------------------------------ views of the site


def _world_px(lat: float, lon: float, zoom: float) -> tuple[float, float]:
    size = 512 * 2**zoom
    x = (lon + 180) / 360 * size
    y = (0.5 - math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) / (2 * math.pi)) * size
    return x, y


def _in_france_tiles(lat: float, lon: float) -> bool:
    return any(w <= lon <= e and s <= lat <= n for w, s, e, n in FRANCE_BOXES.values())


def _pill_width(name: str) -> float:
    return max(PILL_MIN_W, min(PILL_MAX_W, len(name) * PILL_LETTER_W + PILL_PAD))


def _frange(start: float, stop: float, step: float) -> Iterator[float]:
    value = start
    while value <= stop + 1e-9:
        yield round(value, 4)
        value += step


def views() -> list[tuple[str, float, float, float]]:
    """The views replayed, as ``(family, lat, lon, zoom)``. France: every 0.75 x 1 degree of the base map's France, from the zoom of the
    country (5) to a town's (8.5). Europe: every 3 x 4 degrees, from a continent (3) to a country (5.5). The rest of the world, three
    zooms, every 6 x 8 degrees. They are the ways a visitor of the site goes round its map first; not what visitors did (nothing of
    them is measured)."""
    out: list[tuple[str, float, float, float]] = []
    for lat in _frange(41.5, 51.0, 0.75):
        for lon in _frange(-5.0, 9.5, 1.0):
            if _in_france_tiles(lat, lon):
                out.extend(("france", lat, lon, z) for z in _frange(5.0, 8.5, 0.5))
    for lat in _frange(36, 68, 3):
        for lon in _frange(-10, 40, 4):
            out.extend(("europe", lat, lon, z) for z in _frange(3.0, 5.5, 0.5))
    for lat in _frange(-50, 60, 6):
        for lon in _frange(-170, 170, 8):
            if -12 <= lon <= 42 and 34 <= lat <= 70:
                continue
            out.extend(("world", lat, lon, z) for z in (3.0, 4.0, 5.0))
    return out


class Replay:
    """The pills of a view, picked the way ``TownMarkers.inView`` of the site picks them."""

    def __init__(self, by_zoom: dict[int, dict[int, Place]]) -> None:
        self._by_zoom = {z: sorted(places.values(), key=lambda p: (p.order, p.name, p.id)) for z, places in by_zoom.items()}
        self.places = len({place.id for places in by_zoom.values() for place in places.values()})
        self._projected: dict[tuple[int, float], list[tuple[Place, float, float]]] = {}

    def _projection(self, tile_zoom: int, zoom: float) -> list[tuple[Place, float, float]]:
        key = (tile_zoom, zoom)
        if key not in self._projected:
            self._projected[key] = [
                (p, *_world_px(p.lat, p.lon, zoom)) for p in self._by_zoom.get(tile_zoom, []) if zoom >= FROM_ZOOM[p.cls]
            ]
        return self._projected[key]

    def pills(self, lat: float, lon: float, zoom: float) -> list[Place]:
        tile_zoom = min(math.floor(zoom), FRANCE_MAX_ZOOM)
        if tile_zoom > WORLD_MAX_ZOOM and not _in_france_tiles(lat, lon):
            tile_zoom = WORLD_MAX_ZOOM  # beyond the tiles of the base map the site reads OpenFreeMap's: the zoom 5 places stand in
        width, height = VIEWPORT
        cx, cy = _world_px(lat, lon, zoom)
        kept: list[tuple[float, float, float, float]] = []
        out: list[Place] = []
        for place, wx, wy in self._projection(tile_zoom, zoom):  # already in the order of the pills
            x = wx - cx + width / 2
            y = wy - cy + height / 2
            if x < 0 or y < PILL_H or x > width or y > height:
                continue
            half = _pill_width(place.name) / 2
            box = (x - half, y + POINT_FROM_BOTTOM - PILL_H, x + half, y + POINT_FROM_BOTTOM)
            if any(box[0] < k[2] and k[0] < box[2] and box[1] < k[3] and k[1] < box[3] for k in kept):
                continue
            kept.append(box)
            out.append(place)
            if len(out) >= TOWNS_IN_VIEW:
                break
        return out


# -------------------------------------------------------------------------------------------------------- the cells to add


@dataclass(frozen=True)
class Candidate:
    """A cell the list lacks: the place that stands for it (the first of the pills that fell in it) and how many views gave it a pill."""

    cell: tuple[float, float]
    place: Place
    score: int


def score_cells(
    replay: Replay, cell_of: Callable[[float, float], tuple[float, float]], family_views: Optional[list[tuple[str, float, float, float]]] = None
) -> tuple[dict[tuple[float, float], int], dict[tuple[float, float], Place], list[tuple[str, list[tuple[float, float]]]]]:
    """For each cell, in how many views a pill falls in it; the place that stands for it; and the cells of every view."""
    score: dict[tuple[float, float], int] = {}
    stands_for: dict[tuple[float, float], Place] = {}
    per_view: list[tuple[str, list[tuple[float, float]]]] = []
    for family, lat, lon, zoom in views() if family_views is None else family_views:
        cells = []
        for place in replay.pills(lat, lon, zoom):
            cell = cell_of(place.lat, place.lon)
            cells.append(cell)
            if cell not in stands_for or (place.order, place.name, place.id) < (stands_for[cell].order, stands_for[cell].name, stands_for[cell].id):
                stands_for[cell] = place
        per_view.append((family, cells))
        for cell in set(cells):
            score[cell] = score.get(cell, 0) + 1
    return score, stands_for, per_view


def batches_needed(counts: dict[str, int], batch_size: int) -> int:
    """The requests one read of the list takes: ``batch_size`` places a request, a source at a time (see ``towns_weather.py``)."""
    return sum(math.ceil(n / batch_size) for n in counts.values())


def choose(
    candidates: Iterable[Candidate],
    held: dict[str, int],
    source_of: Callable[[float, float], str],
    batch_size: int,
    max_batches: int,
) -> list[Candidate]:
    """The cells to add, best first: a cell is taken unless its source would need a batch more than the ceiling allows (the next
    one, of the other source, may still fit). ``held`` is how many cells each source reads already."""
    counts = dict(held)
    chosen: list[Candidate] = []
    for candidate in sorted(candidates, key=lambda c: (-c.score, c.place.order, c.place.name, c.place.id)):
        source = source_of(*candidate.cell)
        counts[source] = counts.get(source, 0) + 1
        if batches_needed(counts, batch_size) > max_batches:
            counts[source] -= 1
            continue
        chosen.append(candidate)
    return chosen

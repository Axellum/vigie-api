"""The places of the site's base map added to the list of towns (``tools/base_map_places.py``, ``tools/build_towns.py``, ADR 0090).

The tiles are written by the test (a protocol buffer of the ``place`` layer, a handful of features), so that what is checked is the
*logic*: the tile is read the way the site's tiles are, the views are replayed the way ``townMarkers.ts`` picks the pills, the cells are
taken best first within the ceiling of requests. The list the API ships is checked at the end: its rows before the places of the
base map are the ones of ADR 0052, the places come after, and one read of it fits the ceiling.
"""

from __future__ import annotations

import gzip
import json
import math
from pathlib import Path
from typing import Any, Optional

import httpx
import pytest

from app.collectors.budget import QUOTAS, Limit, Quota
from app.collectors.grid import snap_to_grid
from app.services import towns_weather as tw
from tools import base_map_places as bm
from tools import build_towns as tool

# ----------------------------------------------------------------------------------------------- a tile written by hand


def varint(n: int) -> bytes:
    out = bytearray()
    while True:
        low = n & 0x7F
        n >>= 7
        if n:
            out.append(low | 0x80)
        else:
            out.append(low)
            return bytes(out)


def key(number: int, wire: int) -> bytes:
    return varint(number << 3 | wire)


def length_delimited(number: int, data: bytes) -> bytes:
    return key(number, 2) + varint(len(data)) + data


def varint_field(number: int, value: int) -> bytes:
    return key(number, 0) + varint(value)


def zigzag(n: int) -> int:
    return (n << 1) ^ (n >> 63)


def tile_point(lat: float, lon: float, z: int) -> tuple[int, int, int, int]:
    """The tile of a position at a zoom and the position inside it, in the 4096 units of the tile."""
    n = 2**z
    xw = (lon + 180) / 360 * n
    yw = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    x, y = math.floor(xw), math.floor(yw)
    return x, y, round((xw - x) * 4096), round((yw - y) * 4096)


def feature(fid: int, props: dict[str, Any], px: int, py: int, keys: list[str], values: list[Any], kind: int = 1) -> bytes:
    tags = bytearray()
    for name, value in props.items():
        if name not in keys:
            keys.append(name)
        if value not in values:
            values.append(value)
        tags += varint(keys.index(name)) + varint(values.index(value))
    geometry = varint(1 | 1 << 3) + varint(zigzag(px)) + varint(zigzag(py))  # MoveTo, once
    return varint_field(1, fid) + length_delimited(2, bytes(tags)) + varint_field(3, kind) + length_delimited(4, geometry)


def tile_of(name: str, rows: list[tuple[int, dict[str, Any], int, int, int]]) -> bytes:
    """A tile with one layer: rows are ``(id, properties, px, py, geometry type)``."""
    keys: list[str] = []
    values: list[Any] = []
    features = [feature(fid, props, px, py, keys, values, kind) for fid, props, px, py, kind in rows]
    layer = length_delimited(1, name.encode()) + b"".join(length_delimited(2, f) for f in features)
    layer += b"".join(length_delimited(3, k.encode()) for k in keys)
    for value in values:
        raw = length_delimited(1, value.encode()) if isinstance(value, str) else varint_field(5, value)
        layer += length_delimited(4, raw)
    layer += varint_field(5, 4096) + varint_field(15, 2)
    return length_delimited(3, layer)


def write_tile(root: Path, z: int, x: int, y: int, data: bytes) -> None:
    path = root / str(z) / str(x) / f"{y}.pbf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


# ================================================================================================ reading a tile


def test_a_tile_gives_the_cities_towns_and_villages_with_their_position_and_names() -> None:
    z = 5
    x, y, px, py = tile_point(51.507, -0.129, z)
    rows = [
        (1077751, {"class": "city", "name": "London", "name:fr": "Londres", "name_en": "London", "rank": 1, "capital": 2}, px, py, 1),
        (2, {"class": "town", "name": "Slough", "rank": 7}, px + 40, py + 40, 1),
        (3, {"class": "village", "name": "Hamlet"}, px + 80, py + 80, 1),
        (4, {"class": "country", "name": "United Kingdom"}, px, py, 1),  # not a town
        (5, {"class": "city"}, px, py, 1),  # no name
        (6, {"class": "city", "name": "A line"}, px, py, 2),  # not a point
    ]
    places = bm.read_places(tile_of("place", rows) + tile_of("water", [(9, {"class": "lake", "name": "Lake"}, 0, 0, 1)]), z, x, y)
    assert [p.name for p in places] == ["London", "Slough", "Hamlet"]
    london = places[0]
    assert (london.id, london.cls, london.name_fr, london.name_en, london.rank, london.capital) == (1077751, "city", "Londres", "London", 1, 2)
    assert abs(london.lat - 51.507) < 0.003 and abs(london.lon + 0.129) < 0.003  # a tile of zoom 5 holds a point to about 300 m
    assert places[1].rank == 7 and places[1].name_fr is None and places[1].capital is None
    assert [p.order for p in places] == [0 * 1e6 + 0 + 10, 1e6 + 1e4 + 70, 1e6 + 2e4 + 990]  # capital first, then the class, then the rank


def test_the_tiles_of_the_base_map_are_the_1586_of_its_manifest() -> None:
    tiles = bm.tile_list()
    assert len(tiles) == bm.TILE_COUNT == 1586 and len(set(tiles)) == len(tiles)
    by_zoom = {z: sum(1 for t in tiles if t[0] == z) for z in range(9)}
    assert [by_zoom[z] for z in range(6)] == [1, 4, 16, 64, 256, 1024]  # the world up to zoom 5
    assert by_zoom[6] + by_zoom[7] + by_zoom[8] == 18 + 49 + 154  # France and the overseas departments up to zoom 8


def test_download_keeps_the_tiles_it_has_and_skips_an_empty_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        return httpx.Response(404) if request.url.path.endswith("/1/0/1.pbf") else httpx.Response(200, content=b"tile " + request.url.path.encode())

    real = httpx.Client
    monkeypatch.setattr(bm.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    tiles = [(0, 0, 0), (1, 0, 0), (1, 0, 1)]
    write_tile(tmp_path, 0, 0, 0, b"already there")
    bm.download_tiles("https://base.example/light", tmp_path, tiles)
    assert asked == ["/light/1/0/0.pbf", "/light/1/0/1.pbf"]  # the one it had is not asked again
    assert (tmp_path / "0/0/0.pbf").read_bytes() == b"already there"
    assert (tmp_path / "1/0/0.pbf").read_bytes() == b"tile /light/1/0/0.pbf" and not (tmp_path / "1/0/1.pbf").exists()
    first = bm.tiles_digest(tmp_path, tiles)
    assert first == bm.tiles_digest(tmp_path, tiles)
    write_tile(tmp_path, 1, 0, 0, b"another")
    assert bm.tiles_digest(tmp_path, tiles) != first


# =============================================================================================== replaying the views


def place(pid: int, cls: str, name: str, lat: float, lon: float, rank: Optional[int] = None, capital: Optional[int] = None) -> bm.Place:
    return bm.Place(pid, cls, name, None, None, None, rank, capital, lat, lon)


def replay_of(places: list[bm.Place], zoom: int = 5) -> bm.Replay:
    return bm.Replay({zoom: {p.id: p for p in places}})


def test_a_view_keeps_the_most_important_town_and_drops_the_one_whose_box_touches_it() -> None:
    a = place(1, "town", "Aaa", 48.0, 2.0, rank=9)
    b = place(2, "city", "Bbb", 48.0, 2.001, rank=5)  # the same spot: the city wins, the town's pill would touch it
    c = place(3, "town", "Ccc", 46.0, 2.0, rank=9)  # far enough
    pills = replay_of([a, b, c]).pills(47.0, 2.0, 5.5)
    assert [p.name for p in pills] == ["Bbb", "Ccc"]


def test_a_village_is_named_from_zoom_six_and_a_half_and_a_capital_comes_first() -> None:
    village = place(1, "village", "Vv", 47.0, 2.0)
    capital = place(2, "city", "Cap", 47.0, 2.0005, rank=3, capital=2)
    replay = bm.Replay({6: {1: village, 2: capital}})
    assert [p.name for p in replay.pills(47.0, 2.0, 6.0)] == ["Cap"]
    assert [p.name for p in replay.pills(47.0, 2.0, 6.5)] == ["Cap"]  # the capital still hides the village's pill
    only_village = bm.Replay({6: {1: village}})
    assert only_village.pills(47.0, 2.0, 6.4) == [] and [p.name for p in only_village.pills(47.0, 2.0, 6.5)] == ["Vv"]


def test_a_town_outside_the_window_or_under_its_top_edge_has_no_pill_and_a_view_holds_95_at_most() -> None:
    spread = [place(100 + i * 100 + j, "town", f"T{i}x{j}", 40 + i * 0.4, -10 + j * 0.9, rank=10) for i in range(30) for j in range(30)]
    pills = replay_of(spread).pills(47.0, 2.0, 5.0)
    assert 0 < len(pills) <= bm.TOWNS_IN_VIEW
    assert replay_of([place(1, "town", "Far", 10.0, 100.0)]).pills(47.0, 2.0, 5.0) == []


def test_beyond_the_zoom_of_the_tiles_outside_france_the_places_of_zoom_five_stand_in() -> None:
    tokyo = place(1, "town", "Tokyo", 35.7, 139.7)
    replay = replay_of([tokyo], zoom=5)
    assert [p.name for p in replay.pills(35.7, 139.7, 7.5)] == ["Tokyo"]  # no tile of zoom 7 over Japan in the base map
    assert bm.views() and {family for family, *_ in bm.views()} == {"france", "europe", "world"}


# ====================================================================================================== the budget


def test_the_cells_are_taken_best_first_and_a_cell_that_needs_one_batch_more_is_passed_over() -> None:
    def source_of(lat: float, lon: float) -> str:
        return "gateway" if lat > 0 else "self-hosted"

    dummy = place(1, "city", "X", 0.0, 0.0)

    def cand(lat: float, score: int) -> bm.Candidate:
        return bm.Candidate((lat, 0.0), dummy, score)

    # Everything fits: the best come first, whatever the order they were given in.
    fitting = bm.choose([cand(1.0, 10), cand(2.0, 30), cand(-1.0, 20)], {}, source_of, batch_size=10, max_batches=5)
    assert [c.score for c in fitting] == [30, 20, 10]
    # Batches of 2 places, 2 requests allowed, and 2 + 1 places read already: that is 1 + 1 request. A third place of the gateway would
    # need a second request of its own (3 places): passed over, however good; the self-hosted one (2 places, still one request) fits;
    # the next of the self-hosted (3 places) would need one more: passed over too.
    chosen = bm.choose([cand(1.0, 100), cand(2.0, 99), cand(-1.0, 60), cand(-2.0, 50)], {"gateway": 2, "self-hosted": 1}, source_of, 2, 2)
    assert [c.cell for c in chosen] == [(-1.0, 0.0)]
    assert bm.batches_needed({"gateway": 2, "self-hosted": 2}, 2) == 2


def test_a_read_may_take_what_the_ceiling_leaves_the_reads_of_an_hour_and_one_more(monkeypatch: pytest.MonkeyPatch) -> None:
    # 170 an hour held to 90 %: 153, over the two reads of an hour and one more (ADR 0089, third change; the ceiling of ADR 0095). It was
    # 40 at 135 an hour, and 24 with four reads an hour at the same ceiling.
    assert tool.max_batches_a_read() == 51
    monkeypatch.setitem(QUOTAS, "towns_weather", Quota("vigie-towns-weather", (Limit(3600, 135),), "https://example.test"))
    assert tool.max_batches_a_read() == 40  # the ceiling before ADR 0095: the beaches and ski areas did not fit it
    monkeypatch.setitem(QUOTAS, "towns_weather", Quota("vigie-towns-weather", (Limit(3600, 120),), "https://example.test"))
    assert tool.max_batches_a_read() == 36  # the ceiling of 120 an hour: 108 over three reads
    assert tw.REFRESH_S == 1800  # the two reads of an hour are what the division counts


# ======================================================================== the tool, on a tile and a list written by hand


def test_a_place_the_list_lacks_is_added_with_its_country_and_one_the_list_has_is_not(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    z = 5
    paris = (48.8566, 2.3522)
    lille = (50.6292, 3.0573)
    x1, y1, px1, py1 = tile_point(*paris, z)
    x2, y2, px2, py2 = tile_point(*lille, z)
    tiles = tmp_path / "tiles"
    by_tile: dict[tuple[int, int], list[tuple[int, dict[str, Any], int, int, int]]] = {}
    by_tile.setdefault((x1, y1), []).append((10, {"class": "city", "name": "Paris", "name_en": "Paris", "rank": 1, "capital": 2}, px1, py1, 1))
    by_tile.setdefault((x2, y2), []).append((20, {"class": "city", "name": "Lille", "name:fr": "Lille", "name_en": "Lille", "rank": 4}, px2, py2, 1))
    for (x, y), rows in by_tile.items():
        write_tile(tiles, z, x, y, tile_of("place", rows))
    monkeypatch.setattr(bm, "views", lambda: [("france", 49.5, 2.7, 5.5), ("france", 49.0, 2.5, 6.0)])
    # the list holds Paris (at the cell the map asks) and not Lille
    held = [{"id": "fr-75056", "name": "Paris", "name_fr": None, "country": "FR", "lat": 48.8566, "lon": 2.3522, "population": 2_000_000}]
    rows, report = tool.base_map_towns(tiles, held, max_batches=24)
    assert [r["name"] for r in rows] == ["Lille"]
    lille_row = rows[0]
    assert lille_row["id"] == "bm-20" and lille_row["country"] == "FR" and lille_row["population"] is None and lille_row["name_fr"] is None
    assert snap_to_grid(lille_row["lat"], lille_row["lon"], 0.05) == snap_to_grid(*lille, 0.05)  # the row sits in the cell the map asks
    assert report["cells_added"] == 1 and report["cells_after"] == 2 and report["cells_before"] == 1


# ===================================================================================================== the shipped list


def test_the_shipped_list_keeps_the_towns_of_adr_0052_and_adds_the_places_of_the_base_map_after_them() -> None:
    rows = tw.load_towns()
    towns = tuple(t for t in rows if t.kind == tw.KIND_TOWN)
    assert rows[: len(towns)] == towns  # the beaches and the ski areas come after every town (ADR 0095)
    first_map = next(i for i, t in enumerate(towns) if t.id.startswith("bm-"))
    assert all(t.id.startswith("bm-") for t in towns[first_map:]) and first_map == 2165  # nothing of the list of ADR 0052 moved
    assert len({t.id for t in towns}) == len(towns)
    for town in towns[first_map:]:
        assert town.population is None and len(town.country) == 2 and town.country.isupper() and town.name
    cells_before = {snap_to_grid(t.lat, t.lon, 0.05) for t in towns[:first_map]}
    cells_added = [snap_to_grid(t.lat, t.lon, 0.05) for t in towns[first_map:]]
    assert len(set(cells_added)) == len(cells_added) and not set(cells_added) & cells_before  # a place is added only for a cell the list lacks


def _requests_of_a_read_of_the_shipped_list(kinds: tuple[str, ...] = tw.KINDS) -> dict[str, int]:
    """The requests of one read of the bundled list (its rows of these ``kinds``), per instance, as the service itself sends them (both
    instances configured)."""
    rows = [town for town in tw.load_towns() if town.kind in kinds]
    service = tw.TownsWeatherService(rows, tool.DEFAULT_FORECAST_GRID_DEG, "http://gateway.test", "http://open-meteo.test")
    nodes: dict[str, set[tuple[float, float]]] = {}
    for town in service.towns:
        source = service.source_of[town.id]
        assert source is not None
        nodes.setdefault(source, set()).add(service.node_of[town.id])
    return {source: math.ceil(len(cells) / tw.BATCH_SIZE) for source, cells in nodes.items()}


def test_one_read_of_the_shipped_list_fits_the_ceiling_with_a_read_more() -> None:
    # The hour of the ceiling slides: a slow read at 7 past, a quick one at 7 past the next hour and the read of 47 past between them can
    # fall in one hour, so three reads have to fit, held to 90 %. With the beaches and ski areas of France a read takes 50 requests (ADR
    # 0095): 150, which the ceiling of 170 an hour (153) holds, and which 135 (121) did not.
    requests = sum(_requests_of_a_read_of_the_shipped_list().values())
    assert requests <= tool.max_batches_a_read()
    ceiling = next(limit.calls for limit in QUOTAS["towns_weather"].limits) * 0.9
    assert (3600 / tw.REFRESH_S + 1) * requests <= ceiling  # the reads of an hour and one more inside one hour


def test_the_shipped_list_takes_50_requests_a_read_with_the_beaches_and_ski_areas_26_to_the_gateway_and_24_to_the_self_hosted() -> None:
    # Chosen on 2026-12-19 (ADR 0095): France alone, the ceiling raised to 170 an hour, 100 places a request at both instances. The places
    # of metropolitan France go to the gateway (+12), the overseas beaches to the self-hosted Open-Meteo (+2).
    per_source = _requests_of_a_read_of_the_shipped_list()
    assert per_source == {tw.SOURCE_METEOFRANCE: 26, tw.SOURCE_OPEN_METEO: 24}
    assert sum(per_source.values()) * len(tw.READ_MINUTES) == 100  # requests an hour; 150 with a read more, under the 153 held


def test_the_towns_of_the_shipped_list_take_36_requests_a_read_14_to_the_gateway_and_22_to_the_self_hosted_open_meteo() -> None:
    # The length chosen on 2026-12-18 (ADR 0090, amendment), under the 40 the ceiling lets the tool take: rebuilt with --max-batches 36.
    # Counted as the service sends the requests, not from the cells of the list: see the next test. The towns alone, without the beaches
    # and the ski areas that come after them (ADR 0095): the tool chooses the places of the base map on the towns only.
    per_source = _requests_of_a_read_of_the_shipped_list(kinds=(tw.KIND_TOWN,))
    assert per_source == {tw.SOURCE_METEOFRANCE: 14, tw.SOURCE_OPEN_METEO: 22}
    assert sum(per_source.values()) * len(tw.READ_MINUTES) == 72  # requests an hour, against 96 every 15 minutes in the morning


def test_the_tool_counts_the_nodes_of_each_instance_as_the_service_reads_them() -> None:
    # The service sends a town to the instance of its own position: London (51.5019, -0.1187) is outside the box of France and its node
    # (51.5, -0.1) inside it, so the gateway does not read it; a node is read once by each instance that has a town at it.
    london = {"lat": 51.5019, "lon": -0.1187}
    calais = {"lat": 50.9513, "lon": 1.8587}
    inside_at_londons_node = {"lat": 51.4990, "lon": -0.0990}
    assert tool.nodes_by_source([london]) == {tw.SOURCE_OPEN_METEO: 1}
    assert tool.nodes_by_source([london, calais, calais]) == {tw.SOURCE_OPEN_METEO: 1, tw.SOURCE_METEOFRANCE: 1}
    assert tool.nodes_by_source([london, inside_at_londons_node]) == {tw.SOURCE_OPEN_METEO: 1, tw.SOURCE_METEOFRANCE: 1}


def test_the_list_file_says_where_the_places_of_the_base_map_come_from() -> None:
    data = json.loads(gzip.decompress((Path(tw.TOWNS_PATH)).read_bytes()))
    names = [s["name"] for s in data["sources"]]
    assert len(names) == 5 and "OpenFreeMap" in names[2] and data["sources"][2]["licence"] == "ODbL 1.0"
    assert data["sources"][2]["sha256"] == tool.BASEMAP_TILES_SHA256
    # the catalogues of France the beaches and the ski areas come from, as the repository holds them (ADR 0095)
    assert [s["file"] for s in data["sources"][3:]] == ["app/data/ski-areas.json.gz", "app/data/beaches.json.gz"]
    for source, path in zip(data["sources"][3:], (tool.SKI_AREAS_FILE, tool.BEACHES_FILE), strict=True):
        assert source["sha256"] == tool.sha256(path), "rebuild the list: its catalogue changed (python tools/build_towns.py)"


# ===================================================================== the beaches and the ski areas of France (ADR 0095)

# What the IGN answered when the shipped list was built, for the places Natural Earth's borders do not put in France alone.
IGN_ANSWERS: dict[str, list[str]] = json.loads(
    (Path(__file__).parent / "fixtures" / "towns_weather" / "ign_authorities.json").read_text(encoding="utf-8")
)["answers"]


def _recorded_ign(lat: float, lon: float) -> list[str]:
    return IGN_ANSWERS[f"{lat:.4f},{lon:.4f}"]  # a KeyError: a place the IGN was not asked about when the list was built


def _catalogue(path: Path, key: str) -> list[dict[str, Any]]:
    return json.loads(gzip.decompress(path.read_bytes()))[key]


def test_the_beaches_and_ski_areas_of_the_shipped_list_are_what_the_tool_makes_of_the_catalogues_in_their_order() -> None:
    rows = tw.load_towns()
    towns = [t for t in rows if t.kind == tw.KIND_TOWN]
    assert rows[: len(towns)] == tuple(towns)  # every town first (the next test of the file checks they did not move)
    made, report = tool.french_places(_recorded_ign)
    # row for row, in order: the ski areas, then the beaches, each in the order of its catalogue, every column the tool writes
    assert [tuple(getattr(t, name) for name in tw.LIST_FIELDS) for t in rows[len(towns) :]] == [
        tuple(row[name] for name in tw.LIST_FIELDS) for row in made
    ]
    assert report["asked_of_the_ign"] == len(IGN_ANSWERS) == 60  # every recorded answer is used, none is missing
    by_kind = {kind: sum(1 for t in rows if t.kind == kind) for kind in tw.KINDS}
    assert by_kind == {tw.KIND_TOWN: 3_832, tw.KIND_SKI_AREA: 251, tw.KIND_BEACH: 3_624}
    assert (report["ski_areas"], report["beaches"]) == (len(_catalogue(tool.SKI_AREAS_FILE, "areas")), len(_catalogue(tool.BEACHES_FILE, "beaches")))
    assert report["left_out_abroad"] == {
        tw.KIND_SKI_AREA: [
            "Champéry – Les Crosets – Champoussin – Morgins (CH)", "Claviere (IT/FR)", "Courmayeur (IT)", "Dôle-Tuffes (CH)",
            "Espace Liberté (CH/FR)", "Estación de esquí de Candanchú (ES/FR)", "Grandvalira (AD)", "La Thuile (IT)",
            "Riserva Bianca – Limone Piemonte (IT)",
        ],
        tw.KIND_BEACH: ["Plage du Larvotto (FR/MC)"],
    }  # fmt: skip
    assert {t.country for t in rows if t.kind == tw.KIND_BEACH} >= {"FR", "GP", "MQ", "RE", "YT", "GF", "MF"}  # overseas included


def test_france_ends_where_the_ign_says_not_where_the_coarse_borders_do() -> None:
    # Natural Earth's borders put Candanchú (in Spain) in France as well, the Larvotto (in Monaco) in France as well, the snowpark of
    # Super-Châtel (in Châtel) in Switzerland only, the beaches of Cap-d'Ail and of Menton in Monaco or in Italy only (2026-12-19).
    places = {t.place_id: t for t in tw.load_towns() if t.kind != tw.KIND_TOWN}
    assert "ski-estacion-de-esqui-de-candanchu-896f" not in places and "beach-plage-du-larvotto-a7cb" not in places
    assert places["ski-snowpark-de-chatel-secteur-super-chatel-2fe0"].country == "FR"
    for beach in ("beach-plage-hawai-3ff5", "beach-plage-mala-4da0", "beach-plage-marquet-4a2d",
                  "beach-plage-pointe-des-douaniers-est-3ac5", "beach-plage-pointe-des-douaniers-ouest-6ddb"):  # fmt: skip
        assert places[beach].country == "FR", beach
    assert places["beach-baie-nettle-929c"].country == "MF"  # the French side of Saint-Martin


def test_a_place_the_coarse_borders_do_not_put_in_one_french_territory_alone_is_asked_of_the_ign(tmp_path: Path) -> None:
    def write(name: str, key: str, places: list[dict[str, Any]]) -> Path:
        path = tmp_path / name
        path.write_bytes(gzip.compress(json.dumps({key: places}).encode()))
        return path

    coarse = {45.0: ["IT"], 46.0: ["CH", "FR"], 42.78: ["ES", "FR"], 46.26: ["CH"], 43.74: ["FR", "MC"], 43.72: ["MC"], 16.0: ["GP"],
              18.06: ["MF", "SX"], 10.0: []}  # fmt: skip
    ign = {45.0: [], 46.0: ["74D"], 42.78: [], 46.26: ["74D"], 43.74: [], 43.72: ["06D"], 18.06: ["978"], 10.0: []}
    asked: list[float] = []

    class Countries:
        def countries_for_point(self, lat: float, lon: float) -> list[str]:
            return coarse[lat]

    def authorities(lat: float, lon: float) -> list[str]:
        asked.append(lat)
        return ign[lat]

    areas = write("ski.json.gz", "areas", [
        {"id": "ski-courmayeur", "name": "Courmayeur", "lat": 45.0, "lon": 6.95},
        {"id": "ski-avoriaz", "name": "Avoriaz", "lat": 46.0, "lon": 6.78},
        {"id": "ski-candanchu", "name": "Candanchú", "lat": 42.78, "lon": -0.54},
        {"id": "ski-super-chatel", "name": "Super-Châtel", "lat": 46.26, "lon": 6.86},
    ])  # fmt: skip
    beaches = write("beaches.json.gz", "beaches", [
        {"id": "beach-larvotto", "name": "Larvotto", "lat": 43.74, "lon": 7.43},
        {"id": "beach-mala", "name": "Mala", "lat": 43.72, "lon": 7.39},
        {"id": "beach-gp", "name": "Grande Anse", "lat": 16.0, "lon": -61.7},
        {"id": "beach-nettle", "name": "Baie Nettlé", "lat": 18.06, "lon": -63.11},
        {"id": "beach-sea", "name": "Nowhere", "lat": 10.0, "lon": -40.0},
    ])  # fmt: skip
    rows, report = tool.french_places(authorities, beaches, areas, countries=Countries())  # type: ignore[arg-type]
    assert [(r["id"], r["kind"], r["country"], r["place_id"]) for r in rows] == [
        ("ski-avoriaz", tw.KIND_SKI_AREA, "FR", "ski-avoriaz"),
        ("ski-super-chatel", tw.KIND_SKI_AREA, "FR", "ski-super-chatel"),
        ("beach-mala", tw.KIND_BEACH, "FR", "beach-mala"),
        ("beach-gp", tw.KIND_BEACH, "GP", "beach-gp"),
        ("beach-nettle", tw.KIND_BEACH, "MF", "beach-nettle"),
    ]
    assert asked == [45.0, 46.0, 42.78, 46.26, 43.74, 43.72, 18.06, 10.0]  # all but Grande Anse, in Guadeloupe alone by Natural Earth
    assert report["asked_of_the_ign"] == 8
    assert report["left_out_abroad"] == {
        tw.KIND_SKI_AREA: ["Courmayeur (IT)", "Candanchú (ES/FR)"], tw.KIND_BEACH: ["Larvotto (FR/MC)", "Nowhere (no country)"]
    }  # fmt: skip
    assert all(r["population"] is None and r["name_fr"] is None for r in rows)


def test_the_territory_of_a_place_is_read_from_the_insee_codes_of_the_authorities_that_meet_it() -> None:
    assert tool.territory_of(["74D"]) == "FR" and tool.territory_of(["39D", "01D"]) == "FR" and tool.territory_of(["6AE"]) == "FR"
    assert tool.territory_of(["978"]) == "MF" and tool.territory_of(["973R"]) == "GF" and tool.territory_of(["976R"]) == "YT"
    assert tool.territory_of(["975"]) == "PM" and tool.territory_of(["971"]) == "GP"
    assert tool.territory_of([]) is None  # no French authority: abroad


@pytest.mark.parametrize("code", [None, "", "None", 6, "Z1", "06DXY"])
def test_an_authority_of_the_ign_without_a_readable_insee_code_is_refused_not_taken_as_france(code: Any, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="readable INSEE code"):
        tool.territory_of([code])
    with pytest.raises(ValueError, match="readable INSEE code"):
        tool.territory_of(["74D", code])
    cached = tmp_path / "ign-authorities" / "45.0000,6.0000.json"
    cached.parent.mkdir(parents=True)
    cached.write_text(json.dumps({"numberMatched": 1, "features": [{"properties": {"code_insee": code}}]}), encoding="utf-8")
    with pytest.raises(ValueError, match="readable INSEE code"):  # the answer as the WFS gave it, read from the cache
        tool.territory_of(tool.ign_authorities(45.0, 6.0, tmp_path, offline=True))


def test_the_ign_is_asked_once_a_place_whether_a_french_authority_meets_the_square_around_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[tuple[str, Optional[dict[str, str]]]] = []

    def download(url: str, destination: Path, params: Optional[dict[str, str]] = None) -> Path:
        sent.append((url, params))
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps({"numberMatched": 1, "features": [{"properties": {"code_insee": "06D"}}]}), encoding="utf-8")
        return destination

    monkeypatch.setattr(tool, "download", download)
    monkeypatch.setattr(tool, "IGN_PAUSE_S", 0.0)
    assert tool.ign_authorities(43.7229, 7.3899, tmp_path, offline=False) == ["06D"]
    assert tool.ign_authorities(43.7229, 7.3899, tmp_path, offline=True) == ["06D"]  # from the cache, nothing asked
    assert len(sent) == 1
    url, params = sent[0]
    assert url == "https://data.geopf.fr/wfs/ows" and params is not None and params["TYPENAMES"] == "BDTOPO_V3:collectivite_territoriale"
    # the outline itself (INTERSECTS), not its box (BBOX there put Courmayeur in France), latitude first
    assert params["CQL_FILTER"] == "INTERSECTS(geometrie,POLYGON((43.7219 7.3889,43.7219 7.3909,43.7239 7.3909,43.7239 7.3889,43.7219 7.3889)))"
    with pytest.raises(FileNotFoundError):
        tool.ign_authorities(42.779, -0.5368, tmp_path, offline=True)  # never asked: the offline build stops, it does not guess


def test_the_tool_writes_the_towns_first_with_36_requests_by_default_and_refuses_a_list_over_the_ceiling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paris = {"id": "fr-75056", "name": "Paris", "name_fr": None, "country": "FR", "lat": 48.8566, "lon": 2.3522, "population": 2_100_000}
    tokyo = {"id": "ne-Q1490", "name": "Tokyo", "name_fr": None, "country": "JP", "lat": 35.687, "lon": 139.7495, "population": 35_676_000}
    places = [
        {"id": "ski-tignes", "name": "Tignes", "name_fr": None, "country": "FR", "lat": 45.4683, "lon": 6.9064, "population": None,
         "kind": tw.KIND_SKI_AREA, "place_id": "ski-tignes"},
        {"id": "beach-x", "name": "Plage", "name_fr": None, "country": "FR", "lat": 48.85, "lon": 2.35, "population": None,
         "kind": tw.KIND_BEACH, "place_id": "beach-x"},
    ]  # fmt: skip
    asked_batches: list[int] = []
    monkeypatch.setattr(tool, "check_pin", lambda *args: None)
    monkeypatch.setattr(tool, "french_towns", lambda path: [dict(paris)])
    monkeypatch.setattr(tool, "world_towns", lambda path: [dict(tokyo)])
    monkeypatch.setattr(tool, "french_places", lambda authorities: ([dict(p) for p in places], {}))
    monkeypatch.setattr(bm, "tiles_digest", lambda tiles: tool.BASEMAP_TILES_SHA256)
    monkeypatch.setattr(tool, "base_map_towns", lambda tiles, towns, max_batches: (asked_batches.append(max_batches), ([], {}))[1])
    data, _report = tool.build(tmp_path, offline=True)
    assert asked_batches == [36]  # the towns' share, the owner's choice: not what the ceiling would let the base map fill
    assert data["fields"] == list(tw.LIST_FIELDS)
    assert [row[0] for row in data["towns"]] == ["ne-Q1490", "fr-75056", "ski-tignes", "beach-x"]  # towns by population, then the places
    assert [row[7:] for row in data["towns"]] == [["town", None], ["town", None], ["ski_area", "ski-tignes"], ["beach", "beach-x"]]
    monkeypatch.setattr(tool, "max_batches_a_read", lambda: 1)  # Paris and Tokyo are two requests, one at each instance
    with pytest.raises(ValueError, match="takes 2 requests, more than the 1"):
        tool.build(tmp_path, offline=True)
    with pytest.raises(ValueError, match="written twice"):
        tool.with_places([dict(paris)], [dict(paris, kind=tw.KIND_TOWN)])

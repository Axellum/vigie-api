"""Tests for the open-ocean tide field HA integration (``map_tides.py``) and Lovelace card layers (ADR 0104)."""

from __future__ import annotations

import math
import re
import shutil
import struct
from collections.abc import Callable
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator, WebSocketGenerator

from custom_components.vigie.api import VigieConnectionError, VigieNotFoundError
from custom_components.vigie.map_tides import (
    FIELD_FRESH_S,
    GRIDS_KEPT,
    RETRY_S,
    TIDE_BOX_RE,
    MapTides,
    tide_field_meta,
)

from .conftest import TIDES, recorded, setup_entry
from .payloads import URL
from .test_card_map import NOW as MAP_NOW
from .test_card_map import render
from .test_card_season import text
from .test_card_wind import PARIS, run

VERSION = "a1b2c3d4e5f6"
SAMPLE_META: dict[str, Any] = {
    "generated_utc": 1795881600,
    "model": "EOT20",
    "version": VERSION,
    "format": "vtid-1",
    "grid_url": f"/v1/tides/field/grid?v={VERSION}",
    "native_step_deg": 0.25,
    "lat_bounds": [-66.0, 66.0],
    "constituents": ["M2", "S2"],
    "reference_utc": 1795881600,
    "omega_rad_s": [1.405189e-4, 1.454441e-4],
    "phase_rad": [0.5, 1.2],
    "factor": [1.0, 1.0],
    "valid_window_days": 7,
    "scale_m": 5.0,
    "limits": "Open-ocean visualization grid.",
    "disclaimer": "Not for navigation.",
    "attribution": "Source: EOT20 (Hart-Davis et al., 2021), CC BY 4.0.",
}


def make_vtid(width: int = 3, height: int = 3, constituents: int = 2) -> bytes:
    """Build a valid little-endian ``vtid-1`` binary payload."""
    header = struct.pack(
        "<4sHHHHfffff",
        b"VTID",
        1,
        constituents,
        width,
        height,
        -10.0,
        40.0,
        0.0,
        50.0,
        0.005,
    )
    cells = width * height
    mask = bytes([2] * cells)
    pad = b"\x00" if (cells % 2 == 1) else b""
    values = [200 if (i % 2 == 0) else 50 for i in range(constituents * 2 * cells)]
    consts = struct.pack(f"<{len(values)}h", *values)
    return header + mask + pad + consts


SAMPLE_VTID = make_vtid()


def vtid(mask: list[int], re_: list[int], im: list[int], *, width: int, height: int, unit: float = 0.001) -> bytes:
    """A one-constituent ``vtid-1`` grid over (-10, 40, 0, 50) with the mask and the constants given, rows from the north."""
    header = struct.pack("<4sHHHHfffff", b"VTID", 1, 1, width, height, -10.0, 40.0, 0.0, 50.0, unit)
    pad = b"\x00" if (width * height) % 2 else b""
    return header + bytes(mask) + pad + struct.pack(f"<{2 * width * height}h", *re_, *im)


def contrast(a: str, b: str) -> float:
    """The WCAG contrast of two ``#rrggbb`` colours."""

    def lum(colour: str) -> float:
        rgb = [int(colour[k : k + 2], 16) / 255 for k in (1, 3, 5)]
        lin = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class FakeClient:
    base_url = URL

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.meta: Any = SAMPLE_META
        self.meta_error: Exception | None = None
        self.grid_error: Exception | None = None

    async def tide_field(self) -> Any:
        self.asked.append("meta")
        if self.meta_error:
            raise self.meta_error
        return self.meta

    async def tide_field_grid(self, bbox: str, version: str | None = None) -> bytes:
        self.asked.append(f"grid:{bbox}:{version}")
        if self.grid_error:
            raise self.grid_error
        return SAMPLE_VTID + bbox.encode("ascii")


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now

    def tick(self, seconds: float) -> None:
        self.now += seconds


def test_tide_field_meta_validation() -> None:
    parsed = tide_field_meta(SAMPLE_META)
    assert parsed is not None
    assert parsed["status"] == "ok" and parsed["version"] == VERSION and parsed["constituents"] == ["M2", "S2"]
    assert tide_field_meta({**SAMPLE_META, "version": "bad!"}) is None
    assert tide_field_meta({**SAMPLE_META, "format": "vtid-9"}) is None
    assert tide_field_meta({**SAMPLE_META, "omega_rad_s": [1.0]}) is None  # length mismatch
    assert tide_field_meta({**SAMPLE_META, "reference_utc": math.nan}) is None
    # the model is the answer's own name, never one it did not give
    unnamed = tide_field_meta({k: v for k, v in SAMPLE_META.items() if k != "model"})
    assert unnamed is not None and unnamed["model"] is None
    assert TIDE_BOX_RE.match("-10,40,10.5,52.25")
    assert not TIDE_BOX_RE.match("-10,40,10;DROP")
    assert not TIDE_BOX_RE.match("-10,40,10")


async def test_metadata_cached_one_hour_and_retries_on_error() -> None:
    client, clock = FakeClient(), FakeClock()
    reader = MapTides(client, clock)  # type: ignore[arg-type]

    first = await reader.field()
    assert first["status"] == "ok" and client.asked == ["meta"]
    clock.tick(FIELD_FRESH_S - 1)
    assert (await reader.field())["version"] == VERSION
    assert client.asked == ["meta"]
    clock.tick(1)
    assert (await reader.field())["status"] == "ok"
    assert client.asked == ["meta", "meta"]

    # Transient error keeps held metadata and retries after RETRY_S
    clock.tick(FIELD_FRESH_S)
    client.meta_error = VigieConnectionError("timeout")
    assert (await reader.field())["status"] == "ok"
    clock.tick(RETRY_S - 1)
    await reader.field()
    assert len(client.asked) == 3
    clock.tick(1)
    client.meta_error = None
    assert (await reader.field())["status"] == "ok"
    assert len(client.asked) == 4


async def test_older_instance_404_returns_off() -> None:
    client, clock = FakeClient(), FakeClock()
    client.meta_error = VigieNotFoundError("HTTP 404")
    reader = MapTides(client, clock)  # type: ignore[arg-type]

    result = await reader.field()
    assert result == {"status": "off"}
    clock.tick(FIELD_FRESH_S - 1)
    assert await reader.field() == {"status": "off"}
    assert client.asked == ["meta"]


async def test_grid_lru_cache_eviction_and_validation() -> None:
    client, clock = FakeClient(), FakeClock()
    reader = MapTides(client, clock)  # type: ignore[arg-type]
    await reader.field()

    assert await reader.grid("invalid", VERSION) is None
    assert await reader.grid("-10,40,0,50", "not-hex!!") is None

    for i in range(GRIDS_KEPT + 2):
        box = f"{-10 + i},40,{i},50"
        res = await reader.grid(box, VERSION)
        assert res is not None and res[1] is True
    assert len(reader._grids) == GRIDS_KEPT
    # Oldest two boxes were evicted; newest is cached
    assert (VERSION, "-10,40,0,50") not in reader._grids
    assert (VERSION, "-9,40,1,50") not in reader._grids
    assert (VERSION, f"{-10 + GRIDS_KEPT + 1},40,{GRIDS_KEPT + 1},50") in reader._grids

    calls_before = len(client.asked)
    hit = await reader.grid(f"{-10 + GRIDS_KEPT + 1},40,{GRIDS_KEPT + 1},50", VERSION)
    assert hit is not None and len(client.asked) == calls_before


async def test_version_change_clears_old_cached_grids() -> None:
    client, clock = FakeClient(), FakeClock()
    reader = MapTides(client, clock)  # type: ignore[arg-type]
    await reader.field()
    await reader.grid("-10,40,0,50", VERSION)
    assert len(reader._grids) == 1

    new_version = "deadbeef1234"
    client.meta = {**SAMPLE_META, "version": new_version}
    clock.tick(FIELD_FRESH_S)
    assert (await reader.field())["version"] == new_version
    assert len(reader._grids) == 0


async def test_grid_tells_a_missing_slice_from_a_failed_instance() -> None:
    """A slice the instance does not have is no grid (a 404 of the view); a failure of the instance is raised (a 502), so that the
    card can say which. Neither is kept: the next ask goes to the instance."""
    client, clock = FakeClient(), FakeClock()
    reader = MapTides(client, clock)  # type: ignore[arg-type]
    await reader.field()
    client.grid_error = VigieNotFoundError("HTTP 404")
    assert await reader.grid("-10,40,0,50", VERSION) is None
    client.grid_error = VigieConnectionError("HTTP 503")
    with pytest.raises(VigieConnectionError):
        await reader.grid("-10,40,0,50", VERSION)
    assert len(reader._grids) == 0
    client.grid_error = None
    got = await reader.grid("-10,40,0,50", VERSION)
    assert got is not None and got[0] == SAMPLE_VTID + b"-10,40,0,50"
    assert client.asked.count(f"grid:-10,40,0,50:{VERSION}") == 3


@pytest.fixture
async def biarritz(
    hass: HomeAssistant, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None
) -> MockConfigEntry:
    assert await async_setup_component(hass, "http", {})
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    return biarritz_entry


async def test_ws_command_and_authenticated_grid_view(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_client: ClientSessionGenerator,
    hass_client_no_auth: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
    biarritz: MockConfigEntry,
) -> None:
    aioclient_mock.get(f"{URL}/v1/tides/field", json=SAMPLE_META)
    aioclient_mock.get(
        f"{URL}/v1/tides/field/grid?bbox=-10,40,0,50&v={VERSION}",
        content=SAMPLE_VTID,
        headers={"Content-Type": "application/octet-stream"},
    )
    aioclient_mock.get(
        f"{URL}/v1/tides/field/grid?bbox=-10,40,0,50&v=000000000000",
        content=SAMPLE_VTID,
        headers={"Content-Type": "application/octet-stream"},
    )

    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "vigie/card/tide_field"})
    reply = await ws.receive_json()
    assert reply["success"], reply
    result = reply["result"]
    assert result["status"] == "ok" and result["language"] == hass.config.language
    expected_url = f"/api/vigie/{biarritz.entry_id}/tide_field/grid.bin?v={VERSION}"
    assert result["grid_url"] == expected_url

    client = await hass_client()
    res = await client.get(f"{expected_url}&bbox=-10,40,0,50")
    assert res.status == 200
    assert await res.read() == SAMPLE_VTID
    assert res.headers["Content-Type"] == "application/octet-stream"
    assert res.headers["Cache-Control"] == "private, max-age=86400, immutable"

    # Mismatched version gets non-immutable Cache-Control
    other = await client.get(f"/api/vigie/{biarritz.entry_id}/tide_field/grid.bin?v=000000000000&bbox=-10,40,0,50")
    assert other.status == 200
    assert "immutable" not in other.headers["Cache-Control"]

    # Invalid bbox / version rejected with 400
    assert (await client.get(f"{expected_url}&bbox=bad")).status == 400
    assert (await client.get(f"/api/vigie/{biarritz.entry_id}/tide_field/grid.bin?v=xyz&bbox=-10,40,0,50")).status == 400
    # A slice the instance does not have: 404; an instance that fails, or answers with something that is not a vtid-1 grid: 502
    for box, status, body in (("0,40,10,50", 404, b""), ("10,40,20,50", 500, b""), ("20,40,30,50", 200, b"NOPE" + SAMPLE_VTID[4:])):
        aioclient_mock.get(f"{URL}/v1/tides/field/grid?bbox={box}&v={VERSION}", status=status, content=body,
                           headers={"Content-Type": "application/octet-stream"})
    assert (await client.get(f"{expected_url}&bbox=0,40,10,50")).status == 404
    assert (await client.get(f"{expected_url}&bbox=10,40,20,50")).status == 502
    assert (await client.get(f"{expected_url}&bbox=20,40,30,50")).status == 502
    # Unknown entry rejected with 404
    assert (await client.get(f"/api/vigie/missing/tide_field/grid.bin?v={VERSION}&bbox=-10,40,0,50")).status == 404
    # Unauthenticated access rejected with 401
    assert (await (await hass_client_no_auth()).get(f"{expected_url}&bbox=-10,40,0,50")).status == 401


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here")
def test_card_tide_menu_panel_and_strings() -> None:
    menu = render(extra={"mapMenu": True})["page"]
    assert ('false', 'tide') in re.findall(r'aria-checked="(true|false)" data-layer="([a-z]+)"', menu)
    assert "Marée (océan)" in text(menu)
    assert "tide" not in re.findall(r'data-layer="([a-z]+)"', render(extra={"mapMenu": True, "tideOff": True})["page"])

    on = {"towns": False, "flow": False, "wind": False, "tide": True, "radar": False}
    page = render(
        point=PARIS,
        extra={"mapLayers": on, "tide": {"status": "ok", "style": "shaded", "offsetH": 0, "playing": False, "baseUtc": 1795881600, "scaleM": 5, "model": "EOT20"}},
    )["page"]
    assert "carte-tide" in page
    words = text(page)
    assert "Relief" in words and "Isolignes" in words and "Prismes 3D" in words
    assert "Pleine mer" in words and "EOT20" in words and "non utilisable pour la navigation" in words

    en = text(
        render(
            point=PARIS,
            lang="en",
            extra={"mapLayers": on, "tide": {"status": "ok", "style": "prisms", "offsetH": 2, "playing": False, "baseUtc": 1795881600, "scaleM": 5, "model": "EOT20"}},
        )["page"]
    )
    assert "3D prisms" in en and "High water" in en and "not for navigation" in en


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here")
def test_card_tide_decoder_evaluator_and_painter_order() -> None:
    raw_list = list(SAMPLE_VTID)
    out = run(
        f"""
        const bytes = new Uint8Array({raw_list});
        const grid = parseVtid(bytes, '{VERSION}');
        const meta = tideFieldFromApi({{
          ...{SAMPLE_META!r},
          grid_url: '/api/vigie/e1/tide_field/grid.bin?v={VERSION}',
        }});
        const box = snapTideBox([-4.2, 42.1, 1.3, 47.9]);
        const ev = evaluateTideField(meta, grid, meta.referenceUtc);
        const vecs = buildTideVectors(meta, grid, meta.referenceUtc, 'isolines');
        const rgba = new Uint8ClampedArray(6 * 6 * 4);
        paintShadedFieldSmooth(grid, ev.h, 'dark', 6, 6, rgba, meta.scaleM);
        const hasAlpha = rgba.some((v, i) => i % 4 === 3 && v > 0);
        // Verify painter layer order and getStyle() check (not isStyleLoaded())
        const layers = [{{ id: 'background', type: 'background' }}, {{ id: 'place-label', type: 'symbol' }}];
        const sources = new Map();
        const map = {{
          getStyle: () => ({{ layers }}),
          getLayer: (id) => layers.find((l) => l.id === id),
          getSource: (id) => sources.get(id),
          addSource: (id, s) => sources.set(id, s),
          removeSource: (id) => sources.delete(id),
          addLayer: (l, before) => {{
            const idx = before ? layers.findIndex((x) => x.id === before) : layers.length;
            layers.splice(idx < 0 ? layers.length : idx, 0, {{ id: l.id, type: l.type }});
          }},
          removeLayer: (id) => {{ const i = layers.findIndex((l) => l.id === id); if (i >= 0) layers.splice(i, 1); }},
          setPaintProperty: () => {{}},
          setLayoutProperty: () => {{}},
          getPitch: () => 0,
          easeTo: () => {{}},
          triggerRepaint: () => {{}},
        }};
        const painter = new TideFieldPainter();
        painter.attach(map, () => 'place-label');
        const prevDoc = globalThis.document;
        globalThis.document = {{ createElement: () => ({{ width: 0, height: 0, getContext: () => null }}) }};
        painter.draw(meta, grid, meta.referenceUtc, 'shaded');
        globalThis.document = prevDoc;
        const order = layers.map((l) => l.id);
        return {{
          width: grid.width,
          height: grid.height,
          box,
          hLen: ev.h.length,
          hasRibbon: vecs.vectors.features.some((f) => f.properties.kind === 'ribbon'),
          hasAlpha,
          rasterIdx: order.indexOf('tide-field-raster'),
          contourIdx: order.indexOf('tide-field-contour'),
          labelIdx: order.indexOf('place-label'),
        }};
        """,
        {},
    )
    assert out["width"] == 3 and out["height"] == 3
    assert out["box"] == "-10,40,10,50"
    assert out["hLen"] == 9 and out["hasRibbon"] is True and out["hasAlpha"] is True
    assert 0 <= out["rasterIdx"] < out["contourIdx"] < out["labelIdx"]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here")
def test_card_tide_evaluator_follows_the_api_formula_and_checks_the_signature() -> None:
    """h = sum f * unit * (re cos theta - im sin theta), theta = phase + omega (t - reference): the API's own formula
    (`app/services/tide_field.py`), checked cell by cell at two moments, a masked cell left at 0. A grid without the `VTID`
    signature is refused."""
    omega, phase, unit = 1.405189e-4, 0.3, 0.001
    mask, re_, im = [1, 2, 1, 0], [1000, -400, 0, 250], [600, 300, -700, 0]
    meta = {**SAMPLE_META, "constituents": ["M2"], "omega_rad_s": [omega], "phase_rad": [phase], "factor": [1.0]}
    out = run(
        """
        const meta = tideFieldFromApi(i.meta), grid = parseVtid(new Uint8Array(i.grid), meta.version);
        const at = (dt) => Array.from(evaluateTideField(meta, grid, meta.referenceUtc + dt).h);
        let refused = null;
        try { const b = new Uint8Array(i.grid); b[0] = 0x4e; parseVtid(b, meta.version); } catch (err) { refused = String(err.message); }
        const { model, ...rest } = i.meta;
        return { h0: at(0), h3: at(10800), refused, unnamed: tideFieldFromApi(rest).model };
        """,
        {"meta": meta, "grid": list(vtid(mask, re_, im, width=2, height=2, unit=unit))},
    )
    for dt, got in ((0, out["h0"]), (10800, out["h3"])):
        theta = phase + omega * dt
        want = [0.0 if m == 0 else unit * (r * math.cos(theta) - i * math.sin(theta)) for m, r, i in zip(mask, re_, im, strict=True)]
        assert got == pytest.approx(want, abs=1e-5)
    assert out["refused"] and "magic" in out["refused"]
    assert out["unnamed"] is None  # no model name the answer did not give


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here")
def test_card_tide_prisms_keep_to_the_sea() -> None:
    """A coastal column keeps the quarters of its cell on the side of the sea (a coastal zoom showed them over the beaches,
    vigie-api#427): with land to the east, the western half; a corner of land too, one quarter; land on every side, no column.
    Their height on the screen is kept from one zoom to the next past zoom 5."""
    # 3 x 3 cells 5 degrees apart, rows from the north; the east column is land, and the south-west cell.
    mask = [1, 2, 0, 1, 2, 0, 0, 2, 0]
    zeros = [0] * 9
    out = run(
        """
        const meta = tideFieldFromApi(i.meta), grid = parseVtid(new Uint8Array(i.grid), meta.version);
        const { prisms } = buildTideVectors(meta, grid, meta.referenceUtc, 'prisms');
        const box = (f) => { const pts = (f.geometry.type === 'Polygon' ? [f.geometry.coordinates] : f.geometry.coordinates).flat(2);
          const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]); return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]; };
        const layers = [], map = { getStyle: () => ({ layers }), getLayer: (id) => layers.find((l) => l.id === id), getSource: () => null,
          addSource: () => {}, addLayer: (l) => layers.push(l), setPaintProperty: () => {} };
        new TideFieldPainter().attach(map, () => null);
        const drawn = layers.find((l) => l.id === 'tide-field-extrusion').paint['fill-extrusion-height'];
        return { boxes: prisms.features.map(box), height: TIDE_PRISM_HEIGHT, drawn };
        """,
        {"meta": SAMPLE_META, "grid": list(vtid(mask, [300] * 9, zeros, width=3, height=3))},
    )
    hw = 0.22  # min(5 * 0.38, 0.22)
    # (row 0, col 1) at (-5, 50): its western half; (row 1, col 1) at (-5, 45): its north-western quarter; (row 2, col 1): none
    assert out["boxes"] == [pytest.approx([-5 - hw, 50 - hw, -5, 50 + hw], abs=1e-6), pytest.approx([-5 - hw, 45, -5, 45 + hw], abs=1e-6)]
    assert out["drawn"] == out["height"]  # the layer of the columns is drawn with it
    kind, (_, base), _, z0, _, z1, (_, _, part) = out["height"]
    assert kind == "interpolate" and (z0, z1) == (5, 12)
    for z in (4, 5, 6, 8, 10.6, 12):  # MapLibre's exponential blend of the two stops: halved at each zoom level past 5
        zz = min(max(z, z0), z1)
        blend = (base ** (zz - z0) - 1) / (base ** (z1 - z0) - 1)
        assert 1 + (1 / part - 1) * blend == pytest.approx(0.5 ** max(0, zz - 5)), z


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here")
def test_card_tide_prisms_leave_the_islands_the_model_takes_for_the_sea() -> None:
    """Oléron and Belle-Île are narrower than a cell of 0.25 degree, and the model says "sea" at a point on or beside them: the
    quarters of a column with 5 % of land or more are not drawn (seen on 2026-12-21), the others are."""

    def boxes(west: float, north: float, mask: list[int], step: float = 0.25) -> list[list[float]]:
        """The rectangles drawn for a grid of 3 x 3 cells whose first cell is at ``north``, ``west``."""
        grid = bytearray(vtid(mask, [300] * 9, [0] * 9, width=3, height=3))
        struct.pack_into("<4f", grid, 12, west, north - 2 * step, west + 2 * step, north)
        out = run(
            """
            const meta = tideFieldFromApi(i.meta), grid = parseVtid(new Uint8Array(i.grid), meta.version);
            return buildTideVectors(meta, grid, meta.referenceUtc, 'prisms').prisms.features.flatMap((f) =>
              (f.geometry.type === 'Polygon' ? [f.geometry.coordinates] : f.geometry.coordinates).map(([ring]) => {
                const xs = ring.map((p) => p[0]), ys = ring.map((p) => p[1]);
                return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]; }));
            """,
            {"meta": {**SAMPLE_META, "native_step_deg": step}, "grid": list(grid)},
        )
        return list(out)

    def covered(drawn: list[list[float]], lon: float, lat: float) -> bool:
        return any(w <= lon <= e and s <= lat <= n for w, s, e, n in drawn)

    # The mask of the grid of FES2022b (rows from the north; 0 land, 1 open sea without a column, 2 sea near a coast).
    oleron = boxes(-1.5, 46.25, [2, 2, 0, 1, 2, 0, 1, 2, 0])
    assert not covered(oleron, -1.30, 45.95) and not covered(oleron, -1.27, 45.88)  # Saint-Pierre, Dolus
    assert not covered(oleron, -1.42, 46.19)  # the island of Ré, from the cell to its north-west
    assert covered(oleron, -1.30, 45.80) and covered(oleron, -1.30, 45.70)  # the sea south of the island
    belle_ile = boxes(-3.25, 47.5, [2, 2, 0, 1, 2, 2, 1, 1, 1])
    assert not covered(belle_ile, -3.08, 47.29)  # Locmaria
    assert covered(belle_ile, -3.05, 47.2) and covered(belle_ile, -2.95, 47.2)  # the sea south-east of it
    # Away from any land (a mask made for the test): nine columns of four quarters, one rectangle each.
    open_sea = boxes(-5.0, 46.0, [2] * 9)
    assert len(open_sea) == 9 and all(e - w == pytest.approx(0.19, abs=1e-4) and n - s == pytest.approx(0.19, abs=1e-4) for w, s, e, n in open_sea)
    # The cells of a view of an ocean are 0.5 or 1 degree apart: the list is not of them.
    assert len(boxes(-1.5, 46.5, [2] * 9, step=0.5)) == 9


TIDE_SYNC = r"""
  const layers = [{ id: 'background', type: 'background' }, { id: 'place-label', type: 'symbol' }], sources = new Map();
  const map = { getBounds: () => ({ getWest: () => -9.5, getSouth: () => 40.5, getEast: () => -0.5, getNorth: () => 49.5 }),
    getStyle: () => ({ layers }), getLayer: (id) => layers.find((l) => l.id === id), getSource: (id) => sources.get(id),
    addSource: (id, s) => sources.set(id, { ...s, setData(d) { this.data = d; } }), removeSource: (id) => sources.delete(id),
    addLayer: (l, before) => { const k = before ? layers.findIndex((x) => x.id === before) : -1; layers.splice(k < 0 ? layers.length : k, 0, l); },
    removeLayer: (id) => { const k = layers.findIndex((l) => l.id === id); if (k >= 0) layers.splice(k, 1); },
    setPaintProperty: () => {}, setLayoutProperty: () => {}, getPitch: () => 0, easeTo: () => {}, triggerRepaint: () => {} };
  globalThis.setInterval = () => 1; globalThis.clearInterval = () => {};
  const realTimeout = setTimeout;
  const settle = async () => { for (let k = 0; k < 8; k++) await new Promise((r) => realTimeout(r, 0)); };
  const draws = [], realDraw = TideFieldPainter.prototype.draw;
  TideFieldPainter.prototype.draw = function (meta, grid, at, style) { draws.push([at, style]); return realDraw.call(this, meta, grid, at, style); };
  const asked = [];
  let answer = { ok: false, status: 404 }, renders = 0;
  const card = Object.create(VigieCard.prototype);
  Object.assign(card, { _gl: map, _glReady: true, _page: 'map', isConnected: true, _tideStyle: 'isolines', _dark: true,
    _mapOn: { towns: false, flow: false, wind: false, tide: true, radar: false }, _config: { type: 'custom:vigie-card', entry_id: 'e1' },
    _render() { renders++; },
    _hass: { callWS: async () => ({ ...i.meta, status: 'ok', grid_url: '/api/vigie/e1/tide_field/grid.bin?v=' + i.meta.version }),
      fetchWithAuth: async (url) => { asked.push(url); const a = answer; return { ok: a.ok, status: a.status, arrayBuffer: async () => new Uint8Array(i.grid).buffer }; } } });
  const now = () => Math.floor(__now / 1000);
  card._tideSync(); await settle();
  const t = card._tideState;
  const missing = { error: t.gridError?.kind ?? null, asked: asked.length, renders };
  card._tideSync(); await settle();
  const again = asked.length;                                  // a failure is remembered: not asked again at once
  __now += 61 * 1000; answer = { ok: false, status: 502 }; card._tideSync(); await settle();
  const failed = { error: t.gridError?.kind ?? null, asked: asked.length };
  __now += 61 * 1000; answer = { ok: true, status: 200 }; card._tideSync(); await settle();
  const drawn = { error: t.gridError, asked: asked.length, draws: draws.length, at: draws[draws.length - 1]?.[0], base: t.baseUtc };
  for (let k = 0; k < 3; k++) card._tideSync();               // the check every 5 s of `_idle`: nothing new, nothing drawn
  const idle = draws.length;
  card._tideChooseStyle('prisms'); const restyled = draws.length;
  card._tideDraw(true); const forced = draws.length;          // a background replaced (`style.load`)
  __now += 6 * 60 * 1000; card._tideSync();                   // the clock 5 minutes past the moment drawn: the clock's moment
  const followed = { draws: draws.length, base: t.baseUtc, now: now(), at: draws[draws.length - 1][0] };
  t.baseUtc -= 120; card._tidePlay(true);                      // "Play" starts from the clock, a moment left 2 minutes ago or not
  const played = { base: t.baseUtc, now: now(), playing: t.playing };
  card._tideStop();
  return { missing, again, failed, drawn, idle, restyled, forced, followed, played };
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here")
def test_card_tide_layer_asks_draws_and_follows_the_clock() -> None:
    out = run(TIDE_SYNC, {"meta": SAMPLE_META, "grid": list(SAMPLE_VTID)})
    # a slice the integration does not have: said (a render), remembered, asked again a minute later only
    assert out["missing"]["error"] == "missing" and out["missing"]["asked"] == 1 and out["missing"]["renders"] >= 1
    assert out["again"] == 1
    assert out["failed"] == {"error": "failed", "asked": 2}  # a failure of the instance (502): "could not be loaded"
    drawn = out["drawn"]
    assert drawn["error"] is None and drawn["asked"] == 3 and drawn["draws"] == 1 and drawn["at"] == drawn["base"]
    assert out["idle"] == 1  # nothing changed: nothing drawn again
    assert out["restyled"] == 2 and out["forced"] == 3
    followed = out["followed"]
    assert followed["draws"] == 4 and followed["base"] == followed["now"] == followed["at"]
    assert out["played"] == {"base": out["played"]["now"], "now": out["played"]["now"], "playing": True}


def tide_panel(page: str) -> str:
    match = re.search(r'<div class="carte-tide".*?</div></div>(?=<|$)', page, re.S)
    assert match, "no tide panel"
    return match.group(0)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here")
def test_card_tide_panel_says_what_is_drawn() -> None:
    on = {"towns": False, "flow": False, "wind": False, "tide": True, "radar": False}
    base = {"status": "ok", "style": "shaded", "offsetH": 0, "playing": False, "baseUtc": MAP_NOW, "scaleM": 5, "model": "EOT20",
            "referenceUtc": MAP_NOW - 86400, "validDays": 7}

    def panel(lang: str = "fr", **tide: Any) -> str:
        return tide_panel(render(point={"utc_offset_s": 3600}, lang=lang, extra={"mapLayers": on, "tide": {**base, **tide}})["page"])

    # "Now" only of a drawing within 5 minutes of the clock; a drawing the clock has left says its own hour
    fresh, left = panel(), panel(baseUtc=MAP_NOW - 600)
    assert '<small class="to">Maint.</small>' in fresh and '<small class="to"></small>' in left
    assert re.search(r'<span class="tt">([^<]+)</span>', fresh).group(1) != re.search(r'<span class="tt">([^<]+)</span>', left).group(1)
    assert '<small class="to">Maint.</small>' in panel(baseUtc=MAP_NOW - 600, playing=True)  # played: from the clock
    # a slice that could not be had, in both languages
    assert "La marée de cette zone n’est pas disponible." in text(panel(gridError="missing"))
    assert "La marée de cette zone n’a pas pu être chargée." in text(panel(gridError="failed"))
    assert "The tide of this area is not available." in text(panel("en", gridError="missing"))
    assert "The tide of this area could not be loaded." in text(panel("en", gridError="failed"))
    assert "pas disponible" not in text(panel()) and "role=\"status\"" not in panel()
    # the model is the answer's: another name said as it is, none when it gives none
    assert "Modèle océanique FES2022b (vs niveau moyen)" in text(panel(model="FES2022b")) and "EOT20" not in panel(model="FES2022b")
    assert "Modèle océanique (vs niveau moyen)" in text(panel(model=None))
    assert "Open-ocean model FES2022b (vs mean sea level)" in text(panel("en", model="FES2022b"))
    # arguments past their window: said, with their date
    old = panel(referenceUtc=MAP_NOW - 30 * 86400)
    assert 'data-old="1"' in old and "Arguments de marée du 29 oct., au-delà de leurs 7 jours : tracé approché." in text(old)
    assert 'data-old="0"' in fresh and "au-delà" not in text(fresh)
    assert "past their 7 days" in text(panel("en", referenceUtc=MAP_NOW - 30 * 86400))
    # a key for each line the style draws
    assert "+1 h / +2 h" in text(fresh) and "Basse mer" not in text(fresh)
    lines = text(panel(style="isolines"))
    assert "+1 h / +2 h" in lines and "Basse mer" in lines
    assert "+1 h / +2 h" not in text(panel(style="prisms")) and "Low water" in text(panel("en", style="isolines"))
    # the credit names a model of the answer the list of providers does not know as the answer writes it
    page = render(point={"utc_offset_s": 3600}, extra={"mapLayers": on, "tide": base, "tideModel": "TPXO10"})["page"]
    assert re.search(r"Données : [^<]*TPXO10", text(page))


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here")
def test_card_tide_inks_of_the_light_theme() -> None:
    """The light theme draws its lines dark on a white casing and its legend in its own ramp; the dark theme keeps its colours,
    its level lines and its fronts in one and two hours made more opaque to read at 3:1 (tools/card_contrast.py: 1.9, 2.5 and
    2.1 at the 10th centile before, on the dark map and on the field of the Relief style). Every ink of the light theme holds
    4.5:1 on the white of the panel (its keys) and 3:1 on its casing (measured at the pixel on the maps: 3.4 to 8.3 at the 10th
    centile, vigie-api#430)."""
    on = {"towns": False, "flow": False, "wind": False, "tide": True, "radar": False}
    tide = {"status": "ok", "style": "isolines", "offsetH": 0, "playing": False, "baseUtc": MAP_NOW, "scaleM": 5, "model": "EOT20"}
    out = run(
        """
        const paint = { light: {}, dark: {} };
        for (const theme of ['light', 'dark']) {
          const layers = [], map = { getStyle: () => ({ layers }), getLayer: (id) => layers.find((l) => l.id === id), getSource: () => null,
            addSource: () => {}, addLayer: (l) => layers.push(l), setPaintProperty: (id, k, v) => { paint[theme][id + ' ' + k] = v; } };
          const painter = new TideFieldPainter();
          painter.attach(map, () => null);
          painter.setTheme(theme);
        }
        return { paint, ink: TIDE_INK };
        """,
        {},
    )
    light, dark, ink = out["paint"]["light"], out["paint"]["dark"], out["ink"]
    assert light["tide-field-casing line-opacity"] == 0.88 and dark["tide-field-casing line-opacity"] == 0
    assert light["tide-field-pm-glow line-color"] == "#ffffff" and light["tide-field-pm line-color"] == ink["light"]["pm"]
    assert dark["tide-field-pm line-color"] == "#7df3ff" and dark["tide-field-iso line-color"] == "#7df3ff"
    assert dark["tide-field-contour line-opacity"] == 0.5 and dark["tide-field-bm line-color"] == "#7c8ef7"
    assert dark["tide-field-iso line-opacity"] == ["match", ["get", "kind"], "iso1", 0.95, 0.8]
    for name in ("pm", "iso", "bm", "contour", "up", "down"):
        assert contrast(ink["light"][name], "#ffffff") >= 4.5, name
    lit = tide_panel(render(point={"utc_offset_s": 3600}, extra={"mapLayers": on, "tide": tide, "dark": False})["page"])
    night = tide_panel(render(point={"utc_offset_s": 3600}, extra={"mapLayers": on, "tide": tide})["page"])
    assert f"--tpm:{ink['light']['pm']}" in lit and "rgb(182,210,228)" in lit
    assert "--tpm:#7df3ff" in night and "#1ad4e0" in night


EOT20_CREDIT = recorded(TIDES)["attribution"]
FES2022_CREDIT = (
    "The FES2022 Tide product was funded by CNES, produced by LEGOS, NOVELTIS and CLS and made freely available by AVISO "
    "(https://doi.org/10.24400/527896/A01-2024.004), under the AVISO License Agreement "
    "(https://www.aviso.altimetry.fr/fileadmin/documents/data/License_Aviso.pdf); adapted by Vigie (cells and constituents "
    "selected or resampled, constants rounded). Not for navigation"
)
REFMAR_CREDIT = (
    "Calibration of the tide: observations of REFMAR, SHOM (Licence Ouverte 2.0, https://refmar.shom.fr); the correction is "
    "calculated by Vigie"
)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here")
@pytest.mark.parametrize(
    ("model", "credit", "names"),
    [
        ("EOT20", EOT20_CREDIT, ["EOT20"]),
        ("FES2022b", FES2022_CREDIT, ["FES2022 (AVISO)"]),
        ("FES2022b + REFMAR", f"{FES2022_CREDIT} | {REFMAR_CREDIT}", ["FES2022 (AVISO)", "REFMAR (Shom)"]),
    ],
)
def test_the_tide_of_the_sea_page_credits_the_model_of_its_answer(model: str, credit: str, names: list[str]) -> None:
    """The tide of a point comes from EOT20 before vigie-api#428 and from FES2022b, with the REFMAR gauges where one covers the
    point, after it (ADR 0105): the Sea page names the model its answer gives, and no other."""
    tides = {**recorded(TIDES), "model": model, "attribution": credit}
    out = run(
        """
        const c = makeContext('fr', true, 480, { tides: i.tides, point: null }, { type: 'custom:vigie-card' });
        return { page: pageSeaHome(c), field: mapCredit(Object.assign(c, { tideModel: i.model, tideAttribution: i.credit })) };
        """,
        {"tides": tides, "model": model, "credit": credit},
    )
    said = re.search(r"Données : ([^<]*)", text(out["page"]))
    assert said, "no credit on the Sea page"
    assert [n for n in ("EOT20", "FES2022 (AVISO)", "REFMAR (Shom)") if n in said.group(1)] == names
    # the Map page's credit of the tide field names its model the same way, once
    field = text(out["field"])
    assert [n for n in ("EOT20", "FES2022 (AVISO)", "REFMAR (Shom)") if n in field] == names
    assert field.count("EOT20") <= 1 and "FES2022b" not in field

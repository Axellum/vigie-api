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

from .conftest import setup_entry
from .payloads import URL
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

"""The map of the tides in the integration (``map_tides.py``, ADR 0104): the constants of the grid, its slices, the ports of France, and
what the card reads of them. The drawing and its panel are in ``test_card_tides.py``."""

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
    PORTS_FRESH_S,
    RETRY_S,
    TEXT_MAX,
    TIDE_BOX_RE,
    MapTides,
    tide_field_meta,
    tide_ports_answer,
)

from .conftest import TIDES, recorded, setup_entry
from .payloads import URL
from .test_card_season import text
from .test_card_wind import run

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
PORTS = recorded("tideports_2026-12-22.json")


def vtid(mask: list[int], re_: list[int], im: list[int], *, width: int, height: int, unit: float = 0.001) -> bytes:
    """A one-constituent ``vtid-1`` grid over (-10, 40, 0, 50) with the mask and the constants given, rows from the north."""
    header = struct.pack("<4sHHHHfffff", b"VTID", 1, 1, width, height, -10.0, 40.0, 0.0, 50.0, unit)
    pad = b"\x00" if (width * height) % 2 else b""
    return header + bytes(mask) + pad + struct.pack(f"<{2 * width * height}h", *re_, *im)


class FakeClient:
    base_url = URL

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.meta: Any = SAMPLE_META
        self.meta_error: Exception | None = None
        self.grid_error: Exception | None = None
        self.ports: Any = PORTS
        self.ports_error: Exception | None = None

    async def tide_ports(self) -> Any:
        self.asked.append("ports")
        if self.ports_error:
            raise self.ports_error
        return self.ports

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


def test_the_ports_as_the_card_reads_them() -> None:
    answer = tide_ports_answer(PORTS)
    assert answer is not None and answer["status"] == "ok"
    assert [p["id"] for p in answer["ports"]] == [p["id"] for p in PORTS["ports"]]
    assert answer["ports"][0]["extremes"][0] == {k: PORTS["ports"][0]["extremes"][0][k] for k in ("t", "h", "kind")}
    assert answer["gaps"] == PORTS["gaps"] and answer["coefficients"] == PORTS["coefficients"] and answer["attributions"] == PORTS["attributions"]
    # whatever is not of the expected type is left out, and the waters put in time order
    odd = tide_ports_answer({
        "ports": [{"id": "brest", "extremes": [{"t": 20, "h": 1, "kind": "high"}, {"t": 10, "h": -1.5, "kind": "low"}, {"t": "x", "h": 1, "kind": "low"}, {"t": 30, "h": 1, "kind": "slack"}, None]},
                  {"id": "", "extremes": [{"t": 1, "h": 1, "kind": "low"}]}, {"id": "le-havre", "extremes": []}, "calais"],
        "gaps": [{"station": "Brest", "cm": 4.6, "measured": 1}, {"station": "Calais", "cm": None, "measured": 1}],
        "coefficients": [{"t": 1, "value": 78.4}, {"t": math.inf, "value": 1}, {"t": 2, "value": True}],
        "attributions": ["REFMAR", 3, " ", "x" * (TEXT_MAX + 1)],
    })
    assert odd == {"status": "ok", "ports": [{"id": "brest", "extremes": [{"t": 10, "h": -1.5, "kind": "low"}, {"t": 20, "h": 1, "kind": "high"}]}],
                   "gaps": [{"station": "Brest", "cm": 5, "measured": 1}], "coefficients": [{"t": 1, "value": 78}], "attributions": ["REFMAR"]}
    assert all(tide_ports_answer(raw) is None for raw in (None, [], {}, {"ports": []}, {"ports": [{"id": "brest"}]}))


async def test_the_ports_are_read_every_ten_minutes_and_kept_through_a_failure() -> None:
    client, clock = FakeClient(), FakeClock()
    reader = MapTides(client, clock)  # type: ignore[arg-type]
    assert len((await reader.ports())["ports"]) == 10
    clock.tick(PORTS_FRESH_S - 1)
    await reader.ports()
    assert client.asked == ["ports"]
    clock.tick(1)
    client.ports_error = VigieConnectionError("timeout")
    assert (await reader.ports())["status"] == "ok" and len(client.asked) == 2  # the last hours read still hold
    clock.tick(RETRY_S - 1)
    await reader.ports()
    assert len(client.asked) == 2
    clock.tick(1)
    client.ports_error, client.ports = None, {**PORTS, "ports": PORTS["ports"][:7]}  # the website could not read them all: asked again soon
    assert len((await reader.ports())["ports"]) == 7
    clock.tick(RETRY_S)
    client.ports = PORTS
    assert len((await reader.ports())["ports"]) == 10 and len(client.asked) == 4


async def test_an_instance_without_the_website_has_no_ports() -> None:
    client, clock = FakeClient(), FakeClock()
    client.ports_error = VigieNotFoundError("HTTP 404")
    reader = MapTides(client, clock)  # type: ignore[arg-type]
    assert await reader.ports() == {"status": "off"}
    clock.tick(FIELD_FRESH_S - 1)
    assert await reader.ports() == {"status": "off"} and client.asked == ["ports"]
    # never read, and out of reach: unavailable, not "off"
    other = FakeClient()
    other.ports_error = VigieConnectionError("timeout")
    assert (await MapTides(other, FakeClock()).ports())["status"] == "unavailable"  # type: ignore[arg-type]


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


async def test_ws_ports(hass: HomeAssistant, hass_ws_client: WebSocketGenerator, aioclient_mock: AiohttpClientMocker, biarritz: MockConfigEntry) -> None:
    """One read of the website's file for the card, whatever the number of screens."""
    aioclient_mock.get(f"{URL}/data/tide-ports.json", json=PORTS)
    ws = await hass_ws_client(hass)
    for _ in range(2):
        await ws.send_json_auto_id({"type": "vigie/card/tide_ports", "entry_id": biarritz.entry_id})
        reply = await ws.receive_json()
        assert reply["success"] and reply["result"] == tide_ports_answer(PORTS)
    assert sum(str(url).endswith("/data/tide-ports.json") for _, url, *_ in aioclient_mock.mock_calls) == 1
    await ws.send_json_auto_id({"type": "vigie/card/tide_ports", "entry_id": "missing"})
    reply = await ws.receive_json()
    assert not reply["success"] and reply["error"]["code"] == "not_found"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here")
def test_the_card_follows_the_api_formula_and_checks_the_signature() -> None:
    """h = sum f * unit * (re cos theta - im sin theta), theta = phase + omega (t - reference): the API's own formula
    (`app/services/tide_field.py`), checked cell by cell at two moments. A grid without the `VTID` signature is refused."""
    omega, phase, unit = 1.405189e-4, 0.3, 0.001
    mask, re_, im = [1, 2, 1, 1], [1000, -400, 0, 250], [600, 300, -700, 0]
    meta = {**SAMPLE_META, "constituents": ["M2"], "omega_rad_s": [omega], "phase_rad": [phase], "factor": [1.0]}
    out = run(
        """
        const meta = tideFieldFromApi(i.meta), grid = parseVtid(new Uint8Array(i.grid), meta.version), sea = tideSea(meta, grid);
        const at = (dt) => Array.from(tideWave(meta, sea, meta.referenceUtc + dt).sr);
        const refused = [[0, 0x4e], [4, 9]].map(([k, v]) => { const b = new Uint8Array(i.grid); b[k] = v; try { parseVtid(b, meta.version); } catch (err) { return String(err.message); } });
        const { model, ...rest } = i.meta;
        return { h0: at(0), h3: at(10800), refused, unnamed: tideFieldFromApi(rest).model,
          boxes: [[-4.2, 42.1, 1.3, 47.9], null, [170, -20, -170, 0], [-100, -10, 80, 30]].map((b) => snapTideBox(b)), north: snapTideBox([-10, 70, 10, 80], [-80, 80]) };
        """,
        {"meta": {**meta, "grid_url": "/g"}, "grid": list(vtid(mask, re_, im, width=2, height=2, unit=unit))},
    )
    for dt, got in ((0, out["h0"]), (10800, out["h3"])):
        theta = phase + omega * dt
        want = [unit * (r * math.cos(theta) - i * math.sin(theta)) for r, i in zip(re_, im, strict=True)]
        assert got == pytest.approx(want, abs=1e-5)
    assert "magic" in out["refused"][0] and "version" in out["refused"][1]
    assert out["unnamed"] is None  # no model name the answer did not give
    # the slices are asked on a grid of 10 degrees; wide views and views over the antimeridian have the world
    assert out["boxes"] == ["-10,40,10,50"] + ["-180,-66,180,66"] * 3 and out["north"] == "-10,70,10,80"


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

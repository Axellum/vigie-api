"""The open-ocean FES2022b harmonic tide grid (``app/services/tide_field.py``, ``GET /v1/tides/field`` and ``/grid``; ADR 0104, ADR 0105).

Nothing here touches the network: everything reads the bundled ``app/data/tides-fes2022b-ocean.npz`` and ``tides-arguments.npz``.
"""

from __future__ import annotations

import math
import struct

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import clock
from app.attribution import CREDITS
from app.main import app
from app.services import tide_field, tides
from app.services.tides import mjd_from_unix

# 2026-10-28 12:37 UTC (tests rounding down to the hour)
NOW = 1793191020
HEADER = struct.Struct("<4sHHHHfffff")


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(clock, "_wall", lambda: float(NOW))
    return TestClient(app)


def _unpack_vtid(payload: bytes) -> tuple[dict, np.ndarray, np.ndarray]:
    magic, version, count, width, height, west, south, east, north, unit_m = HEADER.unpack_from(payload, 0)
    assert magic == b"VTID"
    assert version == 1
    mask_start = HEADER.size
    mask_end = mask_start + width * height
    mask = np.frombuffer(payload, dtype=np.uint8, count=width * height, offset=mask_start).reshape((height, width))
    const_offset = mask_end + ((width * height) % 2)
    assert const_offset % 2 == 0
    constants = np.frombuffer(payload, dtype="<i2", offset=const_offset).reshape((count, 2, height, width))
    meta = {
        "count": count,
        "width": width,
        "height": height,
        "west": west,
        "south": south,
        "east": east,
        "north": north,
        "unit_m": unit_m,
    }
    return meta, mask, constants


def test_tide_field_metadata_and_headers(client: TestClient) -> None:
    response = client.get("/v1/tides/field")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=3600"
    body = response.json()
    assert body["model"] == "FES2022b"
    assert body["format"] == "vtid-1"
    assert body["native_step_deg"] == 0.25
    assert body["lat_bounds"] == [-80.0, 80.0]
    assert body["constituents"] == ["m2", "s2", "n2", "k2", "k1", "o1", "p1", "q1"]
    assert body["reference_utc"] == (NOW // 3600) * 3600
    assert len(body["omega_rad_s"]) == 8
    assert len(body["phase_rad"]) == 8
    assert len(body["factor"]) == 8
    assert body["grid_url"] == f"/v1/tides/field/grid?v={body['version']}"
    assert "not for navigation" in body["disclaimer"].lower()
    assert CREDITS["fes2022b"].text in body["attribution"]


def test_client_astronomical_formula_matches_tide_model(client: TestClient) -> None:
    body = client.get("/v1/tides/field").json()
    ref_utc = body["reference_utc"]
    omega = np.array(body["omega_rad_s"])
    phase = np.array(body["phase_rad"])
    factor = np.array(body["factor"])

    tide_model = tides.model()
    idx = [tide_model.all_constituents.index(name) for name in body["constituents"]]
    brest = tide_model.nearest_cell(48.38, -4.50)
    z = brest.constants[[tide_model.constituents.index(name) for name in body["constituents"]]]

    for offset_hours in (0, 24, 72):
        t = ref_utc + offset_hours * 3600
        theta = phase + omega * (t - ref_utc)
        client_h = float(np.sum(factor * (np.real(z) * np.cos(theta) - np.imag(z) * np.sin(theta))))
        osc = tide_model.oscillations(np.array([mjd_from_unix(t)]))[0, idx]
        model_h = float(np.real(np.dot(z, osc)))
        assert abs(client_h - model_h) < 0.001, f"offset {offset_hours} h: {client_h} vs {model_h}"


def test_grid_channel_binary_layout_and_amplitude(client: TestClient) -> None:
    meta_resp = client.get("/v1/tides/field").json()
    response = client.get("/v1/tides/field/grid", params={"bbox": "-6,47,3,52", "v": meta_resp["version"]})
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["cache-control"] == "public, max-age=86400, immutable"
    assert response.headers["x-tide-field-format"] == "vtid-1"
    assert float(response.headers["x-tide-step-deg"]) == 0.25

    meta, mask, constants = _unpack_vtid(response.content)
    assert meta["count"] == 8
    assert meta["width"] == 37
    assert meta["height"] == 21
    assert (meta["width"] * meta["height"]) % 2 == 1  # exercises odd-mask padding byte
    assert meta["west"] == pytest.approx(-6.0)
    assert meta["east"] == pytest.approx(3.0)
    assert meta["south"] == pytest.approx(47.0)
    assert meta["north"] == pytest.approx(52.0)
    assert set(np.unique(mask).tolist()) == {0, 1, 2}

    # Verify M2 amplitude near Saint-Malo (48.75, -2.00) is large (~3.75 m)
    row = round((meta["north"] - 48.75) / 0.25)
    col = round((-2.00 - meta["west"]) / 0.25)
    assert mask[row, col] > 0
    m2_re = constants[0, 0, row, col] * meta["unit_m"]
    m2_im = constants[0, 1, row, col] * meta["unit_m"]
    m2_amp = math.hypot(m2_re, m2_im)
    assert 3.4 <= m2_amp <= 4.1

    # Without matching version hash, cache header falls back to non-immutable
    plain = client.get("/v1/tides/field/grid", params={"bbox": "-6,47,3,52"})
    assert plain.headers["cache-control"] == "public, max-age=3600"


def test_grid_antimeridian_and_world_striding(client: TestClient) -> None:
    am = client.get("/v1/tides/field/grid", params={"bbox": "170,-25,-170,-10"})
    assert am.status_code == 200
    meta_am, mask_am, _ = _unpack_vtid(am.content)
    assert meta_am["west"] == pytest.approx(170.0)
    assert meta_am["east"] == pytest.approx(190.0)
    assert (mask_am > 0).any()

    world = client.get("/v1/tides/field/grid")
    assert world.status_code == 200
    meta_w, mask_w, _ = _unpack_vtid(world.content)
    assert meta_w["width"] * meta_w["height"] <= tide_field.MAX_GRID_CELLS
    assert float(world.headers["x-tide-step-deg"]) == 1.0
    assert meta_w["west"] == pytest.approx(-180.0)
    assert meta_w["east"] == pytest.approx(179.0)
    assert meta_w["south"] == pytest.approx(-80.0)
    assert meta_w["north"] == pytest.approx(80.0)
    assert (mask_w > 0).sum() > 25_000


def test_grid_validation_errors(client: TestClient) -> None:
    assert client.get("/v1/tides/field/grid", params={"bbox": "bad"}).status_code == 422
    assert client.get("/v1/tides/field/grid", params={"bbox": "-10,70,10,80"}).status_code == 200
    assert client.get("/v1/tides/field/grid", params={"bbox": "-10,82,10,88"}).status_code == 422
    assert client.get("/v1/tides/field/grid", params={"bbox": "-10,-88,10,-82"}).status_code == 422


def test_ocean_grid_has_no_extreme_s1_t2_artefacts() -> None:
    field = tide_field.ocean_field()
    # Any ocean cell with absurd M2 (> 10 m) would indicate unmasked artefacts
    m2_amp = np.hypot(field.raw_constants[0, 0], field.raw_constants[0, 1]) * field.unit_m
    assert float(m2_amp[field.mask > 0].max()) < 10.0
    assert float(m2_amp[field.mask == 0].max()) == 0.0

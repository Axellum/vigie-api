"""Tests for pilot downhill ski pistes (``GET /v1/ski/pistes``, ``GET /v1/ski/pistes/{area_id}``) and builder helpers."""

from __future__ import annotations

import base64
import gzip
import json

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.attribution import CREDITS
from app.main import app
from app.services import ski_pistes
from tools import build_ski_pistes as bsp


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


def test_pilot_index_and_notice_are_present(client: TestClient) -> None:
    notice = (ski_pistes.DATA_DIR / "NOTICE.md").read_text(encoding="utf-8")
    assert "ODbL 1.0" in notice and "Licence Ouverte 2.0" in notice and "BRA" in notice

    resp = client.get("/v1/ski/pistes")
    assert resp.status_code == 200
    assert "ETag" in resp.headers
    data = resp.json()
    assert data["status"] == "ok"
    assert data["count"] == len(data["areas"]) == len(bsp.PILOT_AREA_IDS)
    assert data["total_gzip_bytes"] > 0
    assert data["total_gzip_bytes"] < 5 * 1024 * 1024
    assert CREDITS["osm_ski_pistes"].text in data["attribution"]
    assert CREDITS["ign_rge_alti"].text in data["attribution"]

    # Conditional 304 Not Modified
    resp304 = client.get("/v1/ski/pistes", headers={"If-None-Match": resp.headers["ETag"]})
    assert resp304.status_code == 304


@pytest.mark.parametrize("area_id", ["ski-brevent-flegere-chamonix-b29b", "ski-tignes-val-d-isere-7747"])
def test_pilot_area_pistes_invariants(client: TestClient, area_id: str) -> None:
    resp = client.get(f"/v1/ski/pistes/{area_id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "available"
    assert data["area_id"] == area_id
    assert data["piste_count"] == len(data["pistes"]) > 20
    assert data["lift_count"] == len(data["lifts"]) > 5
    assert CREDITS["osm_ski_pistes"].text in data["attribution"]
    assert CREDITS["ign_rge_alti"].text in data["attribution"]

    for piste in data["pistes"]:
        assert piste["open_status"] is None
        assert piste["top_m"] >= piste["bot_m"]
        assert piste["drop_m"] >= 0
        assert piste["length_3d_m"] >= piste["length_horiz_m"] - 1.0
        assert piste["exposure_class"] in {"adret", "ubac", "east", "west", "flat"}
        # One rule for both: "flat" in one is "flat" in the other, and the class is the group of the sector (ADR 0109, 2026-12-22).
        assert (piste["exposure_cardinal"], piste["exposure_class"]) == bsp.exposure_of(piste["terrain_aspect_deg"], piste["avg_slope_deg"])
        assert 0.0 <= piste["svf"] <= 1.0
        assert set(piste["sx_8sectors"]) == set(bsp.SECTORS_8)
        for key in ("top", "mid", "bot"):
            raw = base64.b64decode(piste["horizon_b64"][key])
            assert len(raw) == 180
        lm = piste["lift_match"]
        if lm is not None:
            assert lm["duration_source"] in {"osm_tag", "estimated_by_kind"}
            assert lm["ascent_min"] > 0

    resp304 = client.get(f"/v1/ski/pistes/{area_id}", headers={"If-None-Match": resp.headers["ETag"]})
    assert resp304.status_code == 304


def test_no_bundled_stretch_says_flat_in_one_field_and_a_side_in_the_other() -> None:
    for path in sorted(bsp.DEFAULT_OUT_DIR.glob("*.json.gz")):
        data = json.loads(gzip.open(path).read().decode("utf-8"))
        for piste in data["pistes"]:
            cardinal, group = piste["exposure_cardinal"], piste["exposure_class"]
            assert (cardinal == "flat") == (group == "flat"), (path.name, piste["id"])
            if cardinal != "flat":
                assert bsp.EXPOSURE_GROUP_OF_SECTOR[cardinal] == group, (path.name, piste["id"])
        assert sum(data["exposure_counts"].values()) == len(data["pistes"])


def test_every_pilot_area_file_loads_cleanly() -> None:
    idx = json.loads(ski_pistes.INDEX_FILE.read_text(encoding="utf-8"))
    assert idx["count"] == len(bsp.PILOT_AREA_IDS)
    for row in idx["areas"]:
        answer = ski_pistes.area_answer(row["id"])
        assert answer is not None
        body, etag = answer
        assert etag
        payload = json.loads(body.decode("utf-8"))
        assert payload["status"] == "available"
        assert payload["piste_count"] == row["piste_count"] > 0


def test_non_pilot_area_returns_outside_coverage_and_unknown_404(client: TestClient) -> None:
    resp = client.get("/v1/ski/pistes/ski-abries-ebfb")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "outside_coverage"
    assert data["pistes"] == [] and data["lifts"] == []
    assert data["piste_count"] == 0

    assert client.get("/v1/ski/pistes/does-not-exist").status_code == 404
    assert client.get("/v1/ski/pistes/..%2F..%2Findex.json").status_code == 404


def test_builder_pure_helpers() -> None:
    assert bsp.exposure_group(180.0, 15.0) == "adret"
    assert bsp.exposure_group(5.0, 15.0) == "ubac"
    assert bsp.exposure_group(90.0, 15.0) == "east"
    assert bsp.exposure_group(270.0, 15.0) == "west"
    assert bsp.exposure_group(180.0, 1.5) == "flat"
    # The cardinal (the rose of the HA card) and the class share one threshold and one sector table.
    assert bsp.exposure_of(180.0, 2.5) == ("S", "adret")
    assert bsp.exposure_of(180.0, 1.9) == ("flat", "flat")
    assert bsp.exposure_of(180.0, 1.96) == ("S", "adret")  # judged on the stored 0.1-degree value, 2.0
    assert bsp.exposure_of(None, 20.0) == ("flat", "flat")
    assert bsp.exposure_of(315.0, 10.0) == ("NW", "ubac")
    assert bsp.exposure_of(270.0, 10.0) == ("W", "west")

    # Relation tag fallback fills missing fields without overwriting way tags
    piste = {"name": None, "ref": "A1", "difficulty": None}
    merged = bsp.apply_relation_fallback(piste, {"name": "Combe", "ref": "REL", "difficulty": "intermediate"})
    assert merged == {"name": "Combe", "ref": "A1", "difficulty": "intermediate"}

    # Flat synthetic IGN BIL mosaic produces near-zero horizon profile (180 bytes)
    flat_grid = np.full((512, 512), 1800.0, dtype=np.float32)
    near = bsp.IgnBilMosaic(flat_grid, tm=13, col0=8500, row0=2000, ref_lat=45.95)
    far = bsp.IgnBilMosaic(flat_grid, tm=11, col0=2120, row0=500, ref_lat=45.95)
    lat_c = 90.0 - (2000.5 * near.deg_per_tile)
    lon_c = -180.0 + (8500.5 * near.deg_per_tile)
    hor = bsp.compute_horizon_180(near, far, lat_c, lon_c, 1800.0)
    assert hor.shape == (180,) and hor.dtype == np.uint8
    assert int(hor.max()) == 0

    # Serving lift matching prefers exact OSM duration tag when present
    p_rec = {"top_m": 2200.0, "key_points": {"top": [6.87, 45.95], "bot": [6.87, 45.94]}}
    lifts = [
        {
            "osm_id": 10,
            "name": "TSD6 Express",
            "aerialway": "chair_lift",
            "kind": "chair",
            "occupancy": 6,
            "duration_min_osm": 4.5,
            "top_m": 2250.0,
            "length_3d_m": 1200.0,
            "bot_ll": [6.8705, 45.9402],
            "top_ll": [6.8702, 45.9501],
        }
    ]
    matched = bsp.match_serving_lift(p_rec, lifts)
    assert matched is not None
    assert matched["name"] == "TSD6 Express"
    assert matched["ascent_min"] == 4.5
    assert matched["duration_source"] == "osm_tag"

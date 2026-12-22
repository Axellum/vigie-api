"""Tests for the offline French mountain refuges and shelters catalogue and builder (ADR 0110).

Zero network calls: builder HTTP paths are mocked with ``httpx.MockTransport``.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.attribution import CREDITS
from app.main import app
from app.services import hiking_shelters
from tools import build_fr_shelters as bfs


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


# --------------------------------------------------------------------------------------------- bundled data & NOTICE


def test_bundled_catalogue_and_notice_invariants() -> None:
    data_path = hiking_shelters.DATA_FILE
    assert data_path.is_file()
    assert data_path.stat().st_size < 120 * 1024

    notice_path = data_path.with_name("fr-mountain-shelters.NOTICE.md")
    notice = notice_path.read_text(encoding="utf-8")
    assert "Licence Ouverte 2.0" in notice
    assert "BD TOPO" in notice
    assert "RGE ALTI" in notice
    assert "not routed" in notice.lower()
    assert "never verified" in notice.lower()
    assert "zero odbl" in notice.lower()

    with gzip.open(data_path, "rt", encoding="utf-8") as handle:
        raw = json.load(handle)

    assert raw["count"] == len(raw["shelters"]) >= 2000
    assert raw["counts"]["refuge"] > 0 and raw["counts"]["shelter"] > 0
    assert raw["counts"]["refuge"] + raw["counts"]["shelter"] == raw["count"]

    ids: set[str] = set()
    unnamed = 0
    for row in raw["shelters"]:
        assert row["id"] not in ids
        ids.add(row["id"])
        assert row["kind"] in {"refuge", "shelter"}
        assert -90.0 <= row["lat"] <= 90.0
        assert -180.0 <= row["lon"] <= 180.0
        assert row["elevation_m"] is None or (isinstance(row["elevation_m"], int) and row["elevation_m"] > -9999)
        if row["name"] is None:
            unnamed += 1
        else:
            assert isinstance(row["name"], str) and row["name"].strip()
    assert unnamed > 0  # unnamed IGN shelters keep name=None rather than an invented label


def test_real_alpine_spot_check_lac_blanc() -> None:
    res = hiking_shelters.search_shelters(lat=45.9806, lon=6.8920, radius_km=5.0)
    names = {s.name: s for s in res.shelters if s.name is not None}
    assert "Refuge du Lac Blanc" in names
    lac_blanc = names["Refuge du Lac Blanc"]
    assert lac_blanc.kind == "refuge"
    assert lac_blanc.elevation_m is not None and 2200 <= lac_blanc.elevation_m <= 2500
    assert lac_blanc.distance_km is not None and lac_blanc.distance_km < 1.0


# --------------------------------------------------------------------------------------------- API routes


def test_get_hiking_shelters_near_point_filters_and_disclaimer(client: TestClient) -> None:
    resp = client.get("/v1/hiking/shelters", params={"lat": 45.98, "lon": 6.89, "radius_km": 10})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["count"] == len(body["shelters"]) > 0
    assert CREDITS["ign_bdtopo_shelters"].text in body["attribution"]
    assert "Licence Ouverte 2.0" in body["licence"]
    assert "not routed" in body["note"].lower()
    assert "not verified" in body["note"].lower()

    distances = [row["distance_km"] for row in body["shelters"]]
    assert all(d is not None and d <= 10.0 for d in distances)
    assert distances == sorted(distances)

    refuges = client.get(
        "/v1/hiking/shelters", params={"lat": 45.98, "lon": 6.89, "radius_km": 15, "kind": "refuge"}
    ).json()
    assert refuges["count"] > 0
    assert all(row["kind"] == "refuge" for row in refuges["shelters"])

    search = client.get("/v1/hiking/shelters", params={"q": "balme"}).json()
    assert any(row["name"] and "Balme" in row["name"] for row in search["shelters"])
    assert all(row["distance_km"] is None for row in search["shelters"])


@pytest.mark.parametrize("params", [{"lat": 45.98}, {"lon": 6.89}])
def test_get_hiking_shelters_rejects_half_coordinates(client: TestClient, params: dict[str, float]) -> None:
    assert client.get("/v1/hiking/shelters", params=params).status_code == 422


def test_get_hiking_shelters_map_and_etag(client: TestClient) -> None:
    resp = client.get("/v1/hiking/shelters/map")
    assert resp.status_code == 200
    assert "ETag" in resp.headers
    body = resp.json()
    assert body["status"] == "ok"
    assert body["fields"] == list(hiking_shelters.SHELTER_MAP_FIELDS)
    assert body["count"] == len(body["shelters"]) >= 2000
    assert all(len(row) == len(body["fields"]) for row in body["shelters"])
    assert CREDITS["ign_bdtopo_shelters"].text in body["attribution"]

    resp304 = client.get("/v1/hiking/shelters/map", headers={"If-None-Match": resp.headers["ETag"]})
    assert resp304.status_code == 304


# --------------------------------------------------------------------------------------------- builder unit tests


def _feature(
    cleabs: str,
    nature: str = "Refuge",
    name: str | None = "Refuge Test",
    state: str | None = "En service",
    detail: str | None = "Refuge gardé",
    geometry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if geometry is None:
        geometry = {
            "type": "MultiPolygon",
            "coordinates": [[[[6.89, 45.98], [6.891, 45.98], [6.891, 45.981], [6.89, 45.981], [6.89, 45.98]]]],
        }
    return {
        "type": "Feature",
        "geometry": geometry,
        "properties": {
            "cleabs": cleabs,
            "nature": nature,
            "nature_detaillee": detail,
            "toponyme": name,
            "etat_de_l_objet": state,
            "commune": "CHAMONIX-MONT-BLANC",
            "insee_commune": "74056",
        },
    }


def test_parse_wfs_features_filters_and_preserves_none() -> None:
    features = [
        _feature("SURFACTI0001", nature="Refuge", name="Refuge de l'Aigle"),
        _feature("SURFACTI0001", nature="Refuge", name="Duplicate"),
        _feature(
            "SURFACTI0002",
            nature="Abri de montagne",
            name=None,
            detail=None,
            geometry={"type": "Point", "coordinates": [5.50, 44.80]},
        ),
        _feature("SURFACTI0003", nature="Refuge", state="Non exploité"),
        _feature("SURFACTI0004", nature="Camping"),
        _feature("SURFACTI0005", nature="Refuge", geometry={"type": "Polygon", "coordinates": []}),
    ]
    records, skipped = bfs.parse_wfs_features(features)
    assert len(records) == 2
    assert skipped == {
        "duplicate_cleabs": 1,
        "invalid_geometry": 1,
        "state:Non exploité": 1,
        "unknown_nature": 1,
    }
    by_key = {row["cleabs"]: row for row in records}
    assert by_key["SURFACTI0001"]["id"].startswith("fr-shelter-refuge-de-l-aigle-")
    assert by_key["SURFACTI0002"]["id"].startswith("fr-shelter-unnamed-")
    assert by_key["SURFACTI0002"]["name"] is None
    assert by_key["SURFACTI0002"]["detail"] is None
    assert (by_key["SURFACTI0002"]["lon"], by_key["SURFACTI0002"]["lat"]) == (5.5, 44.8)


def test_builder_wfs_pagination_and_rge_alti_mocked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bfs, "WFS_PAGE", 1)
    monkeypatch.setattr(bfs, "ALTI_PAUSE_S", 0.0)
    monkeypatch.setattr(bfs, "ALTI_BATCH", 2)

    requests: list[httpx.Request] = []
    pages = [
        {"numberMatched": 2, "timeStamp": "2026-12-22T01:00:00Z", "features": [_feature("KEY1", name="Refuge One")]},
        {"numberMatched": 2, "timeStamp": "2026-12-22T01:00:05Z", "features": [_feature("KEY2", name="Abri Two")]},
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/wfs/ows"):
            idx = int(request.url.params["STARTINDEX"])
            assert request.url.params["SORTBY"] == "cleabs"
            assert request.url.params["CQL_FILTER"] == bfs.WFS_CQL
            return httpx.Response(200, json=pages[idx])
        if request.url.path.endswith("/elevation.json"):
            assert request.url.params["zonly"] == "true"
            assert request.url.params["resource"] == bfs.ALTI_RESOURCE
            return httpx.Response(200, json={"elevations": [2350.4, -99999.0]})
        raise AssertionError(f"unexpected URL: {request.url}")

    cache = tmp_path / "cache"
    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        payload, skipped = bfs.build_catalogue(cache, offline=False, client=http)

    assert skipped == {}
    assert payload["count"] == 2
    assert payload["ign_bdtopo_read_utc"] == "2026-12-22T01:00:00Z"
    assert [row["elevation_m"] for row in payload["shelters"]] == [2350, None]
    assert payload["counts"] == {"refuge": 2, "shelter": 0, "named": 2, "with_elevation": 1}
    assert len(requests) == 3

    # Offline rebuild reads cache only and makes zero HTTP calls.
    payload_offline, _ = bfs.build_catalogue(cache, offline=True)
    assert payload_offline == payload

    # Missing cache under --offline raises FileNotFoundError.
    with pytest.raises(FileNotFoundError):
        bfs.build_catalogue(tmp_path / "empty-cache", offline=True)

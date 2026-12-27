"""Offline API and service tests for GET /v1/history/catnat."""

from __future__ import annotations

import math

import pytest
from fastapi.testclient import TestClient

from app import clock as app_clock
from app.attribution import CREDITS
from app.main import app
from app.services.catnat import CatNatIndex, _CommuneEntry, _communes_of_cell, _nearest_commune, default_catnat_index
from app.services.geodesy import haversine_km

client = TestClient(app)


def test_catnat_by_insee_commune_paris() -> None:
    resp = client.get("/v1/history/catnat", params={"commune": "75056"})
    assert resp.status_code == 200
    assert resp.headers.get("cache-control") == "public, max-age=86400"
    data = resp.json()

    assert data["status"] == "available"
    assert data["country"] == "FR"
    assert data["commune"]["insee_code"] == "75056"
    assert data["commune"]["name"] == "Paris"
    assert data["commune"]["department"] == "75"
    assert data["commune"]["centroid_distance_km"] is None
    assert data["total_decrees"] == 22
    assert data["filtered_decrees"] == 22
    assert data["returned"] == 22
    assert len(data["decrees"]) == 22
    assert sum(item["count"] for item in data["by_type"]) == 22
    assert sum(item["count"] for item in data["by_year"]) == 22
    assert data["attribution"] == CREDITS["gaspar_catnat"].text
    assert "commune_match" not in data["derived"]
    assert data["derived"] == ["category", "summary"]

    # Newest start_date first
    starts = [d["start_date"] for d in data["decrees"] if d["start_date"]]
    assert starts == sorted(starts, reverse=True)


def test_catnat_by_coordinates_paris_biarritz_and_overseas_dept() -> None:
    paris = client.get("/v1/history/catnat", params={"lat": 48.8566, "lon": 2.3522}).json()
    assert paris["status"] == "available"
    assert paris["commune"]["insee_code"] == "75056"
    assert paris["commune"]["centroid_distance_km"] is not None
    assert paris["commune"]["centroid_distance_km"] < 5.0
    assert "commune_match" in paris["derived"]
    assert "centroid_distance_km" in paris["derived"]

    biarritz = client.get("/v1/history/catnat", params={"commune": "64122"}).json()
    assert biarritz["status"] == "available"
    assert biarritz["total_decrees"] == 17

    abymes = client.get("/v1/history/catnat", params={"commune": "97101"}).json()
    assert abymes["status"] == "available"
    assert abymes["country"] == "GP"
    assert abymes["commune"]["department"] == "971"
    assert abymes["total_decrees"] == 14


def test_catnat_corsica_lowercase_code() -> None:
    resp = client.get("/v1/history/catnat", params={"commune": "2a004"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "available"
    assert data["commune"]["insee_code"] == "2A004"
    assert data["commune"]["department"] == "2A"
    assert data["total_decrees"] > 0


def test_catnat_confirmed_zero_decree_commune() -> None:
    resp = client.get("/v1/history/catnat", params={"commune": "01010"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "confirmed_none"
    assert data["commune"]["insee_code"] == "01010"
    assert data["total_decrees"] == 0
    assert data["filtered_decrees"] == 0
    assert data["by_type"] == []
    assert data["by_year"] == []
    assert data["decrees"] == []
    assert data["returned"] == 0


def test_catnat_outside_coverage_never_fabricates_zero_counts() -> None:
    london = client.get("/v1/history/catnat", params={"lat": 51.5074, "lon": -0.1278})
    assert london.status_code == 200
    london_data = london.json()
    assert london_data["status"] == "outside_coverage"
    assert london_data["country"] == "GB"
    assert london_data["total_decrees"] is None
    assert london_data["filtered_decrees"] is None
    assert london_data["by_type"] == []
    assert london_data["by_year"] == []
    assert london_data["decrees"] == []
    assert london_data["derived"] == []

    # Uncovered French overseas collectivity (975 = Saint-Pierre-et-Miquelon)
    spm_code = client.get("/v1/history/catnat", params={"commune": "97501"}).json()
    assert spm_code["status"] == "outside_coverage"
    assert spm_code["total_decrees"] is None

    spm_coords = client.get("/v1/history/catnat", params={"lat": 46.77, "lon": -56.17}).json()
    assert spm_coords["status"] == "outside_coverage"
    assert spm_coords["total_decrees"] is None


def test_catnat_filters_and_pagination() -> None:
    filtered = client.get(
        "/v1/history/catnat",
        params={"commune": "75056", "hazard_type": "floods", "since_year": 2000, "until_year": 2020},
    ).json()
    assert filtered["status"] == "available"
    assert filtered["total_decrees"] == 22
    assert 0 < filtered["filtered_decrees"] < 22
    for decree in filtered["decrees"]:
        assert decree["category"] == "floods"
        year = int(decree["start_date"][:4])
        assert 2000 <= year <= 2020

    summary_only = client.get("/v1/history/catnat", params={"commune": "75056", "limit": 0}).json()
    assert summary_only["filtered_decrees"] == 22
    assert summary_only["returned"] == 0
    assert summary_only["decrees"] == []
    assert len(summary_only["by_type"]) > 0

    page1 = client.get("/v1/history/catnat", params={"commune": "75056", "limit": 5, "offset": 0}).json()
    page2 = client.get("/v1/history/catnat", params={"commune": "75056", "limit": 5, "offset": 5}).json()
    assert page1["returned"] == 5 and page2["returned"] == 5
    assert page1["decrees"] != page2["decrees"]


def test_catnat_validation_errors() -> None:
    assert client.get("/v1/history/catnat").status_code == 422
    assert client.get("/v1/history/catnat", params={"lat": 48.85}).status_code == 422
    assert client.get("/v1/history/catnat", params={"lat": 48.85, "lon": 2.35, "commune": "75056"}).status_code == 422
    assert client.get("/v1/history/catnat", params={"commune": "75056", "since_year": 2020, "until_year": 2010}).status_code == 422
    assert client.get("/v1/history/catnat", params={"commune": "BAD"}).status_code == 422
    assert client.get("/v1/history/catnat", params={"commune": "99999"}).status_code == 404


def test_nearest_commune_heapq_matches_full_sort_and_handles_edge_cases() -> None:
    idx = default_catnat_index()
    for lat, lon, territories in (
        (48.8566, 2.3522, ["FR"]),
        (43.2965, 5.3698, ["FR"]),
        (45.9237, 6.8694, ["FR"]),
        (16.2410, -61.5330, ["GP"]),
    ):
        cos_lat = math.cos(math.radians(lat))
        candidates = [entry for t in territories for entry in idx.by_territory.get(t, ())]
        scored = sorted(
            candidates,
            key=lambda e: (e.lat - lat) ** 2 + ((e.lon - lon) * cos_lat) ** 2,
        )
        expected_entry = min(scored[:5], key=lambda e: haversine_km(lat, lon, e.lat, e.lon))
        expected_dist = round(haversine_km(lat, lon, expected_entry.lat, expected_entry.lon), 2)
        actual_entry, actual_dist = _nearest_commune(lat, lon, territories, idx)
        assert actual_entry == expected_entry and actual_dist == expected_dist

    with pytest.raises(LookupError):
        _nearest_commune(48.8566, 2.3522, ["XX"], idx)

    tiny_a = _CommuneEntry("01001", "A", "01", "FR", 46.0, 5.0, "")
    tiny_b = _CommuneEntry("01002", "B", "01", "FR", 46.1, 5.1, "")
    tiny = CatNatIndex(
        dataset_updated="2026-01-01",
        period_start=None,
        period_end=None,
        type_by_idx=(),
        idx_by_slug={},
        by_code={"01001": tiny_a, "01002": tiny_b},
        by_territory={"FR": (tiny_a, tiny_b)},
    )
    found, _ = _nearest_commune(46.02, 5.02, ["FR"], tiny)
    assert found == tiny_a


def test_catnat_route_dispatches_through_clock_run_blocking(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0
    real_blocking = app_clock._blocking

    async def spy_blocking(fn, *args):  # type: ignore[no-untyped-def]
        nonlocal calls
        calls += 1
        return await real_blocking(fn, *args)

    monkeypatch.setattr(app_clock, "_blocking", spy_blocking)
    resp = client.get("/v1/history/catnat", params={"commune": "75056"})
    assert resp.status_code == 200
    assert calls >= 1


def test_a_cell_gives_every_commune_a_place_of_it_can_be_in() -> None:
    # The node of the cell of Saint-Malo's walls is nearest the centre of Dinard, across the Rance.
    body = client.get("/v1/history/catnat", params={"lat": 48.65, "lon": -2.05, "cell": 0.05, "limit": 3}).json()
    assert body["commune"]["name"] == "Dinard"
    found = {c["commune"]["name"]: c for c in body["cell_communes"]}
    assert {"Dinard", "Saint-Malo"} <= set(found)
    alone = client.get("/v1/history/catnat", params={"commune": found["Saint-Malo"]["commune"]["insee_code"], "limit": 3}).json()
    for key in ("status", "total_decrees", "last_decree_date", "by_type", "decrees"):
        assert found["Saint-Malo"][key] == alone[key]
    assert "cell_communes" in body["derived"]
    assert client.get("/v1/history/catnat", params={"lat": 48.65, "lon": -2.05}).json()["cell_communes"] is None


@pytest.mark.parametrize(("lat", "lon", "territory"), [(48.65, -2.05, "FR"), (45.75, 4.85, "FR"), (44.35, 6.4, "FR"), (16.25, -61.55, "GP")])
def test_the_communes_of_a_cell_leave_out_none_that_is_nearest_somewhere(lat: float, lon: float, territory: str) -> None:
    idx = default_catnat_index()
    kept = {e.code for e in _communes_of_cell(lat, lon, 0.05, [territory], idx)}
    seen = {
        _nearest_commune(lat + 0.05 * (i / 12 - 0.5), lon + 0.05 * (j / 12 - 0.5), [territory], idx)[0].code
        for i in range(13)
        for j in range(13)
    }
    assert seen <= kept and len(kept) <= 20


def test_a_cell_whose_node_is_at_sea_still_gives_the_communes_of_its_shore(monkeypatch: pytest.MonkeyPatch) -> None:
    class Countries:
        def countries_for_point(self, lat: float, lon: float) -> list[str]:
            return ["FR"] if lon > -4.5 else []

    monkeypatch.setattr("app.services.catnat.default_countries", Countries)
    params = {"lat": 48.4, "lon": -4.5}
    assert client.get("/v1/history/catnat", params=params).json()["status"] == "outside_coverage"
    body = client.get("/v1/history/catnat", params={**params, "cell": 0.05}).json()
    assert body["status"] != "outside_coverage" and body["cell_communes"]


def test_a_cell_is_refused_with_a_raw_position_or_a_commune() -> None:
    for params in ({"lat": 48.649, "lon": -2.025, "cell": 0.05}, {"commune": "75056", "cell": 0.05}, {"lat": 48.65, "lon": -2.05, "cell": 0.02}):
        assert client.get("/v1/history/catnat", params=params).status_code == 422
